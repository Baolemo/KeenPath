"""认证与账号：微信登录（开放平台网站应用 OAuth2）、管理员账号密码、会话、用户资料修改。

- 学生账号只能通过微信登录：真实扫码（配置 WECHAT_APP_ID / WECHAT_APP_SECRET 后）或测试模式的模拟微信身份（mock）。
- 管理员账号：首次初始化时设置用户名 + 密码（+ 可选手机号），之后用「用户名或手机号 + 密码」登录。
- 用户、会话、微信一次性 state、一次性登录凭据全部保存在 SQLite 中；不保存明文密码与明文 token。
"""
from __future__ import annotations

import hashlib
import hmac
import math
import re
import secrets
import sqlite3
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from . import config
from .core import ApiError
from .db import connect, now_iso, transaction

PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
USERNAME_RE = re.compile(r"^[\u4e00-\u9fa5A-Za-z0-9_]{2,16}$")
WXID_RE = re.compile(r"^[A-Za-z0-9_.-]{2,64}$")
PASSWORD_MIN = 8
PASSWORD_MAX = 64
SESSION_DAYS = 30           # 会话有效期（天）
PBKDF2_ITERATIONS = 120_000
WECHAT_STATE_TTL = 300      # 微信登录 state 有效期（秒）
WECHAT_TICKET_TTL = 120     # 回调后一次性登录凭据有效期（秒）
WECHAT_AUTHORIZE_URL = "https://open.weixin.qq.com/connect/qrconnect"
WECHAT_TOKEN_URL = "https://api.weixin.qq.com/sns/oauth2/access_token"
WECHAT_USERINFO_URL = "https://api.weixin.qq.com/sns/userinfo"
MOCK_OPENID_PREFIX = "mock:"  # 真实 openid 不会包含冒号，模拟身份与真实身份天然隔离
MOCK_MINI_PREFIX = "mockmini:"  # 小程序测试模式的模拟身份前缀

# P3-B 登录限流（常量可被测试 mock.patch.object 覆盖）
LOGIN_FAIL_LIMIT = 5          # 管理端账号维度：连续失败次数
LOGIN_FAIL_WINDOW = 900       # 失败计数窗口（秒）
LOGIN_LOCK_SECONDS = 900      # 触发锁定后的锁定时长（秒）
LOGIN_IP_FAIL_LIMIT = 30      # 管理端 IP 维度：失败次数
LOGIN_IP_WINDOW = 900
STUDENT_LOGIN_IP_LIMIT = 120  # 学生登录 IP 维度：窗口内允许次数
STUDENT_LOGIN_IP_WINDOW = 60
EXPORT_LIMIT = 3              # 数据导出限流（次 / 窗口）
EXPORT_WINDOW = 600
DELETION_LIMIT = 5            # 注销申请限流（次 / 窗口）
DELETION_WINDOW = 600
RATE_LIMIT_TTL = 86400        # 限流记录保留时长（秒），过期顺手清理


# ---------------------------------------------------------------- 时间与校验

def _now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _iso_after(seconds: int = 0, days: int = 0) -> str:
    return (_now_dt() + timedelta(seconds=seconds, days=days)).isoformat()


def normalize_phone(phone: str) -> str:
    p = (phone or "").strip().replace(" ", "").replace("-", "")
    if not PHONE_RE.fullmatch(p):
        raise ApiError(422, "请输入 11 位中国大陆手机号")
    return p


def validate_username(username: str) -> str:
    name = (username or "").strip()
    if not USERNAME_RE.fullmatch(name):
        raise ApiError(422, "用户名需为 2–16 位中文、字母、数字或下划线")
    if name.isdigit():
        raise ApiError(422, "用户名不能是纯数字，以免和手机号混淆")
    return name


def validate_password(password: str) -> str:
    pw = password or ""
    if not (PASSWORD_MIN <= len(pw) <= PASSWORD_MAX):
        raise ApiError(422, f"密码长度需为 {PASSWORD_MIN}–{PASSWORD_MAX} 位")
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        raise ApiError(422, "密码需同时包含字母和数字")
    return pw


def validate_wxid(wxid: str) -> str:
    """测试模式的模拟微信身份（mock 模式下代表一个微信用户）。"""
    value = (wxid or "").strip()
    if not WXID_RE.fullmatch(value):
        raise ApiError(422, "模拟微信身份需为 2–64 位字母、数字、下划线、点或短横线")
    return value


# ---------------------------------------------------------------- 密码哈希（PBKDF2-HMAC-SHA256，仅管理员使用）

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, iters, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- 用户

def random_username(conn: sqlite3.Connection, role: str) -> str:
    """随机用户名：学生「小橘」+6 位数字，管理员「管理员」+4 位数字；保证不重名。"""
    for _ in range(100):
        if role == "admin":
            name = "管理员" + f"{secrets.randbelow(10000):04d}"
        else:
            name = "小橘" + f"{secrets.randbelow(1000000):06d}"
        if conn.execute("SELECT 1 FROM users WHERE username_key = ?", (name.lower(),)).fetchone() is None:
            return name
    raise ApiError(500, "随机用户名生成失败，请重试")


def public_user(row: Any) -> dict[str, Any]:
    """对外返回的账号信息。学生账号不包含手机号；手机号只给管理员本人看。"""
    data: dict[str, Any] = {
        "id": row["id"],
        "username": row["username"],
        "role": row["role"],
        "avatarUrl": row["avatar_url"],
        "createdAt": row["created_at"],
    }
    if row["role"] == "admin":
        data["phone"] = row["phone"]
        data["hasPassword"] = bool(row["password_hash"])
    return data


def needs_admin_setup(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM users WHERE role = 'admin' LIMIT 1").fetchone() is None


def _find_by_identifier(conn: sqlite3.Connection, identifier: str) -> sqlite3.Row | None:
    ident = (identifier or "").strip()
    if not ident:
        return None
    if PHONE_RE.fullmatch(ident):
        return conn.execute("SELECT * FROM users WHERE phone = ?", (ident,)).fetchone()
    return conn.execute("SELECT * FROM users WHERE username_key = ?", (ident.lower(),)).fetchone()


# ---------------------------------------------------------------- 会话

def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _create_session(conn: sqlite3.Connection, user_id: int) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    now_s = _now_dt().isoformat()
    expires_at = _iso_after(days=SESSION_DAYS)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, expires_at, last_seen_at) VALUES (?,?,?,?,?)",
        (_token_hash(token), user_id, now_s, expires_at, now_s),
    )
    return token, expires_at


def get_session_user(token: str) -> dict[str, Any] | None:
    """按会话 token 取用户；过期会话顺手清理。数据库只保存 token 的 SHA-256 哈希。"""
    if not token:
        return None
    th = _token_hash(token)
    conn = connect()
    try:
        row = conn.execute(
            "SELECT u.*, s.expires_at AS session_expires_at, s.last_seen_at AS session_last_seen FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
            (th,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    if row["disabled"]:
        # 已禁用的账号（管理员）立即失效：禁用操作会删除其会话，这里再兜底拦截。
        return None
    now = _now_dt()
    if datetime.fromisoformat(row["session_expires_at"]) <= now:
        with transaction() as tx:
            tx.execute("DELETE FROM sessions WHERE token_hash = ?", (th,))
        return None
    if (now - datetime.fromisoformat(row["session_last_seen"])).total_seconds() > 3600:
        with transaction() as tx:
            tx.execute("UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?", (now.isoformat(), th))
    return dict(row)


def revoke_session(token: str | None) -> None:
    if not token:
        return
    with transaction() as tx:
        tx.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


# ---------------------------------------------------------------- 限流（P3-B）

def admin_fail_key(identifier: str) -> str:
    ident = (identifier or "").strip().lower()
    return "admin:" + hashlib.sha256(ident.encode("utf-8")).hexdigest()[:24]


def _rate_locked(tx: sqlite3.Connection, key: str) -> int:
    """该 key 是否处于锁定期：返回剩余秒数（0 = 未锁定）。"""
    if not key:
        return 0
    row = tx.execute("SELECT locked_until FROM auth_rate_limits WHERE key = ?", (key,)).fetchone()
    if row is None or not row["locked_until"]:
        return 0
    remaining = (datetime.fromisoformat(row["locked_until"]) - _now_dt()).total_seconds()
    return max(0, int(remaining))


def _rate_hit(tx: sqlite3.Connection, key: str, limit: int, window: int, lock: int = 0) -> tuple[int, int]:
    """记录一次访问：返回 (当前计数, 锁定剩余秒数)。count 达到 limit 且 lock > 0 时设置锁定。"""
    now = _now_dt()
    now_s = now.isoformat()
    tx.execute("DELETE FROM auth_rate_limits WHERE updated_at <= ?", (_iso_after(seconds=-RATE_LIMIT_TTL),))
    row = tx.execute("SELECT count, window_start FROM auth_rate_limits WHERE key = ?", (key,)).fetchone()
    count = 1
    window_start = now_s
    if row is not None:
        old_start = datetime.fromisoformat(row["window_start"])
        if (now - old_start).total_seconds() <= window:
            count = int(row["count"]) + 1
            window_start = row["window_start"]
    locked_until = (now + timedelta(seconds=lock)).isoformat() if (lock and count >= limit) else None
    tx.execute(
        "INSERT INTO auth_rate_limits (key, count, window_start, locked_until, updated_at) VALUES (?,?,?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET count = excluded.count, window_start = excluded.window_start,"
        " locked_until = COALESCE(excluded.locked_until, auth_rate_limits.locked_until), updated_at = excluded.updated_at",
        (key, count, window_start, locked_until, now_s),
    )
    remaining = _rate_locked(tx, key)
    return count, remaining


def _rate_clear(tx: sqlite3.Connection, key: str) -> None:
    if key:
        tx.execute("DELETE FROM auth_rate_limits WHERE key = ?", (key,))


def _student_ip_hit(tx: sqlite3.Connection, ip: str | None) -> None:
    """学生登录 IP 限流：窗口内超过上限返回 429（不含锁定语义）。"""
    if not ip:
        return
    count, _ = _rate_hit(tx, f"studentip:{ip}", STUDENT_LOGIN_IP_LIMIT, STUDENT_LOGIN_IP_WINDOW)
    if count > STUDENT_LOGIN_IP_LIMIT:
        raise ApiError(429, "操作过于频繁，请稍后再试")


# ---------------------------------------------------------------- 微信登录公共逻辑

def _consume_state(tx: sqlite3.Connection, state: str, mode: str) -> None:
    """校验并消费一次性 state（防重放、防跨模式使用）。必须在事务内调用。"""
    value = (state or "").strip()
    row = tx.execute("SELECT state, mode, expires_at, consumed_at FROM wechat_states WHERE state = ?", (value,)).fetchone() if value else None
    if row is None or row["mode"] != mode or row["consumed_at"] is not None:
        raise ApiError(400, "登录请求无效或已使用，请重新发起微信登录")
    now_s = _now_dt().isoformat()
    if row["expires_at"] <= now_s:
        raise ApiError(400, "登录请求已过期，请重新发起微信登录")
    cur = tx.execute("UPDATE wechat_states SET consumed_at = ? WHERE state = ? AND consumed_at IS NULL", (now_s, value))
    if cur.rowcount != 1:
        raise ApiError(400, "登录请求无效或已使用，请重新发起微信登录")


def _upsert_wechat_student(
    tx: sqlite3.Connection,
    openid: str,
    unionid: str | None = None,
    avatar_url: str | None = None,
    source: str = "web",
) -> tuple[sqlite3.Row, bool]:
    """按微信 openid 查找学生账号，没有则自动注册（随机用户名「小橘xxxxxx」）。

    source="web" 使用 wechat_openid 列（开放平台网站应用），source="mini" 使用 mini_openid 列（小程序）；
    两侧共用 wechat_unionid：同一开放平台主体下 unionid 相同即视为同一学生（网页 / 小程序打通）。
    """
    openid_col = "wechat_openid" if source == "web" else "mini_openid"
    now_s = now_iso()
    row = tx.execute(f"SELECT * FROM users WHERE {openid_col} = ?", (openid,)).fetchone()
    if row is None and unionid:
        # 网页 / 小程序同一 unionid 打通：复用已有学生账号，补绑当前端标识
        row = tx.execute("SELECT * FROM users WHERE wechat_unionid = ?", (unionid,)).fetchone()
        if row is not None:
            tx.execute(f"UPDATE users SET {openid_col} = ?, updated_at = ? WHERE id = ?", (openid, now_s, row["id"]))
            row = tx.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
    if row is not None:
        if row["role"] != "student":
            raise ApiError(403, "该微信账号不能登录学生端")
        new_unionid = unionid or row["wechat_unionid"]
        new_avatar = avatar_url or row["avatar_url"]
        if new_unionid != row["wechat_unionid"] or new_avatar != row["avatar_url"]:
            tx.execute(
                "UPDATE users SET wechat_unionid = ?, avatar_url = ?, updated_at = ? WHERE id = ?",
                (new_unionid, new_avatar, now_s, row["id"]),
            )
            row = tx.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
        return row, False
    username = random_username(tx, "student")
    cur = tx.execute(
        f"INSERT INTO users (username, username_key, phone, password_hash, role, {openid_col}, wechat_unionid, avatar_url, created_at, updated_at) VALUES (?,?,NULL,NULL,'student',?,?,?,?,?)",
        (username, username.lower(), openid, unionid, avatar_url, now_s, now_s),
    )
    row = tx.execute("SELECT * FROM users WHERE id = ?", (int(cur.lastrowid),)).fetchone()
    return row, True


# ---------------------------------------------------------------- 微信登录接口实现

def wechat_config() -> dict[str, Any]:
    cfg = config.wechat_config()
    enabled = bool(cfg["enabled"])
    data: dict[str, Any] = {"enabled": enabled, "mock": not enabled}
    if enabled:
        data["appId"] = cfg["appId"]
    return data


def wechat_authorize() -> dict[str, Any]:
    """生成一次性 state（5 分钟）。未配置微信参数时只返回 state（测试模式）；配置后返回微信扫码授权 URL。"""
    cfg = config.wechat_config()
    enabled = bool(cfg["enabled"])
    if enabled and not cfg["redirectUri"]:
        raise ApiError(503, "微信登录配置不完整：缺少 WECHAT_REDIRECT_URI（授权回调地址）")
    state = secrets.token_urlsafe(24)
    mode = "oauth" if enabled else "mock"
    now_s = _now_dt().isoformat()
    with transaction() as tx:
        # 顺手清理已过期的记录，避免表无限增长
        tx.execute("DELETE FROM wechat_states WHERE expires_at <= ?", (now_s,))
        tx.execute(
            "INSERT INTO wechat_states (state, mode, expires_at, created_at) VALUES (?,?,?,?)",
            (state, mode, _iso_after(seconds=WECHAT_STATE_TTL), now_s),
        )
    if mode == "mock":
        return {"enabled": False, "mock": True, "state": state, "expiresIn": WECHAT_STATE_TTL}
    query = urllib.parse.urlencode(
        {
            "appid": cfg["appId"],
            "redirect_uri": cfg["redirectUri"],
            "response_type": "code",
            "scope": "snsapi_login",
            "state": state,
        }
    )
    return {
        "enabled": True,
        "mock": False,
        "state": state,
        "authorizeUrl": f"{WECHAT_AUTHORIZE_URL}?{query}#wechat_redirect",
        "expiresIn": WECHAT_STATE_TTL,
    }


def wechat_exchange_code(code: str) -> dict[str, Any]:
    """用授权码 code 向微信服务器换取 openid / unionid / 用户信息。单独成函数便于测试替换。"""
    cfg = config.wechat_config()
    if not cfg["enabled"]:
        raise ApiError(400, "微信登录未配置，无法完成授权（请配置 WECHAT_APP_ID / WECHAT_APP_SECRET / WECHAT_REDIRECT_URI）")
    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.get(
                WECHAT_TOKEN_URL,
                params={"appid": cfg["appId"], "secret": cfg["appSecret"], "code": code, "grant_type": "authorization_code"},
            )
            token_data = resp.json()
            if not isinstance(token_data, dict) or not token_data.get("access_token") or not token_data.get("openid"):
                detail = token_data.get("errmsg") if isinstance(token_data, dict) else ""
                errcode = token_data.get("errcode") if isinstance(token_data, dict) else ""
                raise ApiError(400, f"微信授权失败（{errcode} {detail}），请重新扫码")
            openid = str(token_data["openid"])
            unionid = token_data.get("unionid") or None
            nickname = None
            avatar_url = None
            info = client.get(
                WECHAT_USERINFO_URL,
                params={"access_token": token_data["access_token"], "openid": openid, "lang": "zh_CN"},
            ).json()
            if isinstance(info, dict) and not info.get("errcode"):
                unionid = info.get("unionid") or unionid
                avatar_url = (info.get("headimgurl") or "").strip() or None
                nickname = info.get("nickname") or None
    except httpx.HTTPError as exc:
        raise ApiError(502, "无法连接微信服务器，请稍后重试") from exc
    return {"openid": openid, "unionid": unionid, "avatarUrl": avatar_url, "nickname": nickname}


def wechat_callback(code: str, state: str) -> str:
    """微信授权回调：校验并消费 state → 用 code 换微信身份 → 建号/登录 → 发一次性 ticket。

    返回前端回调页路径（/wechat/callback?ticket=...）。会话 token 不在这一步签发，也不进入 URL；
    浏览器打开回调页后再用 ticket 换取 token。
    """
    with transaction() as tx:
        _consume_state(tx, state, "oauth")
    auth_code = (code or "").strip()
    if not auth_code:
        raise ApiError(400, "微信授权已取消或未返回授权码，请重新扫码")
    info = wechat_exchange_code(auth_code)
    ticket = secrets.token_urlsafe(32)
    now_s = _now_dt().isoformat()
    with transaction() as tx:
        row, is_new = _upsert_wechat_student(tx, str(info["openid"]), info.get("unionid"), info.get("avatarUrl"))
        tx.execute(
            "INSERT INTO wechat_tickets (ticket_hash, user_id, is_new, expires_at, created_at) VALUES (?,?,?,?,?)",
            (_token_hash(ticket), int(row["id"]), 1 if is_new else 0, _iso_after(seconds=WECHAT_TICKET_TTL), now_s),
        )
    return "/wechat/callback?" + urllib.parse.urlencode({"ticket": ticket})


def wechat_exchange_ticket(ticket: str, ip: str | None = None) -> dict[str, Any]:
    """用回调页拿到的一次性 ticket 换取 Bearer 会话 token。ticket 一次性、2 分钟有效。"""
    value = (ticket or "").strip()
    if not value:
        raise ApiError(400, "缺少登录凭据，请重新扫码")
    th = _token_hash(value)
    now_s = _now_dt().isoformat()
    with transaction() as tx:
        row = tx.execute("SELECT * FROM wechat_tickets WHERE ticket_hash = ?", (th,)).fetchone()
        if row is None or row["consumed_at"] is not None:
            raise ApiError(400, "登录凭据无效或已使用，请重新扫码")
        if row["expires_at"] <= now_s:
            raise ApiError(400, "登录凭据已过期，请重新扫码")
        cur = tx.execute("UPDATE wechat_tickets SET consumed_at = ? WHERE ticket_hash = ? AND consumed_at IS NULL", (now_s, th))
        if cur.rowcount != 1:
            raise ApiError(400, "登录凭据无效或已使用，请重新扫码")
        user_row = tx.execute("SELECT * FROM users WHERE id = ?", (int(row["user_id"]),)).fetchone()
        if user_row is None or user_row["role"] != "student":
            raise ApiError(403, "该账号不能登录学生端")
        _student_ip_hit(tx, ip)
        from . import core
        blocked = core.check_login_allowed(tx, user_row)
        if not blocked:
            token, expires_at = _create_session(tx, int(user_row["id"]))
    if blocked:
        raise ApiError(403, "账号已注销")
    return {
        "token": token,
        "expiresAt": expires_at,
        "user": public_user(user_row),
        "isNew": bool(row["is_new"]),
        "mode": "oauth",
    }


def wechat_mock_login(state: str, wxid: str, ip: str | None = None) -> dict[str, Any]:
    """测试模式专用：模拟微信身份登录（仅未配置微信参数时可用）。

    与真实回调走同一套 state 消费与建号/登录逻辑；wxid 映射为稳定的模拟 openid（mock:<wxid>），
    同一个 wxid 再次登录复用同一个学生账号。配置了 WECHAT_APP_ID / WECHAT_APP_SECRET 后一律 404；
    生产环境（XIAOJU_ENV=production）一律 403。
    """
    if config.is_production():
        raise ApiError(403, "生产环境已禁用模拟登录")
    if config.wechat_config()["enabled"]:
        raise ApiError(404, "微信登录已启用，模拟登录入口不可用")
    wxid = validate_wxid(wxid)
    openid = MOCK_OPENID_PREFIX + wxid
    with transaction() as tx:
        _consume_state(tx, state, "mock")
        _student_ip_hit(tx, ip)
        row, is_new = _upsert_wechat_student(tx, openid)
        from . import core
        blocked = core.check_login_allowed(tx, row)
        if not blocked:
            token, expires_at = _create_session(tx, int(row["id"]))
    if blocked:
        raise ApiError(403, "账号已注销")
    return {
        "token": token,
        "expiresAt": expires_at,
        "user": public_user(row),
        "isNew": is_new,
        "mode": "mock",
    }


# ---------------------------------------------------------------- 微信小程序登录（P3-B）

WECHAT_MINI_CODE2SESSION_URL = "https://api.weixin.qq.com/sns/jscode2session"


def wechat_mini_config_public() -> dict[str, Any]:
    cfg = config.wechat_mini_config()
    enabled = bool(cfg["enabled"])
    return {"enabled": enabled, "mock": not enabled}


def _mini_code2session(code: str) -> dict[str, Any]:
    """用小程序 wx.login 的 code 调 jscode2session 换 openid / unionid。不保存 session_key。单独成函数便于测试替换。"""
    cfg = config.wechat_mini_config()
    if not cfg["enabled"]:
        raise ApiError(503, "微信小程序登录未配置")
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(
                WECHAT_MINI_CODE2SESSION_URL,
                params={
                    "appid": cfg["appId"],
                    "secret": cfg["appSecret"],
                    "js_code": code,
                    "grant_type": "authorization_code",
                },
            )
            data = resp.json()
    except httpx.HTTPError as exc:
        raise ApiError(502, "微信登录服务暂不可用，请稍后重试") from exc
    if not isinstance(data, dict):
        raise ApiError(401, "微信登录失败")
    errcode = data.get("errcode")
    if errcode in (40029, 40163):
        raise ApiError(401, "微信登录凭证无效或已过期，请重试")
    if errcode or not data.get("openid"):
        raise ApiError(401, "微信登录失败")
    return {"openid": str(data["openid"]), "unionid": data.get("unionid") or None}


def wechat_mini_login(code: str | None, mock_wxid: str | None = None, ip: str | None = None) -> dict[str, Any]:
    """小程序登录：已配置参数走 jscode2session；未配置时非生产为 mock（mockmini:<wxid>），生产 503。"""
    from . import core

    cfg = config.wechat_mini_config()
    if cfg["enabled"]:
        code_value = (code or "").strip()
        if not code_value:
            raise ApiError(422, "缺少微信登录 code，请重试")
        info = _mini_code2session(code_value)
        with transaction() as tx:
            _student_ip_hit(tx, ip)
            row, is_new = _upsert_wechat_student(tx, info["openid"], info["unionid"], None, source="mini")
            blocked = core.check_login_allowed(tx, row)
            if not blocked:
                token, expires_at = _create_session(tx, int(row["id"]))
        if blocked:
            raise ApiError(403, "账号已注销")
        return {
            "token": token,
            "expiresAt": expires_at,
            "user": public_user(row),
            "isNew": is_new,
            "mode": "wechat",
            "mini": True,
        }
    if config.is_production():
        raise ApiError(503, "微信小程序登录未配置")
    wxid = validate_wxid(mock_wxid)
    with transaction() as tx:
        _student_ip_hit(tx, ip)
        row, is_new = _upsert_wechat_student(tx, MOCK_MINI_PREFIX + wxid, None, None, source="mini")
        blocked = core.check_login_allowed(tx, row)
        if not blocked:
            token, expires_at = _create_session(tx, int(row["id"]))
    if blocked:
        raise ApiError(403, "账号已注销")
    return {
        "token": token,
        "expiresAt": expires_at,
        "user": public_user(row),
        "isNew": is_new,
        "mode": "mock",
        "mini": True,
    }


# ---------------------------------------------------------------- 管理员登录 / 初始化

def _lock_minutes(seconds: int) -> int:
    return max(1, math.ceil(seconds / 60))


def password_login(identifier: str, password: str, ip: str | None = None) -> dict[str, Any]:
    """管理员登录：用户名或手机号 + 密码。学生账号没有密码，不能从这里登录。

    防爆破：账号维度连续失败 5 次 / 15 分钟、IP 维度失败 30 次 / 15 分钟即锁定 15 分钟；
    锁定期内即使密码正确也返回 429；成功登录清零。文案不泄露账号是否存在。
    """
    admin_key = admin_fail_key(identifier)
    ip_key = f"adminip:{ip}" if ip else ""
    with transaction() as tx:
        remaining = _rate_locked(tx, admin_key)
        if not remaining:
            remaining = _rate_locked(tx, ip_key)
    if remaining > 0:
        raise ApiError(429, f"登录失败次数过多，请 {_lock_minutes(remaining)} 分钟后再试")
    conn = connect()
    try:
        row = _find_by_identifier(conn, identifier)
    finally:
        conn.close()
    if row is not None and row["role"] != "admin":
        raise ApiError(403, "这是学生账号，请到用户端使用微信登录")
    valid = (
        row is not None
        and row["role"] == "admin"
        and not row["disabled"]
        and bool(row["password_hash"])
        and verify_password(password, row["password_hash"])
    )
    if not valid:
        with transaction() as tx:
            _, locked = _rate_hit(tx, admin_key, LOGIN_FAIL_LIMIT, LOGIN_FAIL_WINDOW, LOGIN_LOCK_SECONDS)
            if not locked and ip_key:
                _, locked = _rate_hit(tx, ip_key, LOGIN_IP_FAIL_LIMIT, LOGIN_IP_WINDOW, LOGIN_LOCK_SECONDS)
        if locked > 0:
            raise ApiError(429, f"登录失败次数过多，请 {_lock_minutes(locked)} 分钟后再试")
        if row is None or not row["password_hash"] or not verify_password(password, row["password_hash"]):
            raise ApiError(401, "账号或密码错误")
        if row["disabled"]:
            raise ApiError(403, "该管理员账号已被禁用，请联系其他管理员")
        raise ApiError(401, "账号或密码错误")
    with transaction() as tx:
        _rate_clear(tx, admin_key)
        _rate_clear(tx, ip_key)
        token, expires_at = _create_session(tx, int(row["id"]))
    return {"token": token, "expiresAt": expires_at, "user": public_user(row)}


def _prepare_admin_fields(username: str, password: str, phone: str | None) -> tuple[str, str, str | None, str]:
    """新增/首次创建管理员共用的字段校验：用户名、密码、手机号，返回 (name, key, phone, password_hash)。"""
    name = validate_username(username)
    validate_password(password)
    phone_value = (phone or "").strip()
    phone_value = normalize_phone(phone_value) if phone_value else None
    return name, name.lower(), phone_value, hash_password(password)


def _insert_admin(tx: sqlite3.Connection, name: str, key: str, phone_value: str | None, pw_hash: str) -> int:
    now_s = _now_dt().isoformat()
    cur = tx.execute(
        "INSERT INTO users (username, username_key, phone, password_hash, role, wechat_openid, wechat_unionid, avatar_url, disabled, created_at, updated_at) "
        "VALUES (?,?,?,?,'admin',NULL,NULL,NULL,0,?,?)",
        (name, key, phone_value, pw_hash, now_s, now_s),
    )
    return int(cur.lastrowid)


def admin_setup(username: str, password: str, phone: str | None = None) -> dict[str, Any]:
    """创建首个管理员账号（仅在没有任何管理员时可用）：用户名 + 密码（+ 可选手机号）。"""
    name, key, phone_value, pw_hash = _prepare_admin_fields(username, password, phone)
    with transaction() as tx:
        if not needs_admin_setup(tx):
            raise ApiError(409, "管理员账号已存在，请直接登录")
        if tx.execute("SELECT 1 FROM users WHERE username_key = ?", (key,)).fetchone():
            raise ApiError(409, "用户名已被使用，请换一个")
        if phone_value and tx.execute("SELECT 1 FROM users WHERE phone = ?", (phone_value,)).fetchone():
            raise ApiError(409, "该手机号已被使用，请换一个")
        user_id = _insert_admin(tx, name, key, phone_value, pw_hash)
        token, expires_at = _create_session(tx, user_id)
        user = tx.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"token": token, "expiresAt": expires_at, "user": public_user(user)}


def create_admin(username: str, password: str, phone: str | None = None) -> dict[str, Any]:
    """后台新增管理员账号（P3-A）。校验规则与首次创建一致；不创建会话。"""
    name, key, phone_value, pw_hash = _prepare_admin_fields(username, password, phone)
    with transaction() as tx:
        if tx.execute("SELECT 1 FROM users WHERE username_key = ?", (key,)).fetchone():
            raise ApiError(409, "用户名已被使用，请换一个")
        if phone_value and tx.execute("SELECT 1 FROM users WHERE phone = ?", (phone_value,)).fetchone():
            raise ApiError(409, "该手机号已被使用，请换一个")
        user_id = _insert_admin(tx, name, key, phone_value, pw_hash)
        row = tx.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return public_user(row)


# ---------------------------------------------------------------- 账号设置

def change_username(user_id: int, username: str) -> dict[str, Any]:
    name = validate_username(username)
    key = name.lower()
    now_s = now_iso()
    with transaction() as tx:
        if tx.execute("SELECT 1 FROM users WHERE username_key = ? AND id <> ?", (key, user_id)).fetchone():
            raise ApiError(409, "用户名已被使用，请换一个")
        cur = tx.execute("UPDATE users SET username = ?, username_key = ?, updated_at = ? WHERE id = ?", (name, key, now_s, user_id))
        if cur.rowcount == 0:
            raise ApiError(404, "账号不存在")
        row = tx.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return public_user(row)


def change_password(user_id: int, old_password: str | None, new_password: str, keep_token: str | None = None) -> dict[str, Any]:
    """修改管理员密码（学生账号使用微信登录，没有密码）。成功后注销该账号的其他会话，保留当前会话。"""
    new_pw = validate_password(new_password)
    now_s = now_iso()
    keep_hash = _token_hash(keep_token) if keep_token else None
    with transaction() as tx:
        row = tx.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise ApiError(404, "账号不存在")
        if row["role"] != "admin":
            raise ApiError(403, "学生账号使用微信登录，无需设置密码")
        if not row["password_hash"] or not old_password or not verify_password(old_password, row["password_hash"]):
            raise ApiError(400, "原密码不正确")
        if verify_password(new_pw, row["password_hash"]):
            raise ApiError(400, "新密码不能与原密码相同")
        pw_hash = hash_password(new_pw)
        tx.execute("UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?", (pw_hash, now_s, user_id))
        if keep_hash:
            tx.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash <> ?", (user_id, keep_hash))
        else:
            tx.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        row = tx.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return public_user(row)

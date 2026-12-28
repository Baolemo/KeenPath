"""小橘练习 API（测试版）。FastAPI 应用入口。

启动：
    uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import urllib.parse
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, config, core
from .core import ApiError
from .db import connect, init_db

PROJECT_DIR = config.PROJECT_DIR
WEB_DIST = PROJECT_DIR / "web" / "dist"       # D:\初中\web\dist（学生端构建产物）
ADMIN_DIR = config.BACKEND_DIR / "admin"      # D:\初中\后端\admin（管理后台源码）


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="小橘练习 API", version="0.1.0-test", lifespan=lifespan, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")


@app.exception_handler(ApiError)
async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


# ------------------------------------------------------------------ 依赖
# 鉴权统一使用 Authorization: Bearer <会话 token>。token 只在登录响应中返回一次，
# 数据库只保存其 SHA-256 哈希（sessions 表），30 天过期。

def extract_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer":
        return None
    token = token.strip()
    return token or None


def current_user(authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    token = extract_token(authorization)
    if not token:
        raise ApiError(401, "请先登录")
    user = auth.get_session_user(token)
    if user is None:
        raise ApiError(401, "登录已过期，请重新登录")
    return user


def require_student(user: Annotated[dict[str, Any], Depends(current_user)]) -> str:
    """学生端接口：只接受学生账号，返回其用户 id 作为 student_id。"""
    if user["role"] != "student":
        raise ApiError(403, "请使用学生账号登录")
    return str(user["id"])


def optional_student(authorization: Annotated[str | None, Header()] = None) -> str:
    """公开题目接口：带有效学生 token 时按该学生固定选项顺序，否则用匿名种子。"""
    token = extract_token(authorization)
    if token:
        user = auth.get_session_user(token)
        if user is not None and user["role"] == "student":
            return str(user["id"])
    return "anonymous"


def require_admin(user: Annotated[dict[str, Any], Depends(current_user)]) -> dict[str, Any]:
    """后台接口：只接受管理员账号，返回管理员用户行（用于日志操作人）。"""
    if user["role"] != "admin":
        raise ApiError(403, "需要管理员权限")
    return user


def db_conn():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


# ------------------------------------------------------------------ 请求模型

class AttemptIn(BaseModel):
    questionId: str = Field(min_length=1, max_length=64)
    optionId: str = Field(min_length=1, max_length=8)
    contentVersion: str | None = Field(default=None, max_length=32)
    clientAttemptId: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class ReviewIn(BaseModel):
    action: Literal["approve", "reject", "reset"]
    note: str = Field(default="", max_length=300)


class PublishIn(BaseModel):
    published: bool


class BatchIn(BaseModel):
    action: Literal["approve_publish", "approve", "reject", "reset", "unpublish"]
    scope: dict[str, Any] = Field(default_factory=dict)
    note: str = Field(default="", max_length=300)


class IdentifierLoginIn(BaseModel):
    identifier: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class AdminSetupIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=128)
    phone: str | None = Field(default=None, max_length=20)


class WechatMockLoginIn(BaseModel):
    state: str = Field(min_length=1, max_length=256)
    wxid: str = Field(min_length=1, max_length=64)


class WechatExchangeIn(BaseModel):
    ticket: str = Field(min_length=1, max_length=256)


class PrefsIn(BaseModel):
    grade: int = Field(ge=7, le=9)
    subject: str = Field(min_length=1, max_length=20)


class SessionIn(BaseModel):
    grade: int = Field(ge=7, le=9)
    subject: str = Field(min_length=1, max_length=20)
    topics: list[str] = Field(default_factory=list, max_length=50)
    count: int = Field(ge=1, le=500)
    order: Literal["random", "order"] = "random"


class SessionAnswerIn(BaseModel):
    seq: int = Field(ge=1, le=500)
    optionId: str = Field(min_length=1, max_length=8)
    contentVersion: str | None = Field(default=None, max_length=32)
    clientAttemptId: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class UsernameIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)


class PasswordIn(BaseModel):
    oldPassword: str | None = Field(default=None, max_length=128)
    newPassword: str = Field(min_length=1, max_length=128)


# ------------------------------------------------------------------ 认证与账号

# 学生端只保留微信登录。手机号验证码登录与学生密码登录已全部下线。
# 微信 OAuth2 授权码流程（开放平台「网站应用」）：
#   authorize 发一次性 state → 微信扫码 → callback 校验 state、用 code 换 openid → 发一次性 ticket →
#   浏览器落到前端 /wechat/callback?ticket=... → exchange 用 ticket 换 Bearer token（token 不进入 URL）。

@app.get("/api/auth/wechat/config")
def auth_wechat_config() -> dict[str, Any]:
    """enabled = 已配置 WECHAT_APP_ID / WECHAT_APP_SECRET；未配置时 mock = true（测试模式）。"""
    return auth.wechat_config()


@app.post("/api/auth/wechat/authorize")
def auth_wechat_authorize() -> dict[str, Any]:
    """生成一次性 state（5 分钟有效）。已配置微信参数时返回扫码授权 URL；测试模式只返回 state。"""
    return auth.wechat_authorize()


@app.get("/api/auth/wechat/callback", include_in_schema=False)
def auth_wechat_callback(
    code: Annotated[str | None, Query(max_length=512)] = None,
    state: Annotated[str | None, Query(max_length=256)] = None,
) -> RedirectResponse:
    """微信授权回调（浏览器跳转）。成功/失败都 302 回前端回调页；会话 token 不在这里签发，不进入 URL。"""
    try:
        target = auth.wechat_callback(code or "", state or "")
    except ApiError as exc:
        target = "/wechat/callback?" + urllib.parse.urlencode({"error": exc.detail})
    return RedirectResponse(target, status_code=302, headers={"Cache-Control": "no-store"})


@app.post("/api/auth/wechat/exchange")
def auth_wechat_exchange(body: WechatExchangeIn) -> dict[str, Any]:
    """前端回调页用一次性 ticket 换取会话 token。"""
    return auth.wechat_exchange_ticket(body.ticket)


@app.post("/api/auth/wechat/mock-login")
def auth_wechat_mock_login(body: WechatMockLoginIn) -> dict[str, Any]:
    """测试模式专用：模拟微信身份登录。配置了微信参数后返回 404。"""
    return auth.wechat_mock_login(body.state, body.wxid)


@app.post("/api/auth/admin/login")
def auth_admin_login(body: IdentifierLoginIn) -> dict[str, Any]:
    """管理员登录：用户名或手机号 + 密码。"""
    return auth.password_login(body.identifier, body.password)


@app.get("/api/auth/admin-setup-status")
def auth_admin_setup_status(conn=Depends(db_conn)) -> dict[str, bool]:
    return {"needsSetup": auth.needs_admin_setup(conn)}


@app.post("/api/auth/admin/setup")
def auth_admin_setup(body: AdminSetupIn) -> dict[str, Any]:
    """创建首个管理员账号（用户名 + 密码 + 可选手机号）；已有管理员时一律拒绝。"""
    return auth.admin_setup(body.username, body.password, body.phone)


@app.post("/api/auth/logout")
def auth_logout(authorization: Annotated[str | None, Header()] = None) -> dict[str, bool]:
    auth.revoke_session(extract_token(authorization))
    return {"ok": True}


@app.get("/api/auth/me")
def auth_me(user: Annotated[dict[str, Any], Depends(current_user)]) -> dict[str, Any]:
    return {"user": auth.public_user(user)}


@app.put("/api/me/username")
def me_username(body: UsernameIn, user: Annotated[dict[str, Any], Depends(current_user)]) -> dict[str, Any]:
    return {"user": auth.change_username(int(user["id"]), body.username)}


@app.put("/api/me/password")
def me_password(
    body: PasswordIn,
    user: Annotated[dict[str, Any], Depends(current_user)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    return {"user": auth.change_password(int(user["id"]), body.oldPassword, body.newPassword, extract_token(authorization))}


# ------------------------------------------------------------------ 公共接口

@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/meta")
def meta(conn=Depends(db_conn)) -> dict[str, Any]:
    return core.get_meta(conn)


@app.get("/api/questions")
def questions(
    grade: Annotated[int, Query(ge=7, le=9)],
    subject: Annotated[str, Query(min_length=1, max_length=20)],
    topic: Annotated[str | None, Query(max_length=40)] = None,
    student_id: str = Depends(optional_student),
    conn=Depends(db_conn),
) -> dict[str, Any]:
    items = core.list_questions(conn, student_id, grade, subject, topic or None)
    return {"items": items, "total": len(items)}


@app.post("/api/attempts")
def create_attempt(body: AttemptIn, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    return core.submit_attempt(conn, student_id, body.questionId, body.optionId, body.contentVersion, body.clientAttemptId)


@app.get("/api/mistakes")
def mistakes(
    grade: Annotated[int | None, Query(ge=7, le=9)] = None,
    subject: Annotated[str | None, Query(max_length=20)] = None,
    student_id: str = Depends(require_student),
    conn=Depends(db_conn),
) -> dict[str, Any]:
    items = core.list_mistakes(conn, student_id, grade, subject or None)
    return {"items": items, "total": len(items)}


@app.delete("/api/mistakes/{question_id}")
def delete_mistake(question_id: str, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, bool]:
    core.remove_mistake(conn, student_id, question_id)
    return {"ok": True}


@app.get("/api/favorites")
def favorites(student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    items = core.list_favorites(conn, student_id)
    return {"items": items, "total": len(items)}


@app.put("/api/favorites/{question_id}")
def put_favorite(question_id: str, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    core.add_favorite(conn, student_id, question_id)
    return {"ok": True, "favorited": True}


@app.delete("/api/favorites/{question_id}")
def delete_favorite(question_id: str, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    core.remove_favorite(conn, student_id, question_id)
    return {"ok": True, "favorited": False}


@app.get("/api/notes")
def notes(
    grade: Annotated[int | None, Query(ge=7, le=9)] = None,
    subject: Annotated[str | None, Query(max_length=20)] = None,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    items = core.list_notes(conn, grade, subject or None)
    return {"items": items, "total": len(items)}


@app.get("/api/stats")
def stats(student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    return core.get_stats(conn, student_id)


@app.get("/api/overview")
def overview(student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """学生端首页只读汇总（今日进度、连续天数、累计、学科进度、最近答题）。"""
    return core.get_overview(conn, student_id)


# ------------------------------------------------------------------ 学习偏好 / 练习会话 / 首页摘要（P0）

@app.get("/api/prefs")
def prefs_get(student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """当前生效的学习偏好：已保存 > 老账号沿用上次学科（derived）> 需要首次设置（onboarding）。"""
    return core.get_prefs(conn, student_id)


@app.put("/api/prefs")
def prefs_put(body: PrefsIn, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """保存首次/修改学习偏好（年级 + 首选学科），只接受有已上架题目的组合。"""
    return core.set_prefs(conn, student_id, body.grade, body.subject)


@app.get("/api/home")
def home(student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """学生首页只读汇总。读操作不创建会话、不改变学习数据。"""
    return core.get_home(conn, student_id)


@app.post("/api/practice/sessions")
def practice_session_create(body: SessionIn, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """学生点击「开始练习」后创建练习会话并冻结题序；该生之前未完成的会话标记为已放弃。"""
    return core.create_session(conn, student_id, body.grade, body.subject, body.topics, body.count, body.order)


@app.get("/api/practice/sessions/active")
def practice_session_active(student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """当前未完成的练习会话摘要（只读）。"""
    return {"session": core.get_active_session(conn, student_id)}


@app.get("/api/practice/sessions/{session_id}")
def practice_session_get(session_id: str, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """恢复指定会话（只读，不自动提交任何答案）。"""
    return core.get_session(conn, student_id, session_id)


@app.post("/api/practice/sessions/{session_id}/answers")
def practice_session_answer(session_id: str, body: SessionAnswerIn, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """会话内提交一题：同一会话同一题只记一次分；重复提交 / 重试返回首次判分结果。"""
    return core.submit_session_answer(conn, student_id, session_id, body.seq, body.optionId, body.contentVersion, body.clientAttemptId)


@app.post("/api/practice/sessions/{session_id}/abandon")
def practice_session_abandon(session_id: str, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """放弃未完成练习（已作答记录保留）。"""
    return core.abandon_session(conn, student_id, session_id)


@app.get("/api/practice/sessions/{session_id}/result")
def practice_session_result(session_id: str, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """答题完成结果页数据（后端统计：题量、对错、正确率、用时、知识点掌握、错题列表）。"""
    return core.get_session_result(conn, student_id, session_id)


# ------------------------------------------------------------------ 后台接口

@app.get("/api/admin/summary")
def admin_summary(_: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_summary(conn)


@app.get("/api/admin/questions")
def admin_questions(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    grade: Annotated[int | None, Query(ge=7, le=9)] = None,
    subject: Annotated[str | None, Query(max_length=20)] = None,
    reviewStatus: Annotated[Literal["pending", "approved", "rejected"] | None, Query()] = None,
    published: Annotated[bool | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=60)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    pageSize: Annotated[int, Query(ge=1, le=100)] = 20,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_list_questions(conn, grade=grade, subject=subject or None, review_status=reviewStatus, published=published, keyword=q or None, page=page, page_size=pageSize)


@app.post("/api/admin/questions/{question_id}/review")
def admin_review(question_id: str, body: ReviewIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_review(conn, question_id, body.action, body.note.strip(), actor=admin["username"])


@app.post("/api/admin/questions/{question_id}/publish")
def admin_publish(question_id: str, body: PublishIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_publish(conn, question_id, body.published, actor=admin["username"])


@app.post("/api/admin/batch/preview")
def admin_batch_preview(body: BatchIn, _: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_batch_preview(conn, body.action, body.scope)


@app.post("/api/admin/batch")
def admin_batch(body: BatchIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_batch(conn, body.action, body.scope, body.note.strip(), actor=admin["username"])


@app.get("/api/admin/logs")
def admin_logs(_: Annotated[dict[str, Any], Depends(require_admin)], limit: Annotated[int, Query(ge=1, le=200)] = 30, conn=Depends(db_conn)) -> dict[str, Any]:
    return {"items": core.admin_logs(conn, limit)}


# ------------------------------------------------------------------ 静态资源（前端与管理后台）

@app.get("/admin", include_in_schema=False)
@app.get("/admin/", include_in_schema=False)
def admin_page() -> FileResponse:
    index = ADMIN_DIR / "index.html"
    if not index.exists():
        raise ApiError(404, "管理后台页面不存在")
    return FileResponse(index, headers={"Cache-Control": "no-store"})


if ADMIN_DIR.exists():
    app.mount("/admin-assets", StaticFiles(directory=ADMIN_DIR), name="admin-assets")

if (WEB_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")


@app.get("/", include_in_schema=False)
@app.get("/wechat/callback", include_in_schema=False)
def index() -> FileResponse:
    """学生端单页应用入口。`/wechat/callback` 是微信登录落地页（前端读取 ticket / error 并清理地址栏）。"""
    page = WEB_DIST / "index.html"
    if not page.exists():
        raise ApiError(404, "前端尚未构建，请先在 web 目录执行 npm run build")
    return FileResponse(page, headers={"Cache-Control": "no-cache"})

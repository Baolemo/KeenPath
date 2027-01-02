"""小橘练习 API（测试版）。FastAPI 应用入口。

启动：
    uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import json
import urllib.parse
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, Query, Request, Response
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


app = FastAPI(title="小橘练习 API", version=config.APP_VERSION, lifespan=lifespan, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")


@app.exception_handler(ApiError)
async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """P3-B 安全响应头：所有响应统一附加。"""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


def client_ip(request: Request) -> str:
    """客户端 IP：Nginx 反代后（XIAOJU_TRUST_PROXY=1）取 X-Forwarded-For 首段，否则取连接地址。"""
    if config.trust_proxy():
        forwarded = request.headers.get("x-forwarded-for", "")
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else ""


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
    # P4-A：subject 可省略（仅切换年级 / 册别时沿用已保存学科）
    subject: str | None = Field(default=None, min_length=1, max_length=20)
    term: Literal["up", "down"] | None = None


class SessionIn(BaseModel):
    grade: int = Field(ge=7, le=9)
    subject: str = Field(min_length=1, max_length=20)
    topics: list[str] = Field(default_factory=list, max_length=50)
    count: int = Field(ge=1, le=500)
    order: Literal["random", "order"] = "random"
    term: Literal["up", "down"] | None = None


class SetTermIn(BaseModel):
    """P4-A 批量设置册别：按勾选 ids 或 年级+学科 条件。"""
    ids: list[str] | None = Field(default=None, max_length=200)
    grade: int | None = Field(default=None, ge=7, le=9)
    subject: str | None = Field(default=None, max_length=20)
    fromTerm: Literal["up", "down"] | None = None
    toTerm: Literal["up", "down"]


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
def auth_wechat_exchange(body: WechatExchangeIn, request: Request) -> dict[str, Any]:
    """前端回调页用一次性 ticket 换取会话 token。"""
    return auth.wechat_exchange_ticket(body.ticket, ip=client_ip(request))


@app.post("/api/auth/wechat/mock-login")
def auth_wechat_mock_login(body: WechatMockLoginIn, request: Request) -> dict[str, Any]:
    """测试模式专用：模拟微信身份登录。配置了微信参数后返回 404；生产环境返回 403。"""
    return auth.wechat_mock_login(body.state, body.wxid, ip=client_ip(request))


@app.post("/api/auth/admin/login")
def auth_admin_login(body: IdentifierLoginIn, request: Request) -> dict[str, Any]:
    """管理员登录：用户名或手机号 + 密码（失败锁定见 auth.password_login）。"""
    return auth.password_login(body.identifier, body.password, ip=client_ip(request))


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
def meta(
    term: Annotated[Literal["up", "down"] | None, Query()] = None,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    """题库目录统计；term 可选（不传 = 全部，响应结构与空库行为不变）。"""
    return core.get_meta(conn, term)


@app.get("/api/questions")
def questions(
    grade: Annotated[int, Query(ge=7, le=9)],
    subject: Annotated[str, Query(min_length=1, max_length=20)],
    topic: Annotated[str | None, Query(max_length=40)] = None,
    term: Annotated[Literal["up", "down"] | None, Query()] = None,
    student_id: str = Depends(optional_student),
    conn=Depends(db_conn),
) -> dict[str, Any]:
    items = core.list_questions(conn, student_id, grade, subject, topic or None, term)
    return {"items": items, "total": len(items)}


@app.post("/api/attempts")
def create_attempt(body: AttemptIn, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    return core.submit_attempt(conn, student_id, body.questionId, body.optionId, body.contentVersion, body.clientAttemptId)


@app.get("/api/mistakes")
def mistakes(
    grade: Annotated[int | None, Query(ge=7, le=9)] = None,
    subject: Annotated[str | None, Query(max_length=20)] = None,
    term: Annotated[Literal["up", "down"] | None, Query()] = None,
    student_id: str = Depends(require_student),
    conn=Depends(db_conn),
) -> dict[str, Any]:
    items = core.list_mistakes(conn, student_id, grade, subject or None, term)
    return {"items": items, "total": len(items)}


@app.delete("/api/mistakes/{question_id}")
def delete_mistake(question_id: str, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, bool]:
    core.remove_mistake(conn, student_id, question_id)
    return {"ok": True}


@app.get("/api/favorites")
def favorites(
    term: Annotated[Literal["up", "down"] | None, Query()] = None,
    student_id: str = Depends(require_student),
    conn=Depends(db_conn),
) -> dict[str, Any]:
    items = core.list_favorites(conn, student_id, term)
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
    term: Annotated[Literal["up", "down"] | None, Query()] = None,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    items = core.list_notes(conn, grade, subject or None, term)
    return {"items": items, "total": len(items)}


@app.get("/api/stats")
def stats(
    term: Annotated[Literal["up", "down"] | None, Query()] = None,
    student_id: str = Depends(require_student),
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.get_stats(conn, student_id, term)


@app.get("/api/overview")
def overview(
    term: Annotated[Literal["up", "down"] | None, Query()] = None,
    student_id: str = Depends(require_student),
    conn=Depends(db_conn),
) -> dict[str, Any]:
    """学生端首页只读汇总（今日进度、连续天数、累计、学科进度、最近答题）；term 可选，过滤统计口径。"""
    return core.get_overview(conn, student_id, term)


@app.get("/api/report")
def report(
    term: Annotated[Literal["up", "down"] | None, Query()] = None,
    student_id: str = Depends(require_student),
    conn=Depends(db_conn),
) -> dict[str, Any]:
    """成绩单页（P4-A）：按册统计卡 + 分学科正确率 + 最近 5 次练习；term 缺省 = 全部。"""
    return core.get_report(conn, student_id, term)


# ------------------------------------------------------------------ 学习偏好 / 练习会话 / 首页摘要（P0）

@app.get("/api/prefs")
def prefs_get(student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """当前生效的学习偏好：已保存 > 老账号沿用上次学科（derived）> 需要首次设置（onboarding）。"""
    return core.get_prefs(conn, student_id)


@app.put("/api/prefs")
def prefs_put(body: PrefsIn, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """保存首次/修改学习偏好（年级 + 可选学科 + 可选册别），只接受有已上架题目的组合；仅切换册别时沿用已保存学科。"""
    return core.set_prefs(conn, student_id, body.grade, body.subject, body.term)


@app.get("/api/home")
def home(student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """学生首页只读汇总。读操作不创建会话、不改变学习数据。"""
    return core.get_home(conn, student_id)


@app.post("/api/practice/sessions")
def practice_session_create(body: SessionIn, student_id: str = Depends(require_student), conn=Depends(db_conn)) -> dict[str, Any]:
    """学生点击「开始练习」后创建练习会话并冻结题序；该生之前未完成的会话标记为已放弃。term 缺省取已保存册别。"""
    return core.create_session(conn, student_id, body.grade, body.subject, body.topics, body.count, body.order, body.term)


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
    term: Annotated[Literal["up", "down"] | None, Query()] = None,
    retired: Annotated[bool, Query()] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    pageSize: Annotated[int, Query(ge=1, le=100)] = 20,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_list_questions(conn, grade=grade, subject=subject or None, review_status=reviewStatus, published=published, keyword=q or None, page=page, page_size=pageSize, term=term, retired=retired)


@app.get("/api/admin/subjects")
def admin_subjects(_: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    """学科与上架（P4-A）：按 年级 × 学科 × 册别 的题量 / 已发布 / 待审 / 已下线。"""
    return core.admin_subjects(conn)


@app.post("/api/admin/questions/set-term")
def admin_set_term(body: SetTermIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    """批量设置题目册别（勾选 ids 或 年级+学科条件），写操作日志。"""
    return core.admin_set_term(conn, body.model_dump(), actor=admin["username"])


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


# ------------------------------------------------------------------ 后台接口（P2）：题库导入 / 知识点 / AI 模型 / 自动审核 / 异常隔离 / 学习分析

class ImportIn(BaseModel):
    text: str | None = Field(default=None, max_length=2_200_000)
    bank: list[dict[str, Any]] | None = None


class NoteUpsertIn(BaseModel):
    grade: int = Field(ge=7, le=9)
    subject: str = Field(min_length=1, max_length=20)
    topic: str = Field(min_length=1, max_length=40)
    note: str = Field(min_length=1, max_length=500)
    count: int | None = Field(default=None, ge=0, le=1_000_000)
    previousNote: str | None = Field(default=None, max_length=500)


class AiModelIn(BaseModel):
    provider: str = Field(min_length=1, max_length=40)
    model_id: str = Field(min_length=1, max_length=80)
    purpose: Literal["review", "explain", "both"] = "review"
    base_url: str = Field(min_length=1, max_length=300)
    api_key_env: str = Field(min_length=1, max_length=60)
    free_status: Literal["free", "pending", "unknown"] = "pending"
    license_basis: str = Field(default="", max_length=200)
    verified_at: str | None = Field(default=None, max_length=40)
    daily_limit: int = Field(default=50, ge=1, le=1000)
    enabled: bool = False


class AutoReviewRunIn(BaseModel):
    scope: dict[str, Any] = Field(default_factory=dict)
    useAi: bool = False
    limit: int = Field(default=50, ge=1, le=100)


class AutoReviewExplainIn(BaseModel):
    question_id: str = Field(min_length=1, max_length=64)
    apply: bool = False


class AutoReviewPauseIn(BaseModel):
    paused: bool


class AutoReviewSettingsIn(BaseModel):
    auto_publish_enabled: bool | None = None
    source_original_confirmed: bool | None = None
    ai_log_retention_days: int | None = Field(default=None, ge=1, le=365)


class QuarantineRevalidateIn(BaseModel):
    useAi: bool = False


class QuarantineResolveIn(BaseModel):
    action: Literal["approve_publish", "approve", "reject", "release"]
    note: str = Field(default="", max_length=300)


class OrderCreateIn(BaseModel):
    planId: int = Field(ge=1)


class FeedbackIn(BaseModel):
    type: Literal["question_error", "suggestion", "other"]
    questionId: str | None = Field(default=None, max_length=64)
    content: str = Field(min_length=1, max_length=1000)


class PlanSaveIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=20)
    description: str = Field(default="", max_length=200)
    durationDays: int = Field(ge=1, le=3650)
    priceCents: int = Field(ge=0, le=10_000_000)
    originalPriceCents: int = Field(default=0, ge=0, le=10_000_000)
    features: list[str] = Field(default_factory=list, max_length=10)
    enabled: bool = True
    sortOrder: int = Field(default=0, ge=0, le=9999)


class PlanToggleIn(BaseModel):
    enabled: bool


class RefundIn(BaseModel):
    note: str = Field(default="", max_length=300)


class FeedbackResolveIn(BaseModel):
    action: Literal["resolve", "reject"]
    note: str = Field(default="", max_length=300)


class AdminCreateIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=128)
    phone: str | None = Field(default=None, max_length=20)


class AdminResetPasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class SystemSettingsIn(BaseModel):
    membership_enabled: bool | None = None
    feedback_enabled: bool | None = None
    site_notice: str | None = Field(default=None, max_length=200)
    consent_enforced: bool | None = None
    contact_info: str | None = Field(default=None, max_length=200)


# ------------------------------------------------------------------ P3-B 请求模型

class LegalConsentIn(BaseModel):
    docTypes: list[str] = Field(min_length=1, max_length=10)


class DeletionRequestIn(BaseModel):
    confirm: str = Field(min_length=1, max_length=20)
    reason: str = Field(default="", max_length=200)


class MiniLoginIn(BaseModel):
    code: str | None = Field(default=None, max_length=128)
    mockWxid: str | None = Field(default=None, max_length=64)


class ComplianceUnlockIn(BaseModel):
    key: str = Field(min_length=1, max_length=120)


@app.post("/api/admin/import/preview")
def admin_import_preview(body: ImportIn, _: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    """只读预检：不写库，返回每行的处理动作与统计。"""
    return core.admin_import_preview(conn, body.model_dump())


@app.post("/api/admin/import/commit")
def admin_import_commit(body: ImportIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    """事务导入：新题待审未上架；内容变化的题生成新版本并重置待审。"""
    return core.admin_import_commit(conn, body.model_dump(), actor=admin["username"])


@app.get("/api/admin/topics")
def admin_topics(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    grade: Annotated[int | None, Query(ge=7, le=9)] = None,
    subject: Annotated[str | None, Query(max_length=20)] = None,
    q: Annotated[str | None, Query(max_length=40)] = None,
    term: Annotated[Literal["up", "down"] | None, Query()] = None,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_topics(conn, grade=grade, subject=subject or None, q=q or None, term=term)


@app.get("/api/admin/notes")
def admin_notes(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    grade: Annotated[int | None, Query(ge=7, le=9)] = None,
    subject: Annotated[str | None, Query(max_length=20)] = None,
    topic: Annotated[str | None, Query(max_length=40)] = None,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return {"items": core.admin_notes_list(conn, grade=grade, subject=subject or None, topic=topic or None)}


@app.put("/api/admin/notes")
def admin_note_upsert(body: NoteUpsertIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_note_upsert(conn, body.model_dump(), actor=admin["username"])


@app.get("/api/admin/ai/models")
def admin_ai_models(_: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_ai_models_list(conn)


@app.post("/api/admin/ai/models")
def admin_ai_model_create(body: AiModelIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_ai_model_save(conn, body.model_dump(), actor=admin["username"])


@app.put("/api/admin/ai/models/{model_id}")
def admin_ai_model_update(model_id: int, body: AiModelIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_ai_model_save(conn, body.model_dump(), row_id=model_id, actor=admin["username"])


@app.post("/api/admin/ai/models/{model_id}/test")
def admin_ai_model_test(model_id: int, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_ai_model_test(conn, model_id, actor=admin["username"])


@app.get("/api/admin/ai/calls")
def admin_ai_calls(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return {"items": core.admin_ai_calls(conn, limit)}


@app.post("/api/admin/ai/calls/cleanup")
def admin_ai_calls_cleanup(admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    """清理已过期的 AI 调用日志（与容量页清理同口径）。"""
    return core.admin_capacity_cleanup(conn, actor=admin["username"])


@app.get("/api/admin/auto-review/summary")
def admin_auto_review_summary(_: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_auto_review_summary(conn)


@app.post("/api/admin/auto-review/run")
def admin_auto_review_run(body: AutoReviewRunIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_auto_review_run(conn, body.scope, body.useAi, body.limit, actor=admin["username"])


@app.post("/api/admin/auto-review/explain")
def admin_auto_review_explain(body: AutoReviewExplainIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_auto_review_explain(conn, body.question_id, body.apply, actor=admin["username"])


@app.get("/api/admin/auto-review/jobs")
def admin_auto_review_jobs(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_auto_review_jobs(conn, limit)


@app.post("/api/admin/auto-review/pause")
def admin_auto_review_pause(body: AutoReviewPauseIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_auto_review_pause(conn, body.paused, actor=admin["username"])


@app.put("/api/admin/auto-review/settings")
def admin_auto_review_settings(body: AutoReviewSettingsIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_auto_review_settings(conn, body.model_dump(exclude_none=True), actor=admin["username"])


@app.get("/api/admin/quarantine")
def admin_quarantine(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    status: Annotated[str, Query(max_length=20)] = "open",
    grade: Annotated[int | None, Query(ge=7, le=9)] = None,
    subject: Annotated[str | None, Query(max_length=20)] = None,
    reason: Annotated[str | None, Query(max_length=40)] = None,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_quarantine_list(conn, status=status, grade=grade, subject=subject or None, reason=reason or None)


@app.post("/api/admin/quarantine/{item_id}/revalidate")
def admin_quarantine_revalidate(item_id: int, body: QuarantineRevalidateIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_quarantine_revalidate(conn, item_id, body.useAi, actor=admin["username"])


@app.post("/api/admin/quarantine/{item_id}/resolve")
def admin_quarantine_resolve(item_id: int, body: QuarantineResolveIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_quarantine_resolve(conn, item_id, body.action, body.note.strip(), actor=admin["username"])


@app.get("/api/admin/analytics/overview")
def admin_analytics_overview(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    days: Annotated[int, Query(ge=1, le=60)] = 14,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_analytics_overview(conn, days)


@app.get("/api/admin/analytics/questions")
def admin_analytics_questions(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    grade: Annotated[int | None, Query(ge=7, le=9)] = None,
    subject: Annotated[str | None, Query(max_length=20)] = None,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_analytics_questions(conn, limit, grade=grade, subject=subject or None)


@app.get("/api/admin/analytics/topics")
def admin_analytics_topics(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    grade: Annotated[int | None, Query(ge=7, le=9)] = None,
    subject: Annotated[str | None, Query(max_length=20)] = None,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_analytics_topics(conn, grade=grade, subject=subject or None)


@app.get("/api/admin/users")
def admin_users(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    page: Annotated[int, Query(ge=1)] = 1,
    pageSize: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str | None, Query(max_length=40)] = None,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_users_list(conn, page=page, page_size=pageSize, q=q or None)


@app.get("/api/admin/capacity")
def admin_capacity(_: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_capacity(conn)


@app.post("/api/admin/capacity/cleanup")
def admin_capacity_cleanup(admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_capacity_cleanup(conn, actor=admin["username"])


# ------------------------------------------------------------------ P3-A 学生端：会员与订单

@app.get("/api/membership/plans")
def membership_plans(student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.membership_plans(conn)


@app.get("/api/membership/me")
def membership_me(student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.membership_me(conn, int(student_id))


@app.post("/api/membership/orders")
def membership_create_order(body: OrderCreateIn, student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.membership_create_order(int(student_id), body.planId)


@app.get("/api/membership/orders")
def membership_orders(student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> list[dict[str, Any]]:
    return core.membership_orders(conn, int(student_id))


@app.post("/api/membership/orders/{order_id}/mock-pay")
def membership_mock_pay(order_id: int, student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.membership_mock_pay(int(student_id), order_id)


@app.post("/api/membership/orders/{order_id}/cancel")
def membership_cancel_order(order_id: int, student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.membership_cancel_order(int(student_id), order_id)


@app.post("/api/membership/orders/{order_id}/prepay")
def membership_prepay(order_id: int, student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.membership_prepay(int(student_id), order_id)


# ------------------------------------------------------------------ P3-A 学生端：反馈

@app.post("/api/feedback")
def feedback_create(body: FeedbackIn, student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.student_feedback_create(conn, int(student_id), body.model_dump())


@app.get("/api/feedback/mine")
def feedback_mine(student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> list[dict[str, Any]]:
    return core.student_feedback_mine(conn, int(student_id))


# ------------------------------------------------------------------ P3-A 管理端：套餐 / 订单 / 会员

@app.get("/api/admin/plans")
def admin_plans(_: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_plans_list(conn)


@app.post("/api/admin/plans")
def admin_plan_create(body: PlanSaveIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_plan_save(conn, body.model_dump(), actor=admin["username"])


@app.put("/api/admin/plans/{plan_id}")
def admin_plan_update(plan_id: int, body: PlanSaveIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_plan_save(conn, body.model_dump(), row_id=plan_id, actor=admin["username"])


@app.post("/api/admin/plans/{plan_id}/toggle")
def admin_plan_toggle(plan_id: int, body: PlanToggleIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_plan_toggle(conn, plan_id, body.enabled, actor=admin["username"])


@app.get("/api/admin/orders")
def admin_orders(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    status: Annotated[str | None, Query(max_length=20)] = None,
    q: Annotated[str | None, Query(max_length=64)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    pageSize: Annotated[int, Query(ge=1, le=100)] = 20,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_orders_list(conn, status=status or None, q=q or None, page=page, page_size=pageSize)


@app.post("/api/admin/orders/{order_id}/refund")
def admin_order_refund(order_id: int, body: RefundIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_order_refund(conn, order_id, body.note.strip(), actor=admin["username"])


@app.get("/api/admin/members")
def admin_members(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    status: Annotated[str, Query(max_length=20)] = "active",
    q: Annotated[str | None, Query(max_length=40)] = None,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_members_list(conn, status=status, q=q or None)


@app.get("/api/admin/users/{user_id}")
def admin_user_detail(user_id: int, _: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_user_detail(conn, user_id)


# ------------------------------------------------------------------ P3-A 管理端：反馈

@app.get("/api/admin/feedback")
def admin_feedback(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    status: Annotated[str | None, Query(max_length=20)] = None,
    type: Annotated[str | None, Query(max_length=20)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    pageSize: Annotated[int, Query(ge=1, le=100)] = 20,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_feedback_list(conn, status=status or None, type_=type or None, page=page, page_size=pageSize)


@app.post("/api/admin/feedback/{feedback_id}/resolve")
def admin_feedback_resolve(feedback_id: int, body: FeedbackResolveIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_feedback_resolve(conn, feedback_id, body.action, body.note.strip(), actor=admin["username"])


# ------------------------------------------------------------------ P3-A 管理端：管理员账号

@app.get("/api/admin/admins")
def admin_admins(admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> list[dict[str, Any]]:
    return core.admin_admins_list(conn, int(admin["id"]))


@app.post("/api/admin/admins")
def admin_admin_create(body: AdminCreateIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_admin_create(body.model_dump(), actor=admin["username"])


@app.post("/api/admin/admins/{admin_id}/disable")
def admin_admin_disable(admin_id: int, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_admin_set_disabled(admin_id, True, self_id=int(admin["id"]), actor=admin["username"])


@app.post("/api/admin/admins/{admin_id}/enable")
def admin_admin_enable(admin_id: int, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_admin_set_disabled(admin_id, False, self_id=int(admin["id"]), actor=admin["username"])


@app.post("/api/admin/admins/{admin_id}/reset-password")
def admin_admin_reset_password(
    admin_id: int,
    body: AdminResetPasswordIn,
    admin: Annotated[dict[str, Any], Depends(require_admin)],
    authorization: Annotated[str | None, Header()] = None,
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_admin_reset_password(admin_id, body.password, actor=admin["username"], keep_token=extract_token(authorization))


# ------------------------------------------------------------------ P3-A 管理端：系统设置与数据备份

@app.get("/api/admin/system")
def admin_system(_: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_system_info(conn)


@app.put("/api/admin/system/settings")
def admin_system_settings(body: SystemSettingsIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_system_settings_update(conn, body.model_dump(), actor=admin["username"])


@app.post("/api/admin/system/backup")
def admin_system_backup(admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_system_backup(conn, actor=admin["username"])


@app.get("/api/admin/system/backups")
def admin_system_backups(_: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> list[dict[str, Any]]:
    return core.admin_system_backups(conn)


# ------------------------------------------------------------------ P3-B 合规与账号数据

@app.get("/api/legal/docs")
def legal_docs(conn=Depends(db_conn)) -> dict[str, Any]:
    """合规文档列表（公开）。"""
    return core.legal_docs_list_public(conn)


@app.get("/api/legal/docs/{doc_type}")
def legal_doc_detail(doc_type: str, conn=Depends(db_conn)) -> dict[str, Any]:
    """合规文档正文（公开）：terms / privacy / minor。"""
    return core.legal_doc_detail_public(conn, doc_type)


@app.get("/api/me/account")
def me_account(student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> dict[str, Any]:
    """账号与数据：注销申请状态、同意记录与合规文档同意状态。"""
    return core.me_account(conn, int(student_id))


@app.post("/api/legal/consent")
def legal_consent(body: LegalConsentIn, student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> dict[str, Any]:
    """记录学生同意（幂等），返回与 /api/me/account 相同结构。"""
    return core.legal_consent(conn, int(student_id), body.docTypes)


@app.get("/api/me/export")
def me_export(student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> Response:
    """导出学生的个人数据（JSON 附件，不含密码与微信标识；10 分钟内最多 3 次）。"""
    payload, filename = core.me_export_payload(conn, int(student_id))
    return Response(
        content=json.dumps(payload, ensure_ascii=False, default=str),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/me/deletion-request")
def me_deletion_request(body: DeletionRequestIn, student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> dict[str, Any]:
    """提交注销申请：confirm 必须为「注销账号」；7 天冷静期内可撤销。"""
    return core.me_deletion_request(conn, int(student_id), body.confirm, body.reason)


@app.post("/api/me/deletion-request/cancel")
def me_deletion_cancel(student_id: Annotated[str, Depends(require_student)], conn=Depends(db_conn)) -> dict[str, Any]:
    """撤销待处理的注销申请。"""
    return core.me_deletion_cancel(conn, int(student_id))


# ------------------------------------------------------------------ P3-B 小程序登录

@app.get("/api/auth/wechat/mini/config")
def auth_wechat_mini_config() -> dict[str, Any]:
    """小程序登录配置状态（公开）：不返回 appId / secret。"""
    return auth.wechat_mini_config_public()


@app.post("/api/auth/wechat/mini-login")
def auth_wechat_mini_login(body: MiniLoginIn, request: Request) -> dict[str, Any]:
    """小程序登录：配置后走 jscode2session；未配置时非生产为 mock，生产 503。"""
    return auth.wechat_mini_login(body.code, body.mockWxid, ip=client_ip(request))


# ------------------------------------------------------------------ P3-B 管理端：合规与注销

@app.get("/api/admin/compliance")
def admin_compliance(_: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_compliance(conn)


@app.post("/api/admin/compliance/unlock")
def admin_compliance_unlock(body: ComplianceUnlockIn, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_compliance_unlock(conn, body.key, actor=admin["username"])


@app.get("/api/admin/deletion-requests")
def admin_deletion_requests(
    _: Annotated[dict[str, Any], Depends(require_admin)],
    status: Annotated[str, Query(max_length=20)] = "all",
    conn=Depends(db_conn),
) -> dict[str, Any]:
    return core.admin_deletion_requests(conn, status=status)


@app.post("/api/admin/deletion-requests/{request_id}/execute")
def admin_deletion_execute(request_id: int, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_deletion_execute(conn, request_id, actor=admin["username"])


@app.post("/api/admin/deletion-requests/{request_id}/cancel")
def admin_deletion_cancel(request_id: int, admin: Annotated[dict[str, Any], Depends(require_admin)], conn=Depends(db_conn)) -> dict[str, Any]:
    return core.admin_deletion_cancel(conn, request_id, actor=admin["username"])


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

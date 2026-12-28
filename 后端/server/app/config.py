"""运行配置。仅测试版默认值，生产部署请通过环境变量覆盖。"""
from __future__ import annotations

import os
from pathlib import Path

# 目录约定：D:\初中\后端\server 为后端源码，D:\初中\后端\data 为运行数据（数据库/日志），
# D:\初中 为项目根（web/dist 学生端构建产物在根下）。
SERVER_DIR = Path(__file__).resolve().parent.parent  # 后端/server
BACKEND_DIR = SERVER_DIR.parent                      # 后端
PROJECT_DIR = BACKEND_DIR.parent                     # 项目根 D:\初中
DATA_DIR = Path(os.environ.get("XIAOJU_DATA_DIR") or (BACKEND_DIR / "data")).resolve()
DB_PATH = Path(os.environ.get("XIAOJU_DB") or (DATA_DIR / "xiaoju.db")).resolve()

APP_VERSION = "0.2.0"


def env() -> str:
    """运行环境：XIAOJU_ENV 环境变量，默认 development；production 为生产环境。"""
    return (os.environ.get("XIAOJU_ENV") or "development").strip().lower() or "development"


def is_production() -> bool:
    return env() == "production"


def trust_proxy() -> bool:
    """生产部署在 Nginx 反代之后时设 XIAOJU_TRUST_PROXY=1，取 X-Forwarded-For 首段作为客户端 IP。"""
    return (os.environ.get("XIAOJU_TRUST_PROXY") or "").strip() == "1"


def _read_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return values
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, _, value = text.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def _load_dotenv() -> None:
    """读取项目根目录 .env 与 server/.env（后者优先）。只补充尚未存在的环境变量，不覆盖真实环境变量。"""
    merged: dict[str, str] = {}
    merged.update(_read_dotenv(PROJECT_DIR / ".env"))
    merged.update(_read_dotenv(SERVER_DIR / ".env"))
    for key, value in merged.items():
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()


def wechat_config() -> dict[str, object]:
    """微信开放平台「网站应用」参数，每次动态读取环境变量（便于测试覆盖）。"""
    app_id = (os.environ.get("WECHAT_APP_ID") or "").strip()
    app_secret = (os.environ.get("WECHAT_APP_SECRET") or "").strip()
    redirect_uri = (os.environ.get("WECHAT_REDIRECT_URI") or "").strip()
    return {
        "appId": app_id,
        "appSecret": app_secret,
        "redirectUri": redirect_uri,
        "enabled": bool(app_id and app_secret),
    }


def wechat_mini_config() -> dict[str, object]:
    """微信小程序登录参数：配置后 mini-login 走 jscode2session，未配置时非生产为 mock、生产 503。"""
    app_id = (os.environ.get("WECHAT_MINI_APP_ID") or "").strip()
    app_secret = (os.environ.get("WECHAT_MINI_APP_SECRET") or "").strip()
    return {
        "appId": app_id,
        "appSecret": app_secret,
        "enabled": bool(app_id and app_secret),
    }


def payment_config() -> dict[str, object]:
    """微信支付商户参数检测。全部非空视为 wechat 模式，否则 mock（测试模式，不发起真实扣款）。

    只返回 mode / configured 与原始读取值；任何接口都不得把商户参数原样返回给前端。
    """
    keys = (
        "WECHAT_PAY_MCH_ID",
        "WECHAT_PAY_APP_ID",
        "WECHAT_PAY_API_V3_KEY",
        "WECHAT_PAY_CERT_SERIAL",
        "WECHAT_PAY_PRIVATE_KEY_PATH",
        "WECHAT_PAY_NOTIFY_URL",
    )
    values = {key: (os.environ.get(key) or "").strip() for key in keys}
    configured = all(values.values())
    return {
        "values": values,
        "configured": configured,
        "mode": "wechat" if configured else "mock",
    }

"""P3-B 后端接口测试：合规文档与同意 / 数据导出与注销 / 登录限流 / 小程序登录 / 生产守卫 / 系统设置扩展。

运行：PYTHONUTF8=1 python -m unittest discover -s tests（与 test_api / test_p2 / test_p3 共用同一临时库环境变量；
单独运行本文件时自动设置独立临时目录）。
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

if "XIAOJU_DB" not in os.environ:
    _TMP = tempfile.mkdtemp(prefix="xiaoju_p3b_test_")
    os.environ["XIAOJU_DATA_DIR"] = _TMP
    os.environ["XIAOJU_DB"] = str(Path(_TMP) / "test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, config, core  # noqa: E402
from app.db import connect, init_db  # noqa: E402
from app.main import app  # noqa: E402

ADMIN_PW = "Admin12345"
WX1 = "wx_p3b_student_01"
WX2 = "wx_p3b_student_02"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + token}


class P3BTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.client = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def setUp(self):
        for suffix in ("", "-wal", "-shm"):
            p = Path(os.environ["XIAOJU_DB"] + suffix)
            if p.exists():
                p.unlink()
        init_db()
        conn = connect()
        try:
            conn.execute("DELETE FROM auth_rate_limits")
        finally:
            conn.close()
        r = self.client.post("/api/auth/admin/setup", json={"username": "admin04", "password": ADMIN_PW, "phone": "13900000004"})
        self.assertEqual(r.status_code, 200, r.text)
        self.admin = r.json()
        self.admin_headers = bearer(self.admin["token"])
        self.s1 = bearer(self.mock_login(WX1)["token"])
        self.s2 = bearer(self.mock_login(WX2)["token"])

    # ---------------------------------------------------------------- helpers
    def mock_login(self, wxid: str) -> dict:
        state = self.client.post("/api/auth/wechat/authorize").json()["state"]
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": wxid})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def consent_all(self, headers: dict[str, str]) -> dict:
        r = self.client.post("/api/legal/consent", json={"docTypes": ["terms", "privacy", "minor"]}, headers=headers)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    # ---------------------------------------------------------------- 合规文档
    def test_legal_docs_public_list_and_detail(self):
        r = self.client.get("/api/legal/docs")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(len(data["docs"]), 3)
        self.assertTrue(all(d["version"] == core.legal.LEGAL_VERSION for d in data["docs"]))
        self.assertIn("待运营方填写", data["contact"])
        for doc_type, title in (("terms", "用户协议"), ("privacy", "隐私政策"), ("minor", "未成年人保护与监护人须知")):
            detail = self.client.get(f"/api/legal/docs/{doc_type}").json()
            self.assertEqual(detail["title"], title)
            self.assertTrue(len(detail["sections"]) >= 5)
        self.assertEqual(self.client.get("/api/legal/docs/nope").status_code, 404)
        # 未登录也能访问（公开）
        for doc in data["docs"]:
            self.assertEqual(self.client.get(f"/api/legal/docs/{doc['type']}").status_code, 200)

    def test_legal_docs_contact_placeholder_replaced(self):
        r = self.client.put("/api/admin/system/settings", json={"contact_info": "邮箱 support@example.com"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        detail = self.client.get("/api/legal/docs/privacy").json()
        self.assertIn("support@example.com", detail["sections"][-1]["body"])
        self.client.put("/api/admin/system/settings", json={"contact_info": ""}, headers=self.admin_headers)
        detail = self.client.get("/api/legal/docs/privacy").json()
        self.assertIn("待运营方填写", detail["sections"][-1]["body"])

    def test_consent_idempotent_and_versioned(self):
        data = self.consent_all(self.s1)
        self.assertTrue(data["allAgreed"])
        self.assertEqual(len(data["docs"]), 3)
        first = data["consents"]
        self.consent_all(self.s1)
        again = self.client.get("/api/me/account", headers=self.s1).json()
        self.assertEqual(again["consents"], first)
        # 版本升级后需重新同意
        with mock.patch.object(core.legal, "LEGAL_VERSION", "2027-01-01"):
            state = self.client.get("/api/me/account", headers=self.s1).json()
            self.assertFalse(state["allAgreed"])
        # 未知类型 422 / 空列表 422
        self.assertEqual(self.client.post("/api/legal/consent", json={"docTypes": ["nope"]}, headers=self.s1).status_code, 422)
        self.assertEqual(self.client.post("/api/legal/consent", json={"docTypes": []}, headers=self.s1).status_code, 422)

    def test_consent_enforced_off_by_default_and_blocks_when_on(self):
        # 默认 0：未同意也能创建练习（这里只验证接口不返回 403 consent）
        r = self.client.post("/api/practice/sessions", json={"grade": 7, "subject": "数学", "count": 5}, headers=self.s1)
        self.assertNotEqual(r.status_code, 403)
        r = self.client.put("/api/admin/system/settings", json={"consent_enforced": True}, headers=self.admin_headers)
        self.assertEqual(r.json()["consent_enforced"], "1")
        r = self.client.post("/api/practice/sessions", json={"grade": 7, "subject": "数学", "count": 5}, headers=self.s2)
        self.assertEqual(r.status_code, 403)
        self.assertIn("请先阅读并同意", r.json()["detail"])
        self.consent_all(self.s2)
        r = self.client.post("/api/practice/sessions", json={"grade": 7, "subject": "数学", "count": 5}, headers=self.s2)
        self.assertNotEqual(r.status_code, 403)
        self.client.put("/api/admin/system/settings", json={"consent_enforced": False}, headers=self.admin_headers)

    # ---------------------------------------------------------------- 数据导出
    def test_me_export_payload_masked_and_attachment(self):
        self.consent_all(self.s1)
        r = self.client.get("/api/me/export", headers=self.s1)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.headers["content-disposition"].startswith("attachment; filename=\"xiaoju-export-"))
        payload = json.loads(r.content.decode("utf-8"))
        text = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn("mock:", text)
        self.assertNotIn("password", text.lower())
        self.assertNotIn("token", text.lower())
        self.assertEqual(payload["user"]["role"], "student")
        self.assertIn("attempts", payload)
        self.assertIn("consents", payload)
        self.assertIn("membership", payload)

    def test_me_export_rate_limited(self):
        with mock.patch.object(auth, "EXPORT_LIMIT", 2):
            for _ in range(2):
                self.assertEqual(self.client.get("/api/me/export", headers=self.s1).status_code, 200)
            r = self.client.get("/api/me/export", headers=self.s1)
            self.assertEqual(r.status_code, 429)

    # ---------------------------------------------------------------- 注销申请
    def test_deletion_request_validate_duplicate_cancel(self):
        r = self.client.post("/api/me/deletion-request", json={"confirm": "确定注销"}, headers=self.s1)
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/api/me/deletion-request", json={"confirm": "注销账号", "reason": "不再使用"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        request = r.json()["request"]
        self.assertEqual(request["status"], "pending")
        self.assertEqual(request["reason"], "不再使用")
        r = self.client.post("/api/me/deletion-request", json={"confirm": "注销账号"}, headers=self.s1)
        self.assertEqual(r.status_code, 409)
        r = self.client.post("/api/me/deletion-request/cancel", headers=self.s1)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["request"]["status"], "cancelled")
        r = self.client.post("/api/me/deletion-request/cancel", headers=self.s1)
        self.assertEqual(r.status_code, 409)
        # 管理员不能申请注销
        r = self.client.post("/api/me/deletion-request", json={"confirm": "注销账号"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 403)

    def test_deletion_finalize_on_login_after_cooldown(self):
        self.consent_all(self.s1)
        r = self.client.post("/api/me/deletion-request", json={"confirm": "注销账号"}, headers=self.s1)
        request_id = r.json()["request"]["id"]
        # 未到期：正常登录
        state = self.client.post("/api/auth/wechat/authorize").json()["state"]
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": WX1})
        self.assertEqual(r.status_code, 200)
        # 把 scheduled_at 改到过去（模拟 7 天冷静期结束）
        conn = connect()
        try:
            conn.execute("UPDATE account_deletion_requests SET scheduled_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (request_id,))
        finally:
            conn.close()
        state = self.client.post("/api/auth/wechat/authorize").json()["state"]
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": WX1})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["detail"], "账号已注销")
        # 数据被删除、账号匿名化、订单保留
        conn = connect()
        try:
            user = conn.execute("SELECT * FROM users WHERE wechat_openid = 'mock:" + WX1 + "'").fetchone()
            self.assertIsNone(user)
            anon = conn.execute("SELECT * FROM users WHERE username_key = ?", ("deleted:2",)).fetchone()
            self.assertIsNotNone(anon)
            self.assertTrue(anon["username"].startswith("已注销用户_"))
            self.assertIsNotNone(anon["deleted_at"])
            self.assertIsNone(anon["wechat_openid"])
            self.assertIsNone(anon["mini_openid"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM user_consents").fetchone()[0], 0)
        finally:
            conn.close()

    def test_admin_deletion_execute_and_cancel(self):
        r = self.client.post("/api/me/deletion-request", json={"confirm": "注销账号", "reason": "测试"}, headers=self.s1)
        request_id = r.json()["request"]["id"]
        rows = self.client.get("/api/admin/deletion-requests", headers=self.admin_headers).json()
        self.assertEqual(rows["counts"]["pending"], 1)
        self.assertEqual(rows["items"][0]["status"], "pending")
        r = self.client.post(f"/api/admin/deletion-requests/{request_id}/cancel", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["request"]["status"], "cancelled")
        self.assertEqual(r.json()["request"]["handledBy"], "admin04")
        # 再次申请后由管理员立即执行
        r = self.client.post("/api/me/deletion-request", json={"confirm": "注销账号"}, headers=self.s1)
        request_id = r.json()["request"]["id"]
        r = self.client.post(f"/api/admin/deletion-requests/{request_id}/execute", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["request"]["status"], "completed")
        # 已处理的不能再执行/撤销
        self.assertEqual(self.client.post(f"/api/admin/deletion-requests/{request_id}/execute", headers=self.admin_headers).status_code, 409)
        self.assertEqual(self.client.post(f"/api/admin/deletion-requests/{request_id}/cancel", headers=self.admin_headers).status_code, 409)

    # ---------------------------------------------------------------- 登录限流
    def test_admin_login_lock_and_unlock(self):
        # 用独立测试账号，避免锁住主管理员
        r = self.client.post("/api/admin/admins", json={"username": "锁测试", "password": "LockTest123", "phone": "13900000099"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        with mock.patch.object(auth, "LOGIN_FAIL_LIMIT", 3), mock.patch.object(auth, "LOGIN_IP_FAIL_LIMIT", 99):
            for i in range(3):
                r = self.client.post("/api/auth/admin/login", json={"identifier": "锁测试", "password": "WrongPass1"})
                self.assertEqual(r.status_code, 429 if i == 2 else 401, r.text)
            # 锁定期内正确密码也 429
            r = self.client.post("/api/auth/admin/login", json={"identifier": "锁测试", "password": "LockTest123"})
            self.assertEqual(r.status_code, 429)
            self.assertIn("登录失败次数过多", r.json()["detail"])
        # 其他账号不受影响
        r = self.client.post("/api/auth/admin/login", json={"identifier": "admin04", "password": ADMIN_PW})
        self.assertEqual(r.status_code, 200)
        # 合规页可见锁定，解锁后恢复
        comp = self.client.get("/api/admin/compliance", headers=self.admin_headers).json()
        locks = [item for item in comp["locks"] if item["key"].startswith("admin:")]
        self.assertTrue(locks)
        key = locks[0]["key"]
        r = self.client.post("/api/admin/compliance/unlock", json={"key": key}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200)
        r = self.client.post("/api/auth/admin/login", json={"identifier": "锁测试", "password": "LockTest123"})
        self.assertEqual(r.status_code, 200)
        # 成功登录清零：再次连续失败仍从 0 计数（这里只验证能正常失败 401 而非 429）
        r = self.client.post("/api/auth/admin/login", json={"identifier": "锁测试", "password": "WrongPass1"})
        self.assertEqual(r.status_code, 401)
        self.client.post("/api/admin/compliance/unlock", json={"key": auth.admin_fail_key("锁测试")}, headers=self.admin_headers)

    def test_admin_login_lock_message_does_not_leak_account(self):
        with mock.patch.object(auth, "LOGIN_FAIL_LIMIT", 2), mock.patch.object(auth, "LOGIN_IP_FAIL_LIMIT", 99):
            # 不存在的账号：第 2 次失败触发锁定
            r1 = None
            for _ in range(2):
                r1 = self.client.post("/api/auth/admin/login", json={"identifier": "不存在账号xx", "password": "WrongPass1"})
            self.assertEqual(r1.status_code, 429)
            self.client.post("/api/admin/compliance/unlock", json={"key": auth.admin_fail_key("不存在账号xx")}, headers=self.admin_headers)
            # 真实存在但密码错误的账号：同样第 2 次失败触发锁定，文案一致
            r2 = None
            for _ in range(2):
                r2 = self.client.post("/api/auth/admin/login", json={"identifier": "admin04", "password": "WrongPass1"})
            self.assertEqual(r2.status_code, 429)
            self.assertEqual(r1.json()["detail"], r2.json()["detail"])
            self.assertNotIn("不存在账号xx", r1.json()["detail"])
            self.client.post("/api/admin/compliance/unlock", json={"key": auth.admin_fail_key("admin04")}, headers=self.admin_headers)
        # 解锁后可正常登录
        r = self.client.post("/api/auth/admin/login", json={"identifier": "admin04", "password": ADMIN_PW})
        self.assertEqual(r.status_code, 200)

    def test_student_login_ip_rate_limit(self):
        with mock.patch.object(auth, "STUDENT_LOGIN_IP_LIMIT", 2):
            conn = connect()
            try:
                conn.execute("DELETE FROM auth_rate_limits")
            finally:
                conn.close()
            for _ in range(2):
                state = self.client.post("/api/auth/wechat/authorize").json()["state"]
                r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": WX2})
                self.assertEqual(r.status_code, 200)
            state = self.client.post("/api/auth/wechat/authorize").json()["state"]
            r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": WX2})
            self.assertEqual(r.status_code, 429)
            self.assertEqual(r.json()["detail"], "操作过于频繁，请稍后再试")

    # ---------------------------------------------------------------- 小程序登录
    def test_mini_login_mock_mode_and_reuse(self):
        self.assertEqual(self.client.get("/api/auth/wechat/mini/config").json(), {"enabled": False, "mock": True})
        r = self.client.post("/api/auth/wechat/mini-login", json={"mockWxid": "mini_user_01"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["mode"], "mock")
        self.assertTrue(r.json()["mini"])
        token = r.json()["token"]
        me = self.client.get("/api/auth/me", headers=bearer(token)).json()["user"]
        self.assertTrue(me["username"].startswith("小橘"))
        # 同一模拟身份复用同一账号
        r2 = self.client.post("/api/auth/wechat/mini-login", json={"mockWxid": "mini_user_01"})
        self.assertEqual(r2.json()["user"]["id"], me["id"])
        self.assertFalse(r2.json()["isNew"])
        # 无效身份 422
        self.assertEqual(self.client.post("/api/auth/wechat/mini-login", json={"mockWxid": "x"}).status_code, 422)
        self.assertEqual(self.client.post("/api/auth/wechat/mini-login", json={}).status_code, 422)

    def test_mini_login_real_mode_via_patch(self):
        fake = {"openid": "o6_bmAJxxx-real", "unionid": "union_xxx"}
        cfg = {"appId": "wx123", "appSecret": "sec", "enabled": True}
        with mock.patch.object(config, "wechat_mini_config", return_value=cfg), \
                mock.patch.object(auth, "_mini_code2session", return_value=fake):
            r = self.client.post("/api/auth/wechat/mini-login", json={"code": "real-code"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["mode"], "wechat")
            self.assertTrue(r.json()["mini"])
            mini_user_id = r.json()["user"]["id"]
        conn = connect()
        try:
            row = conn.execute("SELECT mini_openid FROM users WHERE id = ?", (mini_user_id,)).fetchone()
            self.assertEqual(row["mini_openid"], "o6_bmAJxxx-real")
        finally:
            conn.close()

    def test_upsert_unionid_links_web_and_mini(self):
        from app.db import transaction

        with transaction() as tx:
            row1, new1 = auth._upsert_wechat_student(tx, "mini:oA_union", unionid="union_x", source="mini")
            row2, new2 = auth._upsert_wechat_student(tx, "web:oB_union", unionid="union_x", source="web")
        self.assertTrue(new1)
        self.assertFalse(new2)
        self.assertEqual(row2["id"], row1["id"])
        conn = connect()
        try:
            row = conn.execute("SELECT mini_openid, wechat_openid, wechat_unionid FROM users WHERE id = ?", (row1["id"],)).fetchone()
            self.assertEqual(row["mini_openid"], "mini:oA_union")
            self.assertEqual(row["wechat_openid"], "web:oB_union")
            self.assertEqual(row["wechat_unionid"], "union_x")
        finally:
            conn.close()

    def test_mini_login_error_codes(self):
        from app.core import ApiError

        cfg = {"appId": "wx123", "appSecret": "sec", "enabled": True}
        cases = [
            (ApiError(401, "微信登录凭证无效或已过期，请重试"), 401),
        ]
        for exc, expected in cases:
            with mock.patch.object(config, "wechat_mini_config", return_value=cfg), \
                    mock.patch.object(auth, "_mini_code2session", side_effect=exc):
                r = self.client.post("/api/auth/wechat/mini-login", json={"code": "bad"})
                self.assertEqual(r.status_code, expected)
        with mock.patch.object(config, "wechat_mini_config", return_value=cfg), \
                mock.patch.object(auth, "_mini_code2session", side_effect=ApiError(502, "微信登录服务暂不可用，请稍后重试")):
            self.assertEqual(self.client.post("/api/auth/wechat/mini-login", json={"code": "x"}).status_code, 502)

    # ---------------------------------------------------------------- 生产守卫
    def test_production_guards(self):
        with mock.patch.object(config, "is_production", return_value=True):
            state = self.client.post("/api/auth/wechat/authorize").json()["state"]
            r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": WX1})
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.json()["detail"], "生产环境已禁用模拟登录")
            # 小程序 mock 模式：未配置 + 生产 → 503
            r = self.client.post("/api/auth/wechat/mini-login", json={"mockWxid": WX1})
            self.assertEqual(r.status_code, 503)

    def test_production_mock_pay_guard(self):
        # 建一单（测试模式下 mock-pay 正常可用），再切生产验证 403
        plans = self.client.get("/api/membership/plans", headers=self.s1).json()
        self.assertTrue(plans["enabled"])
        plan_id = plans["plans"][0]["id"]
        r = self.client.post("/api/membership/orders", json={"planId": plan_id}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        order_id = r.json()["order"]["id"]
        with mock.patch.object(config, "is_production", return_value=True):
            r = self.client.post(f"/api/membership/orders/{order_id}/mock-pay", headers=self.s1)
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.json()["detail"], "生产环境已禁用测试支付")

    # ---------------------------------------------------------------- 安全响应头 / 系统设置扩展
    def test_security_headers(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r.headers["X-Frame-Options"], "SAMEORIGIN")
        self.assertEqual(r.headers["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertIn("geolocation=()", r.headers["Permissions-Policy"])

    def test_admin_compliance_payload_and_system_settings(self):
        self.consent_all(self.s1)
        comp = self.client.get("/api/admin/compliance", headers=self.admin_headers).json()
        self.assertEqual(comp["environment"]["version"], config.APP_VERSION)
        self.assertFalse(comp["environment"]["production"])
        keys = {c["key"] for c in comp["environment"]["checks"]}
        self.assertTrue({"env", "wechatWeb", "wechatMini", "payment", "contact", "consent", "https", "dataDir", "backupDir"} <= keys)
        self.assertEqual(len(comp["docs"]), 3)
        self.assertEqual(comp["docs"][0]["agreedUsers"], 1)
        self.assertEqual(comp["consent"]["allAgreed"], 1)
        self.assertEqual(comp["deletion"]["pending"], 0)
        # 系统设置扩展字段
        r = self.client.put("/api/admin/system/settings", json={"consent_enforced": True, "contact_info": "support@example.com"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200)
        system = self.client.get("/api/admin/system", headers=self.admin_headers).json()
        self.assertEqual(system["settings"]["consent_enforced"], "1")
        self.assertEqual(system["settings"]["contact_info"], "support@example.com")
        self.assertIn("checks", system["environment"])
        self.client.put("/api/admin/system/settings", json={"consent_enforced": False, "contact_info": ""}, headers=self.admin_headers)
        # 学生 token 访问管理端 403
        self.assertEqual(self.client.get("/api/admin/compliance", headers=self.s1).status_code, 403)

    # ---------------------------------------------------------------- 迁移幂等
    def test_p3b_migration_idempotent(self):
        init_db()
        init_db()
        conn = connect()
        try:
            tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            self.assertTrue({"user_consents", "account_deletion_requests", "auth_rate_limits"} <= tables)
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
            self.assertTrue({"mini_openid", "deleted_at"} <= cols)
            settings = dict(conn.execute("SELECT key, value FROM app_settings").fetchall())
            self.assertEqual(settings["consent_enforced"], "0")
            self.assertEqual(settings["contact_info"], "")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()

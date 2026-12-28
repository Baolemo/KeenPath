"""P3-A 后端接口测试：会员套餐 / 订单与测试支付 / 会员管理 / 用户与反馈 / 管理员 / 系统设置备份 / 迁移幂等。

运行：PYTHONUTF8=1 python -m unittest discover -s tests（与 test_api / test_p2 共用同一临时库环境变量；
单独运行本文件时自动设置独立临时目录）。
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

if "XIAOJU_DB" not in os.environ:
    _TMP = tempfile.mkdtemp(prefix="xiaoju_p3_test_")
    os.environ["XIAOJU_DATA_DIR"] = _TMP
    os.environ["XIAOJU_DB"] = str(Path(_TMP) / "test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app import core  # noqa: E402
from app.db import connect, init_db  # noqa: E402
from app.main import app  # noqa: E402

SEED = Path(__file__).resolve().parent.parent / "seed"
BANK = json.loads((SEED / "bank.json").read_text(encoding="utf-8-sig"))

ADMIN_PW = "Admin12345"
WX1 = "wx_p3_student_01"
WX2 = "wx_p3_student_02"
PUB_ID = next(q["id"] for q in BANK if not q.get("template"))


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + token}


def iso_dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


class P3Tests(unittest.TestCase):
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
        self.admin = self.setup_admin()
        self.admin_headers = bearer(self.admin["token"])
        self.s1 = bearer(self.mock_login(WX1)["token"])
        self.s2 = bearer(self.mock_login(WX2)["token"])
        self.me1 = self.client.get("/api/auth/me", headers=self.s1).json()
        pub_item = copy.deepcopy(next(q for q in BANK if q["id"] == PUB_ID))
        core.import_bank([pub_item], [])

    # ---------------------------------------------------------------- helpers
    def setup_admin(self, username: str = "admin03", password: str = ADMIN_PW, phone: str | None = "13900000003") -> dict:
        r = self.client.post("/api/auth/admin/setup", json={"username": username, "password": password, "phone": phone})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def mock_login(self, wxid: str) -> dict:
        state = self.client.post("/api/auth/wechat/authorize").json()["state"]
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": wxid})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def db_rows(self, sql: str, args: tuple = ()) -> list[dict]:
        conn = connect()
        try:
            return [dict(r) for r in conn.execute(sql, args).fetchall()]
        finally:
            conn.close()

    def db_exec(self, sql: str, args: tuple = ()) -> None:
        conn = connect()
        try:
            conn.execute(sql, args)
            conn.commit()
        finally:
            conn.close()

    def set_setting(self, key: str, value: str) -> None:
        self.db_exec(
            "INSERT INTO app_settings (key, value, updated_at) VALUES (?,?,datetime('now')) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def approve_publish(self, qid: str) -> None:
        r = self.client.post(f"/api/admin/questions/{qid}/review", json={"action": "approve", "note": "ok"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.post(f"/api/admin/questions/{qid}/publish", json={"published": True}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)

    def submit_attempt(self, token: dict, qid: str) -> None:
        answer = next(q["answer"] for q in BANK if q["id"] == qid)
        r = self.client.post(
            "/api/attempts",
            json={"questionId": qid, "optionId": answer, "clientAttemptId": f"p3-{qid}-{id(token)}"},
            headers=token,
        )
        self.assertEqual(r.status_code, 200, r.text)

    def plans_public(self) -> list[dict]:
        r = self.client.get("/api/membership/plans", headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["plans"]

    def plan_by_code(self, code: str) -> dict:
        return next(p for p in self.plans_public() if p["code"] == code)

    def create_order(self, token: dict, plan_id: int) -> dict:
        r = self.client.post("/api/membership/orders", json={"planId": plan_id}, headers=token)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["order"]

    def pay_order(self, token: dict, order_id: int) -> dict:
        r = self.client.post(f"/api/membership/orders/{order_id}/mock-pay", headers=token)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    # ---------------------------------------------------------------- 套餐：学生端展示 / 校验 / CRUD / 停用
    def test_01_plans_seed_and_public_shape(self):
        r = self.client.get("/api/membership/plans", headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertTrue(data["enabled"])
        self.assertEqual(data["paymentMode"], "mock")
        codes = [p["code"] for p in data["plans"]]
        self.assertEqual(codes, ["month", "quarter", "year"])
        month = data["plans"][0]
        self.assertEqual(month["durationDays"], 30)
        self.assertEqual(month["priceCents"], 1990)
        self.assertEqual(month["originalPriceCents"], 2990)
        self.assertTrue(month["features"])
        # 匿名访问 401
        self.assertEqual(self.client.get("/api/membership/plans").status_code, 401)

    def test_02_membership_me_initially_none(self):
        r = self.client.get("/api/membership/me", headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertFalse(data["active"])
        self.assertIsNone(data["planName"])
        self.assertEqual(data["history"], [])

    def test_03_plan_admin_list_and_crud(self):
        r = self.client.get("/api/admin/plans", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(len(data["items"]), 3)
        self.assertEqual(data["summary"]["enabledPlans"], 3)
        month = next(p for p in data["items"] if p["code"] == "month")
        self.assertIn("ordersCount", month)
        self.assertIn("paidCount", month)
        # 新增
        payload = {
            "code": "week", "name": "周卡", "description": "7 天体验", "durationDays": 7,
            "priceCents": 690, "originalPriceCents": 990, "features": ["全部学科题库"], "enabled": True, "sortOrder": 0,
        }
        r = self.client.post("/api/admin/plans", json=payload, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        created = r.json()
        self.assertEqual(created["code"], "week")
        # 重复 code 409
        r = self.client.post("/api/admin/plans", json=payload, headers=self.admin_headers)
        self.assertEqual(r.status_code, 409, r.text)
        # 校验失败
        bad = dict(payload, code="WEEK")
        self.assertEqual(self.client.post("/api/admin/plans", json=bad, headers=self.admin_headers).status_code, 422)
        bad = dict(payload, code="x")
        self.assertEqual(self.client.post("/api/admin/plans", json=bad, headers=self.admin_headers).status_code, 422)
        bad = dict(payload, code="ok_code", name="")
        self.assertEqual(self.client.post("/api/admin/plans", json=bad, headers=self.admin_headers).status_code, 422)
        bad = dict(payload, code="ok_code", durationDays=0)
        self.assertEqual(self.client.post("/api/admin/plans", json=bad, headers=self.admin_headers).status_code, 422)
        bad = dict(payload, code="ok_code", priceCents=-1)
        self.assertEqual(self.client.post("/api/admin/plans", json=bad, headers=self.admin_headers).status_code, 422)
        bad = dict(payload, code="ok_code", features=[f"权益{i}" for i in range(11)])
        self.assertEqual(self.client.post("/api/admin/plans", json=bad, headers=self.admin_headers).status_code, 422)
        # 编辑
        r = self.client.put(f"/api/admin/plans/{created['id']}", json=dict(payload, name="体验周卡", priceCents=890), headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["name"], "体验周卡")
        self.assertEqual(r.json()["priceCents"], 890)
        # 停用后学生端不可见
        r = self.client.post(f"/api/admin/plans/{created['id']}/toggle", json={"enabled": False}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["enabled"])
        self.assertNotIn("week", [p["code"] for p in self.plans_public()])
        # 再启用
        r = self.client.post(f"/api/admin/plans/{created['id']}/toggle", json={"enabled": True}, headers=self.admin_headers)
        self.assertTrue(r.json()["enabled"])
        # 日志
        actions = [row["action"] for row in self.db_rows("SELECT action FROM review_log ORDER BY id DESC LIMIT 6")]
        for expected in ("plan_create", "plan_update", "plan_toggle"):
            self.assertIn(expected, actions)

    def test_04_plan_admin_requires_admin(self):
        self.assertEqual(self.client.get("/api/admin/plans", headers=self.s1).status_code, 403)
        self.assertEqual(self.client.get("/api/admin/plans").status_code, 401)

    # ---------------------------------------------------------------- 下单与测试支付
    def test_05_order_server_side_pricing(self):
        plan = self.plan_by_code("quarter")
        order = self.create_order(self.s1, plan["id"])
        self.assertEqual(order["amountCents"], plan["priceCents"])
        self.assertEqual(order["status"], "pending")
        self.assertEqual(order["paymentMethod"], "mock")
        self.assertTrue(order["orderNo"].startswith("XJ"))
        row = self.db_rows("SELECT amount_cents, plan_name, duration_days FROM orders WHERE id = ?", (order["id"],))[0]
        self.assertEqual(row["amount_cents"], 4990)
        self.assertEqual(row["plan_name"], "季卡")
        self.assertEqual(row["duration_days"], 90)
        # 不存在的套餐
        self.assertEqual(self.client.post("/api/membership/orders", json={"planId": 99999}, headers=self.s1).status_code, 404)

    def test_06_mock_pay_grants_entitlement_and_idempotent(self):
        plan = self.plan_by_code("month")
        order = self.create_order(self.s1, plan["id"])
        first = self.pay_order(self.s1, order["id"])
        self.assertEqual(first["order"]["status"], "paid")
        self.assertEqual(first["entitlement"]["status"], "active")
        self.assertGreaterEqual(first["entitlement"]["daysLeft"], 29)
        paid_at = first["order"]["paidAt"]
        # 重复支付幂等：不重复发放、不重复写事件
        second = self.pay_order(self.s1, order["id"])
        self.assertEqual(second["entitlement"]["id"], first["entitlement"]["id"])
        self.assertEqual(second["order"]["paidAt"], paid_at)
        events = self.db_rows("SELECT event_type FROM payment_events WHERE order_id = ? ORDER BY id", (order["id"],))
        self.assertEqual([e["event_type"] for e in events], ["created", "paid"])
        ents = self.db_rows("SELECT id FROM user_entitlements WHERE order_id = ?", (order["id"],))
        self.assertEqual(len(ents), 1)
        # me 变为生效
        me = self.client.get("/api/membership/me", headers=self.s1).json()
        self.assertTrue(me["active"])
        self.assertEqual(me["planName"], "月卡")
        self.assertGreaterEqual(me["daysLeft"], 29)
        self.assertEqual(len(me["history"]), 1)
        # transaction_id 为 mock 前缀（不伪造微信流水）
        self.assertTrue(self.db_rows("SELECT transaction_id FROM orders WHERE id = ?", (order["id"],))[0]["transaction_id"].startswith("mock-"))

    def test_07_entitlement_extension_stacks(self):
        month = self.plan_by_code("month")
        quarter = self.plan_by_code("quarter")
        o1 = self.create_order(self.s1, month["id"])
        e1 = self.pay_order(self.s1, o1["id"])["entitlement"]
        o2 = self.create_order(self.s1, quarter["id"])
        e2 = self.pay_order(self.s1, o2["id"])["entitlement"]
        # 第二笔从第一笔到期时间顺延 90 天，不覆盖未到期时间
        delta = iso_dt(e2["expiresAt"]) - iso_dt(e1["expiresAt"])
        self.assertAlmostEqual(delta.total_seconds() / 86400, 90, places=5)
        self.assertGreater(iso_dt(e2["startsAt"]), iso_dt(e1["expiresAt"]) - __import__("datetime").timedelta(seconds=5))
        me = self.client.get("/api/membership/me", headers=self.s1).json()
        self.assertTrue(me["active"])
        self.assertEqual(me["planName"], "季卡")
        self.assertEqual(len(me["history"]), 2)

    def test_08_cancel_order(self):
        plan = self.plan_by_code("month")
        order = self.create_order(self.s1, plan["id"])
        # 他人的订单不能取消/支付
        self.assertEqual(self.client.post(f"/api/membership/orders/{order['id']}/cancel", headers=self.s2).status_code, 404)
        self.assertEqual(self.client.post(f"/api/membership/orders/{order['id']}/mock-pay", headers=self.s2).status_code, 404)
        r = self.client.post(f"/api/membership/orders/{order['id']}/cancel", headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["order"]["status"], "cancelled")
        # 已取消不能支付/再取消
        self.assertEqual(self.client.post(f"/api/membership/orders/{order['id']}/mock-pay", headers=self.s1).status_code, 409)
        self.assertEqual(self.client.post(f"/api/membership/orders/{order['id']}/cancel", headers=self.s1).status_code, 409)
        # 已支付不能取消
        o2 = self.create_order(self.s1, plan["id"])
        self.pay_order(self.s1, o2["id"])
        self.assertEqual(self.client.post(f"/api/membership/orders/{o2['id']}/cancel", headers=self.s1).status_code, 409)

    def test_09_prepay_mock_409_wechat_501(self):
        plan = self.plan_by_code("month")
        order = self.create_order(self.s1, plan["id"])
        # mock 模式：409 引导测试支付
        r = self.client.post(f"/api/membership/orders/{order['id']}/prepay", headers=self.s1)
        self.assertEqual(r.status_code, 409, r.text)
        # wechat 模式：501 诚实说明未接入
        env = {
            "WECHAT_PAY_MCH_ID": "mch", "WECHAT_PAY_APP_ID": "app", "WECHAT_PAY_API_V3_KEY": "k",
            "WECHAT_PAY_CERT_SERIAL": "s", "WECHAT_PAY_PRIVATE_KEY_PATH": "p", "WECHAT_PAY_NOTIFY_URL": "u",
        }
        with mock.patch.dict(os.environ, env):
            self.assertEqual(core.payment_mode(), "wechat")
            r = self.client.post(f"/api/membership/orders/{order['id']}/prepay", headers=self.s1)
            self.assertEqual(r.status_code, 501, r.text)
            # wechat 模式下 mock 支付也被拒绝
            r = self.client.post(f"/api/membership/orders/{order['id']}/mock-pay", headers=self.s1)
            self.assertEqual(r.status_code, 409, r.text)

    def test_10_membership_disabled_blocks_orders(self):
        plan = self.plan_by_code("month")
        self.set_setting("membership_enabled", "0")
        r = self.client.get("/api/membership/plans", headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertFalse(data["enabled"])
        self.assertEqual(data["plans"], [])
        r = self.client.post("/api/membership/orders", json={"planId": plan["id"]}, headers=self.s1)
        self.assertEqual(r.status_code, 409, r.text)

    def test_11_student_orders_list(self):
        plan = self.plan_by_code("month")
        o1 = self.create_order(self.s1, plan["id"])
        o2 = self.create_order(self.s1, plan["id"])
        rows = self.client.get("/api/membership/orders", headers=self.s1).json()
        self.assertEqual([o["id"] for o in rows], [o2["id"], o1["id"]])
        self.assertEqual(rows[0]["status"], "pending")
        # s2 看不到 s1 的订单
        self.assertEqual(self.client.get("/api/membership/orders", headers=self.s2).json(), [])

    # ---------------------------------------------------------------- 管理端：订单 / 退款 / 会员
    def test_12_admin_orders_list_filters_and_summary(self):
        plan = self.plan_by_code("month")
        o1 = self.create_order(self.s1, plan["id"])
        o2 = self.create_order(self.s2, plan["id"])
        self.pay_order(self.s1, o1["id"])
        me1_username = self.me1["user"]["username"]
        r = self.client.get("/api/admin/orders", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertGreaterEqual(data["total"], 2)
        self.assertEqual(data["summary"]["paidCount"], 1)
        self.assertEqual(data["summary"]["pendingCount"], 1)
        self.assertEqual(data["summary"]["todayOrders"], 2)
        self.assertGreaterEqual(data["summary"]["totalPaidCents"], 1990)
        item = next(o for o in data["items"] if o["id"] == o1["id"])
        self.assertEqual(item["username"], me1_username)
        self.assertIn("paidAt", item)
        self.assertNotIn("transactionId", item)
        # 状态筛选
        r = self.client.get("/api/admin/orders?status=paid", headers=self.admin_headers)
        self.assertEqual([o["id"] for o in r.json()["items"]], [o1["id"]])
        # 用户名搜索
        r = self.client.get(f"/api/admin/orders?q={me1_username}", headers=self.admin_headers)
        self.assertEqual([o["id"] for o in r.json()["items"]], [o1["id"]])
        # 订单号搜索
        r = self.client.get(f"/api/admin/orders?q={o2['orderNo']}", headers=self.admin_headers)
        self.assertEqual([o["id"] for o in r.json()["items"]], [o2["id"]])
        # 无效状态
        self.assertEqual(self.client.get("/api/admin/orders?status=bogus", headers=self.admin_headers).status_code, 422)

    def test_13_refund_revokes_entitlement_idempotent(self):
        plan = self.plan_by_code("month")
        order = self.create_order(self.s1, plan["id"])
        self.pay_order(self.s1, order["id"])
        self.assertTrue(self.client.get("/api/membership/me", headers=self.s1).json()["active"])
        # 待支付订单不能退款
        o2 = self.create_order(self.s2, plan["id"])
        self.assertEqual(self.client.post(f"/api/admin/orders/{o2['id']}/refund", json={"note": ""}, headers=self.admin_headers).status_code, 409)
        r = self.client.post(f"/api/admin/orders/{order['id']}/refund", json={"note": "测试退款"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["order"]["status"], "refunded")
        self.assertEqual(r.json()["entitlementsRevoked"], 1)
        self.assertFalse(r.json()["alreadyRefunded"])
        # 权益被撤销，会员失效
        self.assertFalse(self.client.get("/api/membership/me", headers=self.s1).json()["active"])
        row = self.db_rows("SELECT status, revoked_at FROM user_entitlements WHERE order_id = ?", (order["id"],))[0]
        self.assertEqual(row["status"], "revoked")
        self.assertIsNotNone(row["revoked_at"])
        # 重复退款幂等
        r2 = self.client.post(f"/api/admin/orders/{order['id']}/refund", json={"note": "重复"}, headers=self.admin_headers)
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertTrue(r2.json()["alreadyRefunded"])
        events = self.db_rows("SELECT event_type FROM payment_events WHERE order_id = ? ORDER BY id", (order["id"],))
        self.assertEqual(events[-1]["event_type"], "refunded")
        self.assertEqual(len([e for e in events if e["event_type"] == "refunded"]), 1)
        # 日志
        actions = [row2["action"] for row2 in self.db_rows("SELECT action FROM review_log ORDER BY id DESC LIMIT 3")]
        self.assertIn("order_refund", actions)

    def test_14_admin_members_list(self):
        plan = self.plan_by_code("month")
        o1 = self.create_order(self.s1, plan["id"])
        self.pay_order(self.s1, o1["id"])
        me1_username = self.me1["user"]["username"]
        r = self.client.get("/api/admin/members?status=active", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["total"], 1)
        item = data["items"][0]
        self.assertEqual(item["username"], me1_username)
        self.assertEqual(item["planName"], "月卡")
        self.assertEqual(item["orderNo"], o1["orderNo"])
        self.assertGreaterEqual(item["daysLeft"], 29)
        self.assertEqual(item["status"], "active")
        self.assertEqual(data["summary"]["activeMembers"], 1)
        # 退款后进入 revoked 筛选
        self.client.post(f"/api/admin/orders/{o1['id']}/refund", json={"note": ""}, headers=self.admin_headers)
        r = self.client.get("/api/admin/members?status=revoked", headers=self.admin_headers)
        self.assertEqual(r.json()["total"], 1)
        self.assertEqual(r.json()["items"][0]["status"], "revoked")
        self.assertEqual(self.client.get("/api/admin/members?status=active", headers=self.admin_headers).json()["total"], 0)
        # 全部
        self.assertEqual(self.client.get("/api/admin/members?status=all", headers=self.admin_headers).json()["total"], 1)
        # 无效状态
        self.assertEqual(self.client.get("/api/admin/members?status=bogus", headers=self.admin_headers).status_code, 422)

    # ---------------------------------------------------------------- 用户列表 / 学习档案
    def test_15_admin_users_list_membership_field(self):
        self.approve_publish(PUB_ID)
        self.submit_attempt(self.s1, PUB_ID)
        plan = self.plan_by_code("month")
        o1 = self.create_order(self.s1, plan["id"])
        self.pay_order(self.s1, o1["id"])
        me1_username = self.me1["user"]["username"]
        r = self.client.get("/api/admin/users", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertGreaterEqual(data["total"], 2)
        row = next(u for u in data["items"] if u["username"] == me1_username)
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(row["accuracy"], 100.0)
        self.assertEqual(row["membership"], "active")
        self.assertIsNotNone(row["lastActiveAt"])
        # 不返回敏感字段
        self.assertNotIn("phone", row)
        self.assertNotIn("openid", row)
        self.assertNotIn("passwordHash", row)
        # 未购买会员的学生
        me2 = self.client.get("/api/auth/me", headers=self.s2).json()
        row2 = next(u for u in data["items"] if u["username"] == me2["user"]["username"])
        self.assertEqual(row2["membership"], "none")
        # 搜索
        r = self.client.get(f"/api/admin/users?q={me1_username}", headers=self.admin_headers)
        self.assertEqual([u["id"] for u in r.json()["items"]], [self.me1["user"]["id"]])

    def test_16_admin_user_detail_profile(self):
        self.approve_publish(PUB_ID)
        self.submit_attempt(self.s1, PUB_ID)
        plan = self.plan_by_code("quarter")
        o1 = self.create_order(self.s1, plan["id"])
        self.pay_order(self.s1, o1["id"])
        uid = self.me1["user"]["id"]
        r = self.client.get(f"/api/admin/users/{uid}", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["user"]["id"], uid)
        self.assertEqual(data["stats"]["attempts"], 1)
        self.assertGreaterEqual(data["stats"]["streakDays"], 1)
        self.assertEqual(data["membership"]["active"], True)
        self.assertEqual(data["membership"]["planName"], "季卡")
        self.assertEqual([o["id"] for o in data["membership"]["orders"]], [o1["id"]])
        self.assertEqual(data["recentAttempts"][0]["questionId"], PUB_ID)
        self.assertEqual(data["feedbackCount"], 0)
        # 管理员 id 不是学生 → 404
        self.assertEqual(self.client.get(f"/api/admin/users/{self.admin['user']['id']}", headers=self.admin_headers).status_code, 404)
        self.assertEqual(self.client.get("/api/admin/users/999999", headers=self.admin_headers).status_code, 404)

    # ---------------------------------------------------------------- 反馈
    def test_17_feedback_submit_validate_and_process(self):
        self.approve_publish(PUB_ID)
        body = {"type": "question_error", "questionId": PUB_ID, "content": "这道题的选项 B 似乎也有问题。"}
        r = self.client.post("/api/feedback", json=body, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        fb = r.json()
        self.assertEqual(fb["status"], "open")
        self.assertEqual(fb["type"], "question_error")
        # 校验：内容长度 / 类型 / 题目不存在
        self.assertEqual(self.client.post("/api/feedback", json=dict(body, content="短"), headers=self.s1).status_code, 422)
        self.assertEqual(self.client.post("/api/feedback", json=dict(body, content="x" * 501), headers=self.s1).status_code, 422)
        self.assertEqual(self.client.post("/api/feedback", json=dict(body, type="bogus"), headers=self.s1).status_code, 422)
        self.assertEqual(self.client.post("/api/feedback", json=dict(body, questionId="NOPE"), headers=self.s1).status_code, 422)
        # 我的反馈
        mine = self.client.get("/api/feedback/mine", headers=self.s1).json()
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["id"], fb["id"])
        # 管理端列表
        r = self.client.get("/api/admin/feedback", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["summary"]["open"], 1)
        item = data["items"][0]
        self.assertEqual(item["id"], fb["id"])
        self.assertIn("username", item)
        # 处理
        r = self.client.post(f"/api/admin/feedback/{fb['id']}/resolve", json={"action": "resolve", "note": "已核实并修正"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "resolved")
        self.assertEqual(r.json()["resolutionNote"], "已核实并修正")
        # 重复处理 409
        self.assertEqual(self.client.post(f"/api/admin/feedback/{fb['id']}/resolve", json={"action": "reject", "note": ""}, headers=self.admin_headers).status_code, 409)
        # 驳回另一条
        r = self.client.post("/api/feedback", json={"type": "suggestion", "content": "希望增加错题导出功能。"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        fb2 = r.json()
        r = self.client.post(f"/api/admin/feedback/{fb2['id']}/resolve", json={"action": "reject", "note": "暂不排期"}, headers=self.admin_headers)
        self.assertEqual(r.json()["status"], "rejected")
        # 状态筛选 + 日志
        r = self.client.get("/api/admin/feedback?status=resolved", headers=self.admin_headers)
        self.assertEqual([i["id"] for i in r.json()["items"]], [fb["id"]])
        actions = [row["action"] for row in self.db_rows("SELECT action FROM review_log ORDER BY id DESC LIMIT 4")]
        self.assertIn("feedback_resolve", actions)
        # 反馈开关关闭
        self.set_setting("feedback_enabled", "0")
        self.assertEqual(self.client.post("/api/feedback", json={"type": "other", "content": "反馈功能已关闭测试。"}, headers=self.s1).status_code, 409)
        # 权限
        self.assertEqual(self.client.get("/api/admin/feedback", headers=self.s1).status_code, 403)
        self.assertEqual(self.client.post(f"/api/admin/feedback/{fb['id']}/resolve", json={"action": "resolve", "note": ""}).status_code, 401)

    # ---------------------------------------------------------------- 管理员账号
    def test_18_admin_create_disable_reset(self):
        # 列表（手机号脱敏）
        r = self.client.get("/api/admin/admins", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        admins = r.json()
        self.assertEqual(len(admins), 1)
        self.assertTrue(admins[0]["isSelf"])
        self.assertEqual(admins[0]["phoneMasked"], "139****0003")
        # 新增
        r = self.client.post("/api/admin/admins", json={"username": "admin04", "password": "Admin24680", "phone": "13800000004"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        created = r.json()
        self.assertEqual(created["username"], "admin04")
        # 重复用户名 409 / 弱密码 422 / 手机号重复 409
        self.assertEqual(self.client.post("/api/admin/admins", json={"username": "admin04", "password": "Admin24680"}, headers=self.admin_headers).status_code, 409)
        self.assertEqual(self.client.post("/api/admin/admins", json={"username": "admin05", "password": "weak"}, headers=self.admin_headers).status_code, 422)
        self.assertEqual(self.client.post("/api/admin/admins", json={"username": "admin05", "password": "Admin24680", "phone": "13800000004"}, headers=self.admin_headers).status_code, 409)
        # 新管理员能登录
        login = self.client.post("/api/auth/admin/login", json={"identifier": "admin04", "password": "Admin24680"})
        self.assertEqual(login.status_code, 200, login.text)
        admin04_token = login.json()["token"]
        # 不能禁用自己
        self.assertEqual(self.client.post(f"/api/admin/admins/{created['id']}/disable", headers=bearer(admin04_token)).status_code, 409)
        # admin04 禁用（由 admin03 执行）→ 会话失效 + 不能登录
        r = self.client.post(f"/api/admin/admins/{created['id']}/disable", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["disabled"])
        self.assertEqual(self.client.get("/api/auth/me", headers=bearer(admin04_token)).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/admin/login", json={"identifier": "admin04", "password": "Admin24680"}).status_code, 403)
        # 重置密码 → 旧会话失效（禁用期间登录仍被 403 拦截）
        r = self.client.post(f"/api/admin/admins/{created['id']}/reset-password", json={"password": "NewPass99"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        # 启用 → 旧密码已失效，新密码可登录
        self.client.post(f"/api/admin/admins/{created['id']}/enable", headers=self.admin_headers)
        self.assertEqual(self.client.post("/api/auth/admin/login", json={"identifier": "admin04", "password": "Admin24680"}).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/admin/login", json={"identifier": "admin04", "password": "NewPass99"}).status_code, 200)
        # 学生 token 无权管理管理员
        self.assertEqual(self.client.get("/api/admin/admins", headers=self.s1).status_code, 403)

    # ---------------------------------------------------------------- 系统设置与备份
    def test_19_system_info_settings_and_backup(self):
        r = self.client.get("/api/admin/system", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["config"]["payment"]["mode"], "mock")
        self.assertFalse(data["config"]["payment"]["configured"])
        self.assertFalse(data["config"]["wechatWeb"]["enabled"])
        self.assertFalse(data["config"]["wechatMini"]["enabled"])
        self.assertIn("backupDir", data["config"])
        self.assertEqual(data["settings"]["membership_enabled"], "1")
        self.assertEqual(data["settings"]["feedback_enabled"], "1")
        self.assertIn("dbSizeBytes", data)
        self.assertIn("counts", data)
        # 更新设置
        r = self.client.put("/api/admin/system/settings", json={"membership_enabled": False, "site_notice": "周末系统维护。"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["membership_enabled"], "0")
        self.assertEqual(r.json()["site_notice"], "周末系统维护。")
        data = self.client.get("/api/admin/system", headers=self.admin_headers).json()
        self.assertEqual(data["settings"]["membership_enabled"], "0")
        self.assertEqual(data["settings"]["site_notice"], "周末系统维护。")
        # 公告超长 422
        self.assertEqual(self.client.put("/api/admin/system/settings", json={"site_notice": "x" * 201}, headers=self.admin_headers).status_code, 422)
        # 空更新 422
        self.assertEqual(self.client.put("/api/admin/system/settings", json={}, headers=self.admin_headers).status_code, 422)
        # 备份
        r = self.client.post("/api/admin/system/backup", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        backup = r.json()
        self.assertTrue(backup["name"].startswith("xiaoju-manual-"))
        self.assertGreater(backup["sizeBytes"], 0)
        self.assertTrue(Path(os.environ["XIAOJU_DATA_DIR"], "backups", backup["name"]).exists())
        r = self.client.get("/api/admin/system/backups", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        names = [b["name"] for b in r.json()]
        self.assertIn(backup["name"], names)
        # 日志
        actions = [row["action"] for row in self.db_rows("SELECT action FROM review_log ORDER BY id DESC LIMIT 4")]
        self.assertIn("system_settings", actions)
        self.assertIn("system_backup", actions)
        # 权限
        self.assertEqual(self.client.get("/api/admin/system", headers=self.s1).status_code, 403)
        self.assertEqual(self.client.get("/api/admin/system").status_code, 401)

    # ---------------------------------------------------------------- 迁移幂等
    def test_20_migration_idempotent(self):
        before = {
            "plans": self.db_rows("SELECT COUNT(*) AS c FROM membership_plans")[0]["c"],
            "settings": self.db_rows("SELECT COUNT(*) AS c FROM app_settings")[0]["c"],
        }
        self.assertEqual(before["plans"], 3)  # 每个用例都是全新库：只有 3 个种子套餐
        init_db()
        init_db()
        after = {
            "plans": self.db_rows("SELECT COUNT(*) AS c FROM membership_plans")[0]["c"],
            "settings": self.db_rows("SELECT COUNT(*) AS c FROM app_settings")[0]["c"],
        }
        self.assertEqual(before, after)
        codes = [r["code"] for r in self.db_rows("SELECT code FROM membership_plans ORDER BY id")]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(codes[:3], ["month", "quarter", "year"])
        cols = [r["name"] for r in self.db_rows("PRAGMA table_info(users)")]
        self.assertIn("disabled", cols)
        self.assertTrue(all(r["disabled"] == 0 for r in self.db_rows("SELECT disabled FROM users")))
        keys = {r["key"] for r in self.db_rows("SELECT key FROM app_settings")}
        self.assertLessEqual({"membership_enabled", "feedback_enabled", "site_notice"}, keys)


if __name__ == "__main__":
    unittest.main()

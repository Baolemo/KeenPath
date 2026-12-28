"""后端接口测试（unittest + FastAPI TestClient）。运行：python -m unittest discover -s tests -v"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp(prefix="xiaoju_test_")
os.environ["XIAOJU_DATA_DIR"] = TMP
os.environ["XIAOJU_DB"] = str(Path(TMP) / "test.db")
# 测试进程内不读取本机真实的微信配置：默认走测试模式（mock），需要时在用例里用 patch.dict 临时配置
for _k in ("WECHAT_APP_ID", "WECHAT_APP_SECRET", "WECHAT_REDIRECT_URI"):
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, config, core  # noqa: E402
from app.db import connect, init_db  # noqa: E402
from app.main import app  # noqa: E402

SEED = Path(__file__).resolve().parent.parent / "seed"
BANK = json.loads((SEED / "bank.json").read_text(encoding="utf-8-sig"))
NOTES = json.loads((SEED / "notes.json").read_text(encoding="utf-8-sig"))

ADMIN_USERNAME = "admin01"
ADMIN_PHONE = "13900000001"
ADMIN_PW = "Admin12345"
WX1 = "wx_student_01"
WX2 = "wx_student_02"
OLD = "2000-01-01T00:00:00+00:00"
WX_ENV = {
    "WECHAT_APP_ID": "wx_test_appid_123",
    "WECHAT_APP_SECRET": "test_secret_should_not_be_real",
    "WECHAT_REDIRECT_URI": "https://school.example.com/api/auth/wechat/callback",
}
WX_USERINFO = {"openid": "o_real_openid_0001", "unionid": "u_real_unionid_0001", "avatarUrl": "https://thirdwx.qlogo.cn/mmopen/avatar.png", "nickname": "微信昵称"}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + token}


class ApiTests(unittest.TestCase):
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
        stats = core.import_bank(copy.deepcopy(BANK), copy.deepcopy(NOTES))
        self.assertEqual(stats["inserted"], 348)
        self.assertEqual(stats["skipped"], 0)
        # 每个用例独立重建：一个管理员（用户名 + 密码创建）+ 两个学生（都走微信 mock 登录自动注册）
        self.admin = self.setup_admin()
        self.admin_headers = bearer(self.admin["token"])
        self.s1_login = self.mock_login(WX1)
        self.s2_login = self.mock_login(WX2)
        self.s1 = bearer(self.s1_login["token"])
        self.s2 = bearer(self.s2_login["token"])

    # ---------------------------------------------------------------- helpers
    def wechat_authorize(self, expect: int = 200) -> dict:
        r = self.client.post("/api/auth/wechat/authorize")
        self.assertEqual(r.status_code, expect, r.text)
        return r.json()

    def mock_login(self, wxid: str, expect: int = 200) -> dict:
        """测试模式模拟微信登录：先取一次性 state，再用 wxid 登录。"""
        state = self.wechat_authorize()["state"]
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": wxid})
        self.assertEqual(r.status_code, expect, r.text)
        return r.json()

    def setup_admin(self, username: str = ADMIN_USERNAME, password: str = ADMIN_PW, phone: str | None = ADMIN_PHONE) -> dict:
        r = self.client.post("/api/auth/admin/setup", json={"username": username, "password": password, "phone": phone})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def db_exec(self, sql: str, args: tuple = ()):  # 测试里直接改库（如把 state 改成过期时间）
        conn = connect()
        try:
            conn.execute(sql, args)
            conn.commit()
        finally:
            conn.close()

    def db_rows(self, sql: str, args: tuple = ()) -> list:
        conn = connect()
        try:
            return [dict(r) for r in conn.execute(sql, args).fetchall()]
        finally:
            conn.close()

    def approve_publish(self, qid: str):
        r = self.client.post(f"/api/admin/questions/{qid}/review", json={"action": "approve", "note": "ok"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.post(f"/api/admin/questions/{qid}/publish", json={"published": True}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def first_question(self, grade=7, subject="数学"):
        r = self.client.get("/api/questions", params={"grade": grade, "subject": subject}, headers=self.s1)
        return r.json()["items"][0]

    def bank_item(self, qid: str):
        return next(q for q in BANK if q["id"] == qid)

    # ---------------------------------------------------------------- 原有业务（改为 Bearer 鉴权）

    def test_1_health_and_empty_meta(self):
        self.assertEqual(self.client.get("/api/health").json(), {"status": "ok"})
        meta = self.client.get("/api/meta").json()
        self.assertEqual(meta, {"grades": [], "totalPublished": 0})
        r = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s1)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["total"], 0)
        # 公开接口不带 token 也能访问
        self.assertEqual(self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}).status_code, 200)

    def test_2_admin_requires_bearer_admin(self):
        self.assertEqual(self.client.get("/api/admin/summary").status_code, 401)
        self.assertEqual(self.client.get("/api/admin/summary", headers=bearer("wrong-token")).status_code, 401)
        self.assertEqual(self.client.get("/api/admin/summary", headers={"Authorization": "Basic abc"}).status_code, 401)
        # 旧式口令头不再被接受
        self.assertEqual(self.client.get("/api/admin/summary", headers={"X-Admin-Token": "test-admin-token"}).status_code, 401)
        # 学生 token 访问后台接口 → 403
        self.assertEqual(self.client.get("/api/admin/summary", headers=self.s1).status_code, 403)
        r = self.client.get("/api/admin/summary", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["totals"], {"total": 348, "pending": 348, "approved": 0, "rejected": 0, "published": 0, "pendingNote": 0})

    def test_3_publish_flow_and_public_payload(self):
        qid = "J7-m02-01"
        q = self.bank_item(qid)
        r = self.client.post(f"/api/admin/questions/{qid}/publish", json={"published": True}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 409)
        self.approve_publish(qid)
        meta = self.client.get("/api/meta").json()
        self.assertEqual(meta["totalPublished"], 1)
        self.assertEqual(meta["grades"][0]["grade"], 7)
        self.assertEqual(meta["grades"][0]["subjects"][0]["subject"], "数学")
        self.assertEqual(meta["grades"][0]["subjects"][0]["topics"], [{"topic": "一元一次方程", "count": 1}])

        r = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s1)
        item = r.json()["items"][0]
        self.assertEqual(set(item), {"id", "grade", "subject", "topic", "prompt", "choices", "contentVersion"})
        self.assertEqual(len(item["choices"]), 4)
        self.assertEqual({c["id"] for c in item["choices"]}, {"0", "1", "2", "3"})
        self.assertEqual(item["contentVersion"], self.client.get("/api/admin/questions", params={"q": qid}, headers=self.admin_headers).json()["items"][0]["contentHash"][:12])
        raw = json.dumps(r.json(), ensure_ascii=False)
        for secret in (q["explanation"], q["studyNote"]):
            self.assertNotIn(secret, raw)
        again = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s1).json()["items"][0]
        self.assertEqual([c["id"] for c in item["choices"]], [c["id"] for c in again["choices"]])
        other = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s2).json()["items"][0]
        self.assertEqual({c["id"] for c in other["choices"]}, {"0", "1", "2", "3"})
        self.assertNotEqual([c["id"] for c in item["choices"]], [c["id"] for c in other["choices"]])
        # 管理员 token 访问公开题目接口：按匿名种子处理，不报错
        r = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["total"], 1)

    def test_4_shuffle_spreads_correct_option(self):
        r = self.client.post("/api/admin/batch", json={"action": "approve_publish", "scope": {"grade": 7, "subject": "数学"}, "note": "t"}, headers=self.admin_headers)
        self.assertEqual(r.json()["affected"], 60)
        items = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s1).json()["items"]
        self.assertEqual(len(items), 60)
        answers = {q["id"]: q["answer"] for q in BANK}
        positions = []
        for it in items:
            pos = [c["id"] for c in it["choices"]].index(answers[it["id"]])
            positions.append(pos)
        self.assertEqual(set(positions), {0, 1, 2, 3})
        for pos in range(4):
            self.assertGreaterEqual(positions.count(pos), 5)

    def test_5_grading_mistakes_and_stats(self):
        qid = "J7-m02-01"
        self.approve_publish(qid)
        q = self.first_question()
        correct_id = self.bank_item(qid)["answer"]
        wrong_id = str((int(correct_id) + 1) % 4)

        r = self.client.post("/api/attempts", json={"questionId": qid, "optionId": wrong_id, "contentVersion": q["contentVersion"], "clientAttemptId": "attempt-0001"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertFalse(body["correct"])
        self.assertEqual(body["answerOptionId"], correct_id)
        self.assertEqual(body["chosenOptionId"], wrong_id)
        self.assertTrue(body["explanation"])
        self.assertTrue(body["studyNote"])
        mistakes = self.client.get("/api/mistakes", headers=self.s1).json()
        self.assertEqual(mistakes["total"], 1)
        self.assertEqual(mistakes["items"][0]["id"], qid)
        self.assertEqual(mistakes["items"][0]["wrongCount"], 1)

        r = self.client.post("/api/attempts", json={"questionId": qid, "optionId": correct_id, "contentVersion": q["contentVersion"], "clientAttemptId": "attempt-0002"}, headers=self.s1)
        self.assertTrue(r.json()["correct"])
        self.assertEqual(self.client.get("/api/mistakes", headers=self.s1).json()["total"], 0)
        stats = self.client.get("/api/stats", headers=self.s1).json()
        self.assertEqual(stats["totalAttempts"], 2)
        self.assertEqual(stats["correctAttempts"], 1)
        self.assertEqual(stats["accuracy"], 0.5)
        # 其他学生不受影响：答题记录按登录用户 id 隔离
        self.assertEqual(self.client.get("/api/mistakes", headers=self.s2).json()["total"], 0)
        self.assertEqual(self.client.get("/api/stats", headers=self.s2).json()["totalAttempts"], 0)
        rows = self.db_rows("SELECT DISTINCT student_id FROM attempts")
        self.assertEqual({r["student_id"] for r in rows}, {str(self.s1_login["user"]["id"])})

    def test_6_attempt_idempotency(self):
        qid = "J7-m02-01"
        self.approve_publish(qid)
        q = self.first_question()
        payload = {"questionId": qid, "optionId": q["choices"][0]["id"], "contentVersion": q["contentVersion"], "clientAttemptId": "same-attempt-01"}
        a = self.client.post("/api/attempts", json=payload, headers=self.s1).json()
        b = self.client.post("/api/attempts", json=payload, headers=self.s1).json()
        self.assertEqual(a, b)
        self.assertEqual(self.client.get("/api/stats", headers=self.s1).json()["totalAttempts"], 1)
        self.approve_publish("J7-m02-02")
        r = self.client.post("/api/attempts", json=dict(payload, questionId="J7-m02-02"), headers=self.s1)
        self.assertEqual(r.status_code, 409)

    def test_7_attempt_validation(self):
        qid = "J7-m02-01"
        payload = {"questionId": qid, "optionId": "0", "contentVersion": None}
        # 未登录 401；旧式 X-Student-Id 不再被接受
        self.assertEqual(self.client.post("/api/attempts", json=payload).status_code, 401)
        self.assertEqual(self.client.post("/api/attempts", json=payload, headers={"X-Student-Id": "student-0001"}).status_code, 401)
        # 待审题不可提交
        self.assertEqual(self.client.post("/api/attempts", json=payload, headers=self.s1).status_code, 404)
        self.approve_publish(qid)
        q = self.first_question()
        base = {"questionId": qid, "optionId": "0", "contentVersion": q["contentVersion"]}
        self.assertEqual(self.client.post("/api/attempts", json=base, headers=bearer("bad-token")).status_code, 401)
        self.assertEqual(self.client.post("/api/attempts", json=dict(base, optionId="9"), headers=self.s1).status_code, 422)
        self.assertEqual(self.client.post("/api/attempts", json=dict(base, contentVersion="000000000000"), headers=self.s1).status_code, 409)
        self.assertEqual(self.client.post("/api/attempts", json=dict(base, questionId="NOPE-000"), headers=self.s1).status_code, 404)
        self.assertEqual(self.client.post("/api/attempts", json=dict(base, clientAttemptId="short"), headers=self.s1).status_code, 422)

    def test_8_favorites(self):
        qid = "J7-m02-01"
        self.assertEqual(self.client.put(f"/api/favorites/{qid}", headers=self.s1).status_code, 404)
        self.approve_publish(qid)
        r = self.client.put(f"/api/favorites/{qid}", headers=self.s1)
        self.assertEqual(r.json(), {"ok": True, "favorited": True})
        self.client.put(f"/api/favorites/{qid}", headers=self.s1)
        favs = self.client.get("/api/favorites", headers=self.s1).json()
        self.assertEqual([f["id"] for f in favs["items"]], [qid])
        self.assertNotIn("answer", favs["items"][0])
        self.assertEqual(self.client.delete(f"/api/favorites/{qid}", headers=self.s1).json(), {"ok": True, "favorited": False})
        self.assertEqual(self.client.get("/api/favorites", headers=self.s1).json()["total"], 0)

    def test_9_reject_and_unpublish_hide_question(self):
        qid = "J7-m02-01"
        self.approve_publish(qid)
        q = self.first_question()
        self.client.post("/api/attempts", json={"questionId": qid, "optionId": "0", "contentVersion": q["contentVersion"], "clientAttemptId": "attempt-0001"}, headers=self.s1)
        r = self.client.post(f"/api/admin/questions/{qid}/review", json={"action": "reject", "note": "解析有误"}, headers=self.admin_headers)
        self.assertEqual(r.json()["reviewStatus"], "rejected")
        self.assertFalse(r.json()["published"])
        self.assertEqual(self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s1).json()["total"], 0)
        self.assertEqual(self.client.post("/api/attempts", json={"questionId": qid, "optionId": "0", "contentVersion": q["contentVersion"]}, headers=self.s1).status_code, 404)
        self.assertEqual(self.client.get("/api/mistakes", headers=self.s1).json()["total"], 0)
        r = self.client.post(f"/api/admin/questions/{qid}/review", json={"action": "approve", "note": "已修正"}, headers=self.admin_headers)
        self.assertEqual(r.json()["reviewStatus"], "approved")
        self.assertFalse(r.json()["published"])
        self.assertEqual(self.client.get("/api/meta").json()["totalPublished"], 0)

    def test_10_reimport_changed_content_resets_publish(self):
        qid = "J7-m02-01"
        self.approve_publish(qid)
        changed = copy.deepcopy(BANK)
        for item in changed:
            if item["id"] == qid:
                item["explanation"] = item["explanation"] + "（修订）"
        stats = core.import_bank(changed, [])
        self.assertEqual(stats["updated"], 1)
        self.assertEqual(stats["reset_published"], 1)
        self.assertEqual(stats["unchanged"], 347)
        self.assertEqual(self.client.get("/api/meta").json()["totalPublished"], 0)
        row = self.client.get("/api/admin/questions", params={"q": qid}, headers=self.admin_headers).json()["items"][0]
        self.assertEqual(row["reviewStatus"], "pending")
        self.assertFalse(row["published"])
        stats = core.import_bank(changed, [])
        self.assertEqual(stats["unchanged"], 348)
        self.assertEqual(stats["updated"], 0)

    def test_11_batch_scope_guard_and_ops(self):
        r = self.client.post("/api/admin/batch", json={"action": "approve_publish", "scope": {}}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/api/admin/batch", json={"action": "approve_publish", "scope": {"grade": 8, "subject": "物理"}, "note": "批量"}, headers=self.admin_headers)
        self.assertEqual(r.json()["affected"], 40)
        meta = self.client.get("/api/meta").json()
        self.assertEqual(meta["totalPublished"], 40)
        self.assertEqual(meta["grades"][0]["grade"], 8)
        self.assertEqual(meta["grades"][0]["subjects"][0]["subject"], "物理")
        r = self.client.post("/api/admin/batch", json={"action": "reject", "scope": {"grade": 8, "subject": "物理"}, "note": "撤回"}, headers=self.admin_headers)
        self.assertEqual(r.json()["affected"], 40)
        self.assertEqual(self.client.get("/api/meta").json()["totalPublished"], 0)
        r = self.client.post("/api/admin/batch", json={"action": "approve_publish", "scope": {"grade": 8, "subject": "物理"}}, headers=self.admin_headers)
        self.assertEqual(r.json()["affected"], 0)

    def test_12_admin_list_filters_and_logs(self):
        r = self.client.get("/api/admin/questions", params={"grade": 9, "subject": "化学", "pageSize": 10}, headers=self.admin_headers)
        body = r.json()
        self.assertEqual(body["total"], 40)
        self.assertEqual(len(body["items"]), 10)
        self.assertEqual(body["page"], 1)
        r2 = self.client.get("/api/admin/questions", params={"grade": 9, "subject": "化学", "pageSize": 10, "page": 4}, headers=self.admin_headers)
        self.assertEqual(len(r2.json()["items"]), 10)
        r3 = self.client.get("/api/admin/questions", params={"q": "绝对值"}, headers=self.admin_headers)
        self.assertGreater(r3.json()["total"], 0)
        self.assertTrue(all("绝对值" in (i["prompt"] + i["topic"] + i["id"]) for i in r3.json()["items"]))
        self.approve_publish("J7-m02-01")
        logs = self.client.get("/api/admin/logs", headers=self.admin_headers).json()["items"]
        self.assertEqual(logs[0]["action"], "publish")
        self.assertEqual(logs[1]["action"], "review_approve")
        # 日志记录实际操作的管理员用户名
        self.assertEqual(logs[0]["actor"], self.admin["user"]["username"])
        # P1：summary 附带学习侧真实统计；批量预检只读返回真实影响数量
        s = self.client.get("/api/admin/summary", headers=self.admin_headers).json()
        self.assertIn("learning", s)
        self.assertEqual(s["learning"]["users"], 2)
        self.assertGreaterEqual(s["learning"]["attemptsTotal"], 0)
        # P1：优先复核口径 = 待审核且带审核备注（驳回留备注后批量重置，备注保留）
        self.assertEqual(s["totals"]["pendingNote"], 0)
        self.client.post("/api/admin/questions/J7-m02-01/review", json={"action": "reject", "note": "需要优先复核"}, headers=self.admin_headers)
        self.client.post("/api/admin/batch", json={"action": "reset", "scope": {"ids": ["J7-m02-01"]}}, headers=self.admin_headers)
        s2 = self.client.get("/api/admin/summary", headers=self.admin_headers).json()
        self.assertEqual(s2["totals"]["pendingNote"], 1)
        pv = self.client.post("/api/admin/batch/preview", json={"action": "approve_publish", "scope": {"grade": 9, "subject": "化学"}}, headers=self.admin_headers)
        self.assertEqual(pv.status_code, 200)
        self.assertGreaterEqual(pv.json()["affected"], 0)
        self.assertEqual(self.client.post("/api/admin/batch/preview", json={"action": "approve_publish", "scope": {"grade": 9, "subject": "化学"}}, headers=self.s1).status_code, 403)
        self.assertEqual(logs[1]["actor"], self.admin["user"]["username"])

    def test_13_notes(self):
        r = self.client.get("/api/notes")
        self.assertEqual(r.json()["total"], 78)
        r = self.client.get("/api/notes", params={"grade": 7, "subject": "数学"})
        items = r.json()["items"]
        self.assertGreater(len(items), 0)
        self.assertTrue(all(i["grade"] == 7 and i["subject"] == "数学" for i in items))
        self.assertTrue(all(i["note"] for i in items))

    # ---------------------------------------------------------------- 认证与账号（微信登录）

    def test_14_wechat_mock_login_autoregisters_with_random_username(self):
        # 未配置微信参数：config 明确告知测试模式
        r = self.client.get("/api/auth/wechat/config")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"enabled": False, "mock": True})

        # authorize：测试模式不返回微信 URL，只返回一次性 state
        a = self.wechat_authorize()
        self.assertFalse(a["enabled"])
        self.assertTrue(a["mock"])
        self.assertNotIn("authorizeUrl", a)
        self.assertGreaterEqual(len(a["state"]), 20)
        self.assertEqual(a["expiresIn"], 300)
        rows = self.db_rows("SELECT * FROM wechat_states WHERE state = ?", (a["state"],))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["mode"], "mock")
        self.assertIsNone(rows[0]["consumed_at"])
        self.assertEqual(rows[0]["expires_at"], auth._iso_after(seconds=auth.WECHAT_STATE_TTL))
        # 每次 authorize 的 state 都不同
        self.assertNotEqual(a["state"], self.wechat_authorize()["state"])

        # 新微信身份：自动注册学生账号，随机用户名「小橘」+6 位数字，不收集手机号 / 密码
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": a["state"], "wxid": "wx_new_user_01"})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["isNew"])
        self.assertEqual(body["mode"], "mock")
        user = body["user"]
        self.assertRegex(user["username"], r"^小橘\d{6}$")
        self.assertEqual(user["role"], "student")
        self.assertIsNone(user["avatarUrl"])
        self.assertEqual(set(user.keys()), {"id", "username", "role", "avatarUrl", "createdAt"})
        self.assertNotIn("phone", user)
        self.assertNotIn("hasPassword", user)
        self.assertNotIn("phone", r.text)
        # 返回的 token 立即可用
        me = self.client.get("/api/auth/me", headers=bearer(body["token"]))
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user"]["id"], user["id"])
        # 库里：openid 落库、手机号与密码均为空
        row = self.db_rows("SELECT * FROM users WHERE id = ?", (user["id"],))[0]
        self.assertEqual(row["wechat_openid"], "mock:wx_new_user_01")
        self.assertIsNone(row["wechat_unionid"])
        self.assertIsNone(row["avatar_url"])
        self.assertIsNone(row["phone"])
        self.assertIsNone(row["password_hash"])
        self.assertEqual(row["role"], "student")
        # 库里只存会话 token 的 SHA-256 哈希，不存明文 token
        sess = self.db_rows("SELECT * FROM sessions WHERE token_hash = ?", (hashlib.sha256(body["token"].encode()).hexdigest(),))
        self.assertEqual(len(sess), 1)
        self.assertEqual(sess[0]["user_id"], user["id"])
        self.assertEqual(self.db_rows("SELECT * FROM sessions WHERE token_hash = ?", (body["token"],)), [])
        # state 已标记消费
        self.assertIsNotNone(self.db_rows("SELECT consumed_at FROM wechat_states WHERE state = ?", (a["state"],))[0]["consumed_at"])

        # 同一微信身份再次登录：复用同一账号，不再新建
        again = self.mock_login("wx_new_user_01")
        self.assertFalse(again["isNew"])
        self.assertEqual(again["user"]["id"], user["id"])
        self.assertEqual(again["user"]["username"], user["username"])
        self.assertNotEqual(again["token"], body["token"])
        self.assertEqual(len(self.db_rows("SELECT id FROM users WHERE wechat_openid = ?", ("mock:wx_new_user_01",))), 1)

        # 另一个微信身份：新建另一个账号（setUp 的 2 个学生 + 刚才 1 个 + 现在 1 个 + 管理员 = 5）
        other = self.mock_login("wx_new_user_02")
        self.assertTrue(other["isNew"])
        self.assertNotEqual(other["user"]["id"], user["id"])
        self.assertRegex(other["user"]["username"], r"^小橘\d{6}$")
        self.assertEqual(len(self.db_rows("SELECT id FROM users WHERE role = 'student'")), 4)

        # 学生端单页应用的微信回调落地页可直接打开（由 FastAPI 托管 index.html）
        page = self.client.get("/wechat/callback")
        self.assertEqual(page.status_code, 200)
        self.assertIn("text/html", page.headers["content-type"])

    def test_15_wechat_state_single_use_expiry_and_mode_isolation(self):
        # state 一次性：用过的 state 再次登录失败
        state = self.wechat_authorize()["state"]
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": "wx_once"})
        self.assertEqual(r.status_code, 200, r.text)
        first_user = r.json()["user"]
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": "wx_once"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("已使用", r.json()["detail"])
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": "wx_other"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(self.db_rows("SELECT id FROM users WHERE role = 'student'")), 3)

        # 未知 / 空 state → 400
        for bad_state in ("not-a-real-state", "x" * 40):
            r = self.client.post("/api/auth/wechat/mock-login", json={"state": bad_state, "wxid": "wx_once"})
            self.assertEqual(r.status_code, 400)
            self.assertIn("无效", r.json()["detail"])

        # 非法 wxid → 422，且不消耗 state（同一个 state 修正后仍可登录）
        state = self.wechat_authorize()["state"]
        for bad_wxid in ("", " ", "a", "带 空格", "abc!", "x" * 65, "emoji😀"):
            r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": bad_wxid})
            self.assertEqual(r.status_code, 422, (bad_wxid, r.text))
        self.assertIsNone(self.db_rows("SELECT consumed_at FROM wechat_states WHERE state = ?", (state,))[0]["consumed_at"])
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": "wx_retry_ok"})
        self.assertEqual(r.status_code, 200, r.text)

        # 过期的 state → 400 且提示过期
        state = self.wechat_authorize()["state"]
        self.db_exec("UPDATE wechat_states SET expires_at = ? WHERE state = ?", (OLD, state))
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": "wx_expired"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("过期", r.json()["detail"])
        self.assertEqual(self.db_rows("SELECT id FROM users WHERE wechat_openid = 'mock:wx_expired'"), [])

        # 真实扫码（oauth）的 state 不能用于模拟登录，且不会被这次失败消耗
        self.db_exec(
            "INSERT INTO wechat_states (state, mode, expires_at, created_at) VALUES (?,?,?,?)",
            ("oauth-state-for-mock-test", "oauth", "2999-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
        )
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": "oauth-state-for-mock-test", "wxid": "wx_cross"})
        self.assertEqual(r.status_code, 400)
        self.assertIsNone(self.db_rows("SELECT consumed_at FROM wechat_states WHERE state = 'oauth-state-for-mock-test'")[0]["consumed_at"])

        # 模拟模式的 state 不能用于真实回调：回调页收到 error，state 不被消耗，仍可用于模拟登录
        state = self.wechat_authorize()["state"]
        r = self.client.get("/api/auth/wechat/callback", params={"code": "any-code", "state": state}, follow_redirects=False)
        self.assertEqual(r.status_code, 302)
        loc = r.headers["location"]
        self.assertTrue(loc.startswith("/wechat/callback?"), loc)
        self.assertIn("error=", loc)
        self.assertNotIn("ticket=", loc)
        self.assertIn("无效", urllib.parse.unquote(loc))
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": "wx_after_cross"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["isNew"], True)

        # 回调页路由本身不带参数也能打开（前端显示「登录失败，请重新发起」）
        self.assertEqual(self.client.get("/wechat/callback", params={"error": "x"}).status_code, 200)

    def test_16_real_wechat_oauth_flow_and_mock_disabled(self):
        # 先拿一个测试模式的 state：配置真实微信参数后，它既不能模拟登录，也不该被失败的请求消耗
        mock_state = self.wechat_authorize()["state"]
        with mock.patch.dict(os.environ, WX_ENV):
            # config：已配置 → enabled=true, mock=false, 返回 appId（不返回 appSecret）
            r = self.client.get("/api/auth/wechat/config")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json(), {"enabled": True, "mock": False, "appId": WX_ENV["WECHAT_APP_ID"]})
            self.assertNotIn("secret", r.text.lower())
            self.assertNotIn(WX_ENV["WECHAT_APP_SECRET"], r.text)

            # mock 入口不可用 → 404（即使带合法/任意 state、任意 wxid 都不行，也不建号）
            students_before = len(self.db_rows("SELECT id FROM users WHERE role = 'student'"))
            r = self.client.post("/api/auth/wechat/mock-login", json={"state": mock_state, "wxid": "wx_student_01"})
            self.assertEqual(r.status_code, 404)
            r = self.client.post("/api/auth/wechat/mock-login", json={"state": "whatever", "wxid": "wx_brand_new"})
            self.assertEqual(r.status_code, 404)
            r = self.client.post("/api/auth/wechat/mock-login", json={"state": mock_state, "wxid": "bad wxid!"})
            self.assertEqual(r.status_code, 404)
            self.assertEqual(len(self.db_rows("SELECT id FROM users WHERE role = 'student'")), students_before)
            self.assertIsNone(self.db_rows("SELECT consumed_at FROM wechat_states WHERE state = ?", (mock_state,))[0]["consumed_at"])

            # authorize：返回微信开放平台网站应用扫码授权 URL
            a = self.wechat_authorize()
            self.assertTrue(a["enabled"])
            self.assertFalse(a["mock"])
            url = a["authorizeUrl"]
            parsed = urllib.parse.urlparse(url)
            self.assertEqual(f"{parsed.scheme}://{parsed.netloc}{parsed.path}", "https://open.weixin.qq.com/connect/qrconnect")
            self.assertEqual(url.split("#")[-1], "wechat_redirect")
            q = urllib.parse.parse_qs(parsed.query)
            self.assertEqual(q["appid"], [WX_ENV["WECHAT_APP_ID"]])
            self.assertEqual(q["redirect_uri"], [WX_ENV["WECHAT_REDIRECT_URI"]])
            self.assertEqual(q["response_type"], ["code"])
            self.assertEqual(q["scope"], ["snsapi_login"])
            self.assertEqual(q["state"], [a["state"]])
            self.assertNotIn(WX_ENV["WECHAT_APP_SECRET"], url)
            self.assertEqual(self.db_rows("SELECT mode FROM wechat_states WHERE state = ?", (a["state"],))[0]["mode"], "oauth")

            # 回调：校验 state → 用 code 换 openid → 302 到前端回调页（只带一次性 ticket，不带会话 token）
            with mock.patch("app.auth.wechat_exchange_code", return_value=dict(WX_USERINFO)) as fake:
                r = self.client.get("/api/auth/wechat/callback", params={"code": "CODE-001", "state": a["state"]}, follow_redirects=False)
                self.assertEqual(r.status_code, 302)
                loc = r.headers["location"]
                self.assertTrue(loc.startswith("/wechat/callback?ticket="), loc)
                fake.assert_called_once_with("CODE-001")
                ticket = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["ticket"][0]
                self.assertGreaterEqual(len(ticket), 32)
                # state 一次性：同一 state 再次回调（哪怕换 code）被拒，且不会再调微信接口
                r2 = self.client.get("/api/auth/wechat/callback", params={"code": "CODE-001", "state": a["state"]}, follow_redirects=False)
                self.assertEqual(r2.status_code, 302)
                self.assertIn("error=", r2.headers["location"])
                self.assertNotIn("ticket=", r2.headers["location"])
                self.assertEqual(fake.call_count, 1)
                # 授权码无效（换不到 openid）
                fake.side_effect = core.ApiError(400, "微信授权失败（40029 invalid code），请重新扫码")
                a_bad = self.wechat_authorize()
                r_bad = self.client.get("/api/auth/wechat/callback", params={"code": "BAD", "state": a_bad["state"]}, follow_redirects=False)
                self.assertEqual(r_bad.status_code, 302)
                self.assertIn("error=", r_bad.headers["location"])
                self.assertIn("invalid+code", r_bad.headers["location"])
                fake.side_effect = None
                # 没有 code（用户取消授权）
                a_cancel = self.wechat_authorize()
                r_cancel = self.client.get("/api/auth/wechat/callback", params={"state": a_cancel["state"]}, follow_redirects=False)
                self.assertEqual(r_cancel.status_code, 302)
                self.assertIn("error=", r_cancel.headers["location"])
                self.assertIn("取消", urllib.parse.unquote(r_cancel.headers["location"]))

                # 库里保存的是 ticket 的哈希，不是明文
                th = hashlib.sha256(ticket.encode()).hexdigest()
                trow = self.db_rows("SELECT * FROM wechat_tickets WHERE ticket_hash = ?", (th,))[0]
                self.assertIsNone(trow["consumed_at"])
                self.assertEqual(trow["is_new"], 1)
                self.assertEqual(self.db_rows("SELECT * FROM wechat_tickets WHERE ticket_hash = ?", (ticket,)), [])

                # 前端回调页用 ticket 换会话 token：自动注册学生账号，写入 openid / unionid / 头像
                r = self.client.post("/api/auth/wechat/exchange", json={"ticket": ticket})
                self.assertEqual(r.status_code, 200, r.text)
                body = r.json()
                self.assertNotIn(ticket, json.dumps(body))
                self.assertTrue(body["isNew"])
                self.assertEqual(body["mode"], "oauth")
                user = body["user"]
                self.assertRegex(user["username"], r"^小橘\d{6}$")
                self.assertNotEqual(user["username"], WX_USERINFO["nickname"])  # 用户名随机生成，不用微信昵称
                self.assertEqual(user["avatarUrl"], WX_USERINFO["avatarUrl"])
                self.assertNotIn("phone", user)
                token = body["token"]
                self.assertEqual(self.client.get("/api/auth/me", headers=bearer(token)).json()["user"]["id"], user["id"])
                row = self.db_rows("SELECT * FROM users WHERE id = ?", (user["id"],))[0]
                self.assertEqual(row["wechat_openid"], WX_USERINFO["openid"])
                self.assertEqual(row["wechat_unionid"], WX_USERINFO["unionid"])
                self.assertEqual(row["avatar_url"], WX_USERINFO["avatarUrl"])
                self.assertIsNone(row["phone"])
                self.assertIsNone(row["password_hash"])
                # ticket 一次性：再用同一个 ticket 换 token → 400
                r = self.client.post("/api/auth/wechat/exchange", json={"ticket": ticket})
                self.assertEqual(r.status_code, 400)
                self.assertIn("已使用", r.json()["detail"])
                # 不存在的 ticket → 400
                r = self.client.post("/api/auth/wechat/exchange", json={"ticket": "not-a-real-ticket-0000000000000000"})
                self.assertEqual(r.status_code, 400)

                # 同一 openid 再次扫码：复用账号（isNew=false），不重复建号
                a2 = self.wechat_authorize()
                r = self.client.get("/api/auth/wechat/callback", params={"code": "CODE-002", "state": a2["state"]}, follow_redirects=False)
                ticket2 = urllib.parse.parse_qs(urllib.parse.urlparse(r.headers["location"]).query)["ticket"][0]
                r = self.client.post("/api/auth/wechat/exchange", json={"ticket": ticket2})
                self.assertEqual(r.status_code, 200, r.text)
                self.assertFalse(r.json()["isNew"])
                self.assertEqual(r.json()["user"]["id"], user["id"])
                self.assertEqual(r.json()["user"]["username"], user["username"])
                self.assertEqual(len(self.db_rows("SELECT id FROM users WHERE wechat_openid = ?", (WX_USERINFO["openid"],))), 1)

                # 另一个微信身份（unionid 相同也算不同网站应用用户）→ 另一个新账号
                fake.return_value = {"openid": "o_real_openid_0002", "unionid": None, "avatarUrl": None, "nickname": None}
                a3 = self.wechat_authorize()
                r = self.client.get("/api/auth/wechat/callback", params={"code": "CODE-003", "state": a3["state"]}, follow_redirects=False)
                ticket3 = urllib.parse.parse_qs(urllib.parse.urlparse(r.headers["location"]).query)["ticket"][0]
                r = self.client.post("/api/auth/wechat/exchange", json={"ticket": ticket3})
                self.assertEqual(r.status_code, 200, r.text)
                self.assertTrue(r.json()["isNew"])
                self.assertNotEqual(r.json()["user"]["id"], user["id"])
                self.assertIsNone(r.json()["user"]["avatarUrl"])

                # ticket 过期（2 分钟）→ 400 且提示过期，不签发会话
                a4 = self.wechat_authorize()
                r = self.client.get("/api/auth/wechat/callback", params={"code": "CODE-004", "state": a4["state"]}, follow_redirects=False)
                ticket4 = urllib.parse.parse_qs(urllib.parse.urlparse(r.headers["location"]).query)["ticket"][0]
                self.db_exec("UPDATE wechat_tickets SET expires_at = ? WHERE ticket_hash = ?", (OLD, hashlib.sha256(ticket4.encode()).hexdigest()))
                r = self.client.post("/api/auth/wechat/exchange", json={"ticket": ticket4})
                self.assertEqual(r.status_code, 400)
                self.assertIn("过期", r.json()["detail"])

                # 过期的 oauth state 回调 → 拒绝，不调微信接口
                a5 = self.wechat_authorize()
                self.db_exec("UPDATE wechat_states SET expires_at = ? WHERE state = ?", (OLD, a5["state"]))
                calls_before = fake.call_count
                r = self.client.get("/api/auth/wechat/callback", params={"code": "CODE-005", "state": a5["state"]}, follow_redirects=False)
                self.assertEqual(r.status_code, 302)
                self.assertIn("error=", r.headers["location"])
                self.assertIn("过期", urllib.parse.unquote(r.headers["location"]))
                self.assertEqual(fake.call_count, calls_before)

        # 退出配置后：状态码恢复，之前那个 mock state 没有被失败的 404 请求消耗，仍可完成模拟登录
        self.assertEqual(self.client.get("/api/auth/wechat/config").json(), {"enabled": False, "mock": True})
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": mock_state, "wxid": "wx_student_01"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["user"]["id"], self.s1_login["user"]["id"])

    def test_17_wechat_config_partial_or_missing_redirect(self):
        # 只配了 APP_ID 没配 SECRET：仍算未配置（测试模式）
        with mock.patch.dict(os.environ, {"WECHAT_APP_ID": "wx_only_id", "WECHAT_APP_SECRET": "", "WECHAT_REDIRECT_URI": ""}):
            self.assertEqual(self.client.get("/api/auth/wechat/config").json(), {"enabled": False, "mock": True})
            self.assertEqual(self.client.post("/api/auth/wechat/mock-login", json={"state": self.wechat_authorize()["state"], "wxid": "wx_partial"}).status_code, 200)
        # 配了 ID + SECRET 但缺回调地址：enabled=true，authorize 明确报 503，不会生成残缺 URL
        with mock.patch.dict(os.environ, {"WECHAT_APP_ID": "wx_only_id", "WECHAT_APP_SECRET": "only_secret", "WECHAT_REDIRECT_URI": ""}):
            self.assertEqual(self.client.get("/api/auth/wechat/config").json(), {"enabled": True, "mock": False, "appId": "wx_only_id"})
            r = self.client.post("/api/auth/wechat/authorize")
            self.assertEqual(r.status_code, 503)
            self.assertIn("WECHAT_REDIRECT_URI", r.json()["detail"])
            self.assertEqual(self.db_rows("SELECT state FROM wechat_states WHERE mode = 'oauth'"), [])
            r = self.client.post("/api/auth/wechat/mock-login", json={"state": "anything", "wxid": "wx_partial"})
            self.assertEqual(r.status_code, 404)
        # 回调在未配置时被访问：即使 state 合法也拒绝，不会用空 appid 去请求微信
        self.db_exec(
            "INSERT INTO wechat_states (state, mode, expires_at, created_at) VALUES (?,?,?,?)",
            ("oauth-state-unconfigured", "oauth", "2999-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
        )
        real_exchange = auth.wechat_exchange_code
        with mock.patch("app.auth.wechat_exchange_code", side_effect=real_exchange) as fake:
            r = self.client.get("/api/auth/wechat/callback", params={"code": "x", "state": "oauth-state-unconfigured"}, follow_redirects=False)
            self.assertEqual(r.status_code, 302)
            self.assertIn("error=", r.headers["location"])
            self.assertNotIn("ticket=", r.headers["location"])
            self.assertIn("未配置", urllib.parse.unquote(r.headers["location"]))
            self.assertEqual(fake.call_count, 1)  # 真实换码函数在未配置时直接拒绝，未发网络请求
            # state 已被消费，重放同样被拒
            r = self.client.get("/api/auth/wechat/callback", params={"code": "x", "state": "oauth-state-unconfigured"}, follow_redirects=False)
            self.assertIn("error=", r.headers["location"])
            self.assertEqual(fake.call_count, 1)
        # 真实换码函数在未配置时直接拒绝（不发网络请求）
        with self.assertRaises(core.ApiError) as cm:
            auth.wechat_exchange_code("some-code")
        self.assertEqual(cm.exception.status, 400)
        self.assertIn("未配置", cm.exception.detail)

    def test_18_username_change(self):
        s = self.s1_login
        h = self.s1
        self.assertRegex(s["user"]["username"], r"^小橘\d{6}$")
        # 非法用户名
        for bad in ("", "a", "  ", "123456", "12345678", "a" * 17, "带 空格", "abc-def", "小明!", "小橘😀"):
            r = self.client.put("/api/me/username", json={"username": bad}, headers=h)
            self.assertEqual(r.status_code, 422, (bad, r.text))
        # 改成自定义中文用户名
        r = self.client.put("/api/me/username", json={"username": "  小明同学  "}, headers=h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["user"]["username"], "小明同学")
        self.assertNotIn("phone", r.json()["user"])
        self.assertEqual(self.client.get("/api/auth/me", headers=h).json()["user"]["username"], "小明同学")
        self.assertEqual(self.db_rows("SELECT username_key FROM users WHERE id = ?", (s["user"]["id"],))[0]["username_key"], "小明同学")
        # 只改自己的用户名：另一个学生不受影响，微信身份与账号绑定不变
        self.assertEqual(self.client.get("/api/auth/me", headers=self.s2).json()["user"]["username"], self.s2_login["user"]["username"])
        self.assertEqual(self.client.get("/api/auth/me", headers=h).json()["user"]["username"], "小明同学")
        # 与他人重名 → 409（中英文均不区分大小写）
        r = self.client.put("/api/me/username", json={"username": self.s2_login["user"]["username"]}, headers=h)
        self.assertEqual(r.status_code, 409)
        r = self.client.put("/api/me/username", json={"username": "Alice_01"}, headers=h)
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.put("/api/me/username", json={"username": "alice_01"}, headers=self.s2)
        self.assertEqual(r.status_code, 409)
        # 改回自己的大小写不同写法允许（只与自己冲突不算）
        r = self.client.put("/api/me/username", json={"username": "ALICE_01"}, headers=h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["user"]["username"], "ALICE_01")
        # 改名后微信登录仍回到同一账号，且显示新用户名
        again = self.mock_login(WX1)
        self.assertFalse(again["isNew"])
        self.assertEqual(again["user"]["id"], s["user"]["id"])
        self.assertEqual(again["user"]["username"], "ALICE_01")
        # 用户名不能改成纯数字
        r = self.client.put("/api/me/username", json={"username": "13800000001"}, headers=h)
        self.assertEqual(r.status_code, 422)
        # 不能改成管理员已占用的用户名
        r = self.client.put("/api/me/username", json={"username": ADMIN_USERNAME.upper()}, headers=h)
        self.assertEqual(r.status_code, 409)
        # 未登录
        self.assertEqual(self.client.put("/api/me/username", json={"username": "匿名用户"}).status_code, 401)
        # 管理员也可以改自己的用户名，改完日志记录新用户名
        r = self.client.put("/api/me/username", json={"username": "教务主任"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["user"]["role"], "admin")
        self.assertEqual(r.json()["user"]["phone"], ADMIN_PHONE)
        self.approve_publish("J7-m02-01")
        logs = self.client.get("/api/admin/logs", headers=self.admin_headers).json()["items"]
        self.assertEqual([x["actor"] for x in logs[:2]], ["教务主任", "教务主任"])
        self.assertEqual(self.client.get("/api/admin/summary", headers=self.admin_headers).status_code, 200)

    def test_19_admin_password_login_and_change_password(self):
        admin_user = self.admin["user"]
        self.assertEqual(set(admin_user.keys()), {"id", "username", "role", "avatarUrl", "createdAt", "phone", "hasPassword"})
        self.assertEqual(admin_user["username"], ADMIN_USERNAME)
        self.assertEqual(admin_user["role"], "admin")
        self.assertEqual(admin_user["phone"], ADMIN_PHONE)
        self.assertTrue(admin_user["hasPassword"])
        self.assertIsNone(admin_user["avatarUrl"])
        # 登录只保留「用户名或手机号 + 密码」：用户名、用户名大小写不同写法、手机号都能登录
        for ident in (ADMIN_USERNAME, ADMIN_USERNAME.upper(), ADMIN_PHONE):
            r = self.client.post("/api/auth/admin/login", json={"identifier": ident, "password": ADMIN_PW})
            self.assertEqual(r.status_code, 200, r.text)
            body = r.json()
            self.assertNotIn("isNew", body)
            self.assertEqual(body["user"]["id"], admin_user["id"])
            self.assertEqual(body["user"]["role"], "admin")
            self.assertEqual(self.client.get("/api/auth/me", headers=bearer(body["token"])).status_code, 200)
            self.assertEqual(self.client.get("/api/admin/summary", headers=bearer(body["token"])).status_code, 200)
        # 密码错误 / 账号不存在 → 同样的 401 提示，不泄露账号是否存在
        for ident, pw in ((ADMIN_USERNAME, "Wrong12345"), (ADMIN_PHONE, "Wrong12345"), ("nobody", ADMIN_PW), ("13899998888", ADMIN_PW), ("", "")):
            r = self.client.post("/api/auth/admin/login", json={"identifier": ident, "password": pw})
            self.assertIn(r.status_code, (401, 422), (ident, r.text))
            if r.status_code == 401:
                self.assertEqual(r.json()["detail"], "账号或密码错误")
        # 密码在库里只存 PBKDF2 哈希，不存明文
        row = self.db_rows("SELECT password_hash, wechat_openid FROM users WHERE id = ?", (admin_user["id"],))[0]
        self.assertTrue(row["password_hash"].startswith("pbkdf2_sha256$"))
        self.assertNotIn(ADMIN_PW, row["password_hash"])
        self.assertIsNone(row["wechat_openid"])
        self.assertTrue(auth.verify_password(ADMIN_PW, row["password_hash"]))
        # 修改密码：未登录 401；原密码错误 / 新旧相同 → 400；弱密码 → 422
        self.assertEqual(self.client.put("/api/me/password", json={"oldPassword": ADMIN_PW, "newPassword": "NewPassw0rd"}).status_code, 401)
        for weak in ("short1a", "abcdefgh", "12345678", "a1" * 40, ""):
            r = self.client.put("/api/me/password", json={"oldPassword": ADMIN_PW, "newPassword": weak}, headers=self.admin_headers)
            self.assertEqual(r.status_code, 422, (weak, r.text))
        self.assertEqual(self.client.put("/api/me/password", json={"oldPassword": "Wrong12345", "newPassword": "NewPassw0rd"}, headers=self.admin_headers).status_code, 400)
        self.assertEqual(self.client.put("/api/me/password", json={"newPassword": "NewPassw0rd"}, headers=self.admin_headers).status_code, 400)
        self.assertEqual(self.client.put("/api/me/password", json={"oldPassword": ADMIN_PW, "newPassword": ADMIN_PW}, headers=self.admin_headers).status_code, 400)
        # 先开第二个管理员会话，再改密：原密码失效、新密码生效；其他会话被注销、当前会话保留
        other = self.client.post("/api/auth/admin/login", json={"identifier": ADMIN_USERNAME, "password": ADMIN_PW}).json()["token"]
        r = self.client.put("/api/me/password", json={"oldPassword": ADMIN_PW, "newPassword": "NewPassw0rd"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["user"]["hasPassword"])
        self.assertEqual(self.client.get("/api/auth/me", headers=self.admin_headers).status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me", headers=bearer(other)).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/admin/login", json={"identifier": ADMIN_USERNAME, "password": ADMIN_PW}).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/admin/login", json={"identifier": ADMIN_USERNAME, "password": "NewPassw0rd"}).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/admin/login", json={"identifier": ADMIN_PHONE, "password": "NewPassw0rd"}).status_code, 200)
        # 改密不影响学生账号
        self.assertEqual(self.client.get("/api/auth/me", headers=self.s1).status_code, 200)
        self.assertEqual(self.mock_login(WX1)["user"]["id"], self.s1_login["user"]["id"])

    def test_20_first_admin_setup_requires_empty_state(self):
        """没有任何管理员的库上验证首次创建流程：用户名 + 密码（+ 可选手机号），不再需要验证码。"""
        self.db_exec("DELETE FROM sessions")
        self.db_exec("DELETE FROM wechat_tickets")
        self.db_exec("DELETE FROM users")
        self.assertEqual(self.client.get("/api/auth/admin-setup-status").json(), {"needsSetup": True})
        # 参数校验：用户名 / 密码 / 可选手机号
        for payload, code in (
            ({"username": "a", "password": "Admin12345"}, 422),
            ({"username": "123456", "password": "Admin12345"}, 422),
            ({"username": "王老师", "password": "weak"}, 422),
            ({"username": "王老师", "password": "abcdefgh"}, 422),
            ({"username": "王老师", "password": "Admin12345", "phone": "12345"}, 422),
            ({"username": "", "password": "Admin12345"}, 422),
        ):
            r = self.client.post("/api/auth/admin/setup", json=payload)
            self.assertEqual(r.status_code, code, (payload, r.text))
        self.assertEqual(self.db_rows("SELECT id FROM users"), [])
        # 不带手机号也能创建：用户名就是自定义的「王老师」
        r = self.client.post("/api/auth/admin/setup", json={"username": "  王老师  ", "password": "Admin12345"})
        self.assertEqual(r.status_code, 200, r.text)
        admin = r.json()
        self.assertEqual(admin["user"]["username"], "王老师")
        self.assertEqual(admin["user"]["role"], "admin")
        self.assertIsNone(admin["user"]["phone"])
        self.assertTrue(admin["token"])
        self.assertEqual(self.client.get("/api/auth/admin-setup-status").json(), {"needsSetup": False})
        self.assertEqual(self.client.get("/api/admin/summary", headers=bearer(admin["token"])).status_code, 200)
        # 可用用户名 + 密码登录；手机号为空，不能用手机号登录
        self.assertEqual(self.client.post("/api/auth/admin/login", json={"identifier": "王老师", "password": "Admin12345"}).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/admin/login", json={"identifier": ADMIN_PHONE, "password": "Admin12345"}).status_code, 401)
        # 创建后立刻不能再创建第二个管理员
        for payload in (
            {"username": "李老师", "password": "Admin12345", "phone": "13911114444"},
            {"username": "王老师", "password": "Admin12345"},
            {"username": "李老师", "password": "Admin12345"},
        ):
            r = self.client.post("/api/auth/admin/setup", json=payload)
            self.assertEqual(r.status_code, 409, (payload, r.text))
        self.assertEqual(len(self.db_rows("SELECT id FROM users WHERE role = 'admin'")), 1)

        # 再模拟一次全新库：带可选手机号创建，并学生账号不能占用管理员入口
        self.db_exec("DELETE FROM sessions")
        self.db_exec("DELETE FROM users")
        self.assertEqual(self.client.get("/api/auth/admin-setup-status").json(), {"needsSetup": True})
        self.mock_login("wx_before_admin")
        r = self.client.post("/api/auth/admin/setup", json={"username": "李老师", "password": "Admin12345", "phone": "13911112222"})
        self.assertEqual(r.status_code, 200, r.text)
        admin2 = r.json()
        self.assertEqual(admin2["user"]["username"], "李老师")
        self.assertEqual(admin2["user"]["phone"], "13911112222")
        # 用户名或手机号都能登录
        for ident in ("李老师", "13911112222"):
            r = self.client.post("/api/auth/admin/login", json={"identifier": ident, "password": "Admin12345"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["user"]["id"], admin2["user"]["id"])
        # 学生账号（含刚才微信登录创建的学生）不能从管理员入口登录
        r = self.client.post("/api/auth/admin/login", json={"identifier": "小橘000000", "password": "Admin12345"})
        self.assertEqual(r.status_code, 401)
        student = self.mock_login("wx_before_admin")
        r = self.client.post("/api/auth/admin/login", json={"identifier": student["user"]["username"], "password": "Admin12345"})
        self.assertEqual(r.status_code, 403)
        self.assertIn("学生账号", r.json()["detail"])
        # 管理员不能从学生端入口登录（学生密码入口已下线）
        self.assertEqual(self.client.post("/api/auth/student/login", json={"identifier": "李老师", "password": "Admin12345"}).status_code, 404)

    def test_21_role_isolation_logout_and_removed_endpoints(self):
        admin_h = self.admin_headers
        s1 = self.s1
        # 管理员 token 不能调学生端业务接口
        for method, path, kwargs in (
            ("get", "/api/mistakes", {}),
            ("get", "/api/favorites", {}),
            ("get", "/api/stats", {}),
            ("post", "/api/attempts", {"json": {"questionId": "J7-m02-01", "optionId": "0"}}),
        ):
            r = getattr(self.client, method)(path, headers=admin_h, **kwargs)
            self.assertEqual(r.status_code, 403, (path, r.text))
        # 学生 token 不能调后台接口 → 403
        for method, path, kwargs in (
            ("get", "/api/admin/summary", {}),
            ("get", "/api/admin/questions", {}),
            ("get", "/api/admin/logs", {}),
            ("post", "/api/admin/questions/J7-m02-01/review", {"json": {"action": "approve", "note": ""}}),
            ("post", "/api/admin/questions/J7-m02-01/publish", {"json": {"published": True}}),
            ("post", "/api/admin/batch", {"json": {"action": "approve_publish", "scope": {"all": True}}}),
        ):
            r = getattr(self.client, method)(path, headers=s1, **kwargs)
            self.assertEqual(r.status_code, 403, (path, r.text))
        # 学生账号没有密码：不能设置/修改密码，也不能从管理员入口登录
        for pw_body in ({"newPassword": "Passw0rd!"}, {"oldPassword": "x", "newPassword": "Passw0rd!"}):
            r = self.client.put("/api/me/password", json=pw_body, headers=s1)
            self.assertEqual(r.status_code, 403)
            self.assertIn("微信登录", r.json()["detail"])
        r = self.client.post("/api/auth/admin/login", json={"identifier": self.s1_login["user"]["username"], "password": "Passw0rd!"})
        self.assertEqual(r.status_code, 403)
        self.assertIn("学生账号", r.json()["detail"])
        # 学生账号确实没有密码哈希
        self.assertIsNone(self.db_rows("SELECT password_hash FROM users WHERE id = ?", (self.s1_login["user"]["id"],))[0]["password_hash"])
        # 管理员账号不会出现在学生端的任何数据里：未上架时学生端为空
        self.assertEqual(self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=s1).json()["total"], 0)
        # 手机号验证码登录、学生密码登录等旧接口全部下线（404）
        for method, path, payload in (
            ("post", "/api/auth/code", {"phone": "13800000001", "purpose": "student_login"}),
            ("post", "/api/auth/student/code-login", {"phone": "13800000001", "code": "123456"}),
            ("post", "/api/auth/student/login", {"identifier": ADMIN_USERNAME, "password": ADMIN_PW}),
            ("post", "/api/auth/admin/code-login", {"phone": ADMIN_PHONE, "code": "123456"}),
        ):
            r = getattr(self.client, method)(path, json=payload)
            self.assertEqual(r.status_code, 404, (path, r.text))
            self.assertNotIn("testCode", r.text)
        # 未登录访问受保护接口 → 401
        for method, path in (("get", "/api/auth/me"), ("get", "/api/stats"), ("get", "/api/admin/summary"), ("put", "/api/me/username"), ("put", "/api/me/password")):
            r = getattr(self.client, method)(path, **({"json": {"username": "abc", "oldPassword": "x", "newPassword": "Abcd1234"}} if method == "put" else {}))
            self.assertEqual(r.status_code, 401, path)
        # 登出：token 立即失效；重复登出幂等；不影响另一个学生
        token = self.s1_login["token"]
        self.assertEqual(self.client.get("/api/auth/me", headers=bearer(token)).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout", headers=bearer(token)).json(), {"ok": True})
        self.assertEqual(self.client.get("/api/auth/me", headers=bearer(token)).status_code, 401)
        self.assertEqual(self.client.get("/api/stats", headers=bearer(token)).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/logout", headers=bearer(token)).json(), {"ok": True})
        self.assertEqual(self.client.get("/api/auth/me", headers=self.s2).status_code, 200)
        # 管理员登出后后台接口 401，学生 token 仍是 403
        self.assertEqual(self.client.post("/api/auth/logout", headers=admin_h).json(), {"ok": True})
        self.assertEqual(self.client.get("/api/admin/summary", headers=admin_h).status_code, 401)
        self.assertEqual(self.client.get("/api/admin/summary", headers=self.s2).status_code, 403)

    def test_22_schema_and_legacy_database_migration(self):
        # 新库表结构：users 新列、可空 phone / 密码、wechat_openid 唯一；旧验证码表已删除
        cols = {r["name"]: r for r in self.db_rows("PRAGMA table_info(users)")}
        for name in ("wechat_openid", "wechat_unionid", "avatar_url", "phone", "password_hash"):
            self.assertIn(name, cols)
        self.assertEqual(cols["phone"]["notnull"], 0)
        self.assertEqual(cols["password_hash"]["notnull"], 0)
        self.assertEqual(cols["wechat_openid"]["notnull"], 0)
        uniques = self.db_rows("PRAGMA index_list(users)")
        unique_cols = set()
        for idx in uniques:
            if idx["unique"]:
                unique_cols.update(r["name"] for r in self.db_rows(f"PRAGMA index_info('{idx['name']}')"))
        self.assertIn("wechat_openid", unique_cols)
        self.assertIn("username_key", unique_cols)
        self.assertIn("phone", unique_cols)
        tables = {r["name"] for r in self.db_rows("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertNotIn("verification_codes", tables)
        self.assertTrue({"users", "sessions", "wechat_states", "wechat_tickets"} <= tables)
        # 数据库层面保证 wechat_openid 唯一
        now_s = "2026-01-01T00:00:00+00:00"
        with self.assertRaises(sqlite3.IntegrityError):
            self.db_exec(
                "INSERT INTO users (username, username_key, phone, password_hash, role, wechat_openid, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                ("重复微信", "重复微信", None, None, "student", "mock:wx_student_01", now_s, now_s),
            )

        # 旧版数据库（手机号 NOT NULL、有 verification_codes 表、存在管理员与学生数据）升级迁移
        legacy_path = Path(TMP) / "legacy.db"
        for suffix in ("", "-wal", "-shm"):
            f = Path(str(legacy_path) + suffix)
            if f.exists():
                f.unlink()
        con = sqlite3.connect(legacy_path)
        try:
            con.executescript(
                """
                CREATE TABLE users (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  username TEXT NOT NULL,
                  username_key TEXT NOT NULL UNIQUE,
                  phone TEXT NOT NULL UNIQUE,
                  password_hash TEXT,
                  role TEXT NOT NULL DEFAULT 'student' CHECK(role IN ('student', 'admin')),
                  created_at TEXT NOT NULL,
                  updated_at TEXT NOT NULL
                );
                CREATE TABLE sessions (
                  token_hash TEXT PRIMARY KEY,
                  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                  created_at TEXT NOT NULL,
                  expires_at TEXT NOT NULL,
                  last_seen_at TEXT NOT NULL
                );
                CREATE TABLE verification_codes (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  phone TEXT NOT NULL,
                  purpose TEXT NOT NULL,
                  code TEXT NOT NULL,
                  expires_at TEXT NOT NULL,
                  attempts INTEGER NOT NULL DEFAULT 0,
                  consumed_at TEXT,
                  created_at TEXT NOT NULL
                );
                CREATE INDEX idx_codes_phone ON verification_codes(phone, purpose, id);
                CREATE TABLE questions (id TEXT PRIMARY KEY, grade INTEGER NOT NULL, subject TEXT NOT NULL, topic TEXT NOT NULL,
                  kind TEXT NOT NULL DEFAULT 'single', prompt TEXT NOT NULL, choices_json TEXT NOT NULL, answer TEXT NOT NULL,
                  explanation TEXT NOT NULL, study_note TEXT NOT NULL, template TEXT, variant INTEGER,
                  source TEXT NOT NULL DEFAULT 'original_draft', content_hash TEXT NOT NULL,
                  review_status TEXT NOT NULL DEFAULT 'pending', review_note TEXT NOT NULL DEFAULT '', reviewed_at TEXT,
                  published INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                INSERT INTO users (id, username, username_key, phone, password_hash, role, created_at, updated_at) VALUES
                  (1, '管理员8888', '管理员8888', '13900008888', 'pbkdf2_sha256$1$aa$bb', 'admin', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'),
                  (2, '小橘123456', '小橘123456', '13800008888', NULL, 'student', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00');
                INSERT INTO sessions (token_hash, user_id, created_at, expires_at, last_seen_at) VALUES
                  ('hash-admin', 1, '2026-01-01T00:00:00+00:00', '2999-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00');
                INSERT INTO verification_codes (phone, purpose, code, expires_at, created_at) VALUES
                  ('13800008888', 'student_login', '123456', '2026-01-01T00:05:00+00:00', '2026-01-01T00:00:00+00:00');
                """
            )
            con.commit()
        finally:
            con.close()
        original_db = config.DB_PATH
        try:
            config.DB_PATH = legacy_path
            init_db()
            init_db()  # 幂等：重复启动不会破坏数据
            conn = connect()
            try:
                tcols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
                self.assertTrue({"wechat_openid", "wechat_unionid", "avatar_url"} <= tcols)
                self.assertEqual(conn.execute("PRAGMA table_info(users)").fetchall()[3]["notnull"], 0)  # phone 可空
                rows = [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY id").fetchall()]
                self.assertEqual([(r["id"], r["username"], r["role"], r["phone"], r["password_hash"], r["wechat_openid"]) for r in rows], [
                    (1, "管理员8888", "admin", "13900008888", "pbkdf2_sha256$1$aa$bb", None),
                    (2, "小橘123456", "student", "13800008888", None, None),
                ])
                # 旧会话完整保留（重建 users 表时不能被外键级联删除）
                self.assertEqual([dict(r)["token_hash"] for r in conn.execute("SELECT token_hash FROM sessions").fetchall()], ["hash-admin"])
                names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}
                self.assertNotIn("verification_codes", names)
                self.assertTrue({"wechat_states", "wechat_tickets", "users", "sessions"} <= names)
                # 自增序列延续旧表最大 id
                new_id = conn.execute(
                    "INSERT INTO users (username, username_key, phone, password_hash, role, wechat_openid, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                    ("新微信用户", "新微信用户", None, None, "student", "o_new_openid", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
                ).lastrowid
                self.assertEqual(new_id, 3)
            finally:
                conn.close()
        finally:
            config.DB_PATH = original_db

    # ---------------------------------------------------------------- 首页汇总 /api/overview（只读）

    def test_23_overview(self):
        # 未登录 401；管理员 token 403（只接受学生账号）
        self.assertEqual(self.client.get("/api/overview").status_code, 401)
        self.assertEqual(self.client.get("/api/overview", headers=bearer("wrong-token")).status_code, 401)
        self.assertEqual(self.client.get("/api/overview", headers=self.admin_headers).status_code, 403)

        def overview(headers):
            r = self.client.get("/api/overview", headers=headers)
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()

        # 初始：还没有上架题 → 各区块为 0 / 空
        ov = overview(self.s1)
        self.assertEqual(ov["today"], {"attempts": 0, "correct": 0, "goal": 15})
        self.assertEqual(ov["streakDays"], 0)
        self.assertEqual(ov["totals"], {"attempts": 0, "correct": 0, "accuracy": 0.0})
        self.assertEqual((ov["mistakeCount"], ov["favoriteCount"]), (0, 0))
        self.assertEqual(ov["subjects"], [])
        self.assertEqual(ov["recent"], [])

        # 上架七年级数学、八年级数学整组（各 60 题）；语文等仍未上架
        r = self.client.post("/api/admin/batch", json={"action": "approve_publish", "scope": {"grade": 7, "subject": "数学"}}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        n7 = r.json()["affected"]
        r = self.client.post("/api/admin/batch", json={"action": "approve_publish", "scope": {"grade": 8, "subject": "数学"}}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        n8 = r.json()["affected"]
        self.assertEqual((n7, n8), (60, 60))
        # 只列已上架数 > 0 的年级+学科
        ov = overview(self.s1)
        self.assertEqual(ov["subjects"], [
            {"grade": 7, "subject": "数学", "total": 60, "attempted": 0},
            {"grade": 8, "subject": "数学", "total": 60, "attempted": 0},
        ])
        self.assertEqual(ov["today"], {"attempts": 0, "correct": 0, "goal": 15})
        self.assertEqual(ov["streakDays"], 0)

        def live(grade, subject):
            r = self.client.get("/api/questions", params={"grade": grade, "subject": subject}, headers=self.s1)
            return r.json()["items"]

        answers = {q["id"]: q["answer"] for q in BANK}
        q7 = live(7, "数学")
        q8 = live(8, "数学")
        self.assertEqual((len(q7), len(q8)), (60, 60))

        def answer(headers, q, correct, cid):
            opt = answers[q["id"]] if correct else str((int(answers[q["id"]]) + 1) % 4)
            r = self.client.post("/api/attempts", json={"questionId": q["id"], "optionId": opt, "contentVersion": q["contentVersion"], "clientAttemptId": cid}, headers=headers)
            self.assertEqual(r.status_code, 200, r.text)

        a, b, c = q7[0], q7[1], q8[0]
        answer(self.s1, a, False, "ov-s1-0001")
        answer(self.s1, b, True, "ov-s1-0002")
        self.assertEqual(self.client.put(f"/api/favorites/{b['id']}", headers=self.s1).status_code, 200)
        answer(self.s2, c, True, "ov-s2-0001")

        o1 = overview(self.s1)
        self.assertEqual(o1["today"], {"attempts": 2, "correct": 1, "goal": 15})
        self.assertEqual(o1["streakDays"], 1)
        self.assertEqual(o1["totals"], {"attempts": 2, "correct": 1, "accuracy": 0.5})
        self.assertEqual((o1["mistakeCount"], o1["favoriteCount"]), (1, 1))
        self.assertEqual(o1["subjects"], [
            {"grade": 7, "subject": "数学", "total": 60, "attempted": 2},
            {"grade": 8, "subject": "数学", "total": 60, "attempted": 0},
        ])
        # recent：最近 5 条、时间倒序、字段齐全（含 grade/subject/topic/isCorrect/createdAt）
        self.assertEqual([x["questionId"] for x in o1["recent"]], [b["id"], a["id"]])
        self.assertEqual(set(o1["recent"][0]), {"questionId", "grade", "subject", "topic", "isCorrect", "createdAt"})
        self.assertEqual((o1["recent"][0]["grade"], o1["recent"][0]["subject"], o1["recent"][0]["topic"]), (7, "数学", b["topic"]))
        self.assertEqual([o1["recent"][0]["isCorrect"], o1["recent"][1]["isCorrect"]], [True, False])
        self.assertTrue(o1["recent"][0]["createdAt"])

        # 换另一个学生：互不影响
        o2 = overview(self.s2)
        self.assertEqual(o2["today"], {"attempts": 1, "correct": 1, "goal": 15})
        self.assertEqual(o2["streakDays"], 1)
        self.assertEqual(o2["totals"], {"attempts": 1, "correct": 1, "accuracy": 1.0})
        self.assertEqual((o2["mistakeCount"], o2["favoriteCount"]), (0, 0))
        self.assertEqual(o2["subjects"], [
            {"grade": 7, "subject": "数学", "total": 60, "attempted": 0},
            {"grade": 8, "subject": "数学", "total": 60, "attempted": 1},
        ])
        self.assertEqual([x["questionId"] for x in o2["recent"]], [c["id"]])

        # 只统计当前已上架的题：b 下架后，已练数 / 收藏数减少；recent 仍返回该题（含年级学科知识点），今日与累计答题数不变
        r = self.client.post(f"/api/admin/questions/{b['id']}/publish", json={"published": False}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        o1 = overview(self.s1)
        self.assertEqual(o1["subjects"][0], {"grade": 7, "subject": "数学", "total": 59, "attempted": 1})
        self.assertEqual(o1["favoriteCount"], 0)
        self.assertEqual(o1["mistakeCount"], 1)
        self.assertEqual(o1["today"], {"attempts": 2, "correct": 1, "goal": 15})
        self.assertEqual([x["questionId"] for x in o1["recent"]], [b["id"], a["id"]])
        self.assertEqual(o1["recent"][0]["topic"], b["topic"])

        # 再答 7 题：最近只保留 5 条，今日 / 累计 / 已练数同步增加
        for i, q in enumerate(q7[2:9]):
            answer(self.s1, q, True, f"ov-s1-01{i:02d}")
        o1 = overview(self.s1)
        self.assertEqual(len(o1["recent"]), 5)
        self.assertEqual(o1["today"], {"attempts": 9, "correct": 8, "goal": 15})
        self.assertEqual(o1["totals"], {"attempts": 9, "correct": 8, "accuracy": round(8 / 9, 4)})
        self.assertEqual(o1["subjects"][0], {"grade": 7, "subject": "数学", "total": 59, "attempted": 8})
        self.assertTrue(all(x["questionId"] != a["id"] for x in o1["recent"]))

        # 连续学习天数：今天没练时从昨天往前数；中间断开的日子不算
        sid = str(self.s1_login["user"]["id"])
        self.db_exec("UPDATE attempts SET created_at = datetime('now', '-1 day') WHERE student_id = ?", (sid,))
        o1 = overview(self.s1)
        self.assertEqual(o1["today"], {"attempts": 0, "correct": 0, "goal": 15})
        self.assertEqual(o1["streakDays"], 1)
        self.assertEqual(o1["totals"]["attempts"], 9)

        def backdate(offset_days: int, cid: str, qid: str):
            self.db_exec(
                "INSERT INTO attempts (student_id, question_id, content_hash, presented_ids, chosen_id, is_correct, client_attempt_id, created_at) "
                f"SELECT ?, id, content_hash, '[]', answer, 1, ?, datetime('now', '-{offset_days} day') FROM questions WHERE id = ?",
                (sid, cid, qid),
            )

        backdate(2, "ov-back-0001", a["id"])
        self.assertEqual(overview(self.s1)["streakDays"], 2)
        backdate(4, "ov-back-0002", a["id"])  # 昨天、前天有记录，4 天前有记录但中间断了
        self.assertEqual(overview(self.s1)["streakDays"], 2)
        backdate(0, "ov-back-0003", a["id"])  # 今天也练了 → 今天 + 昨天 + 前天 = 3 天
        o1 = overview(self.s1)
        self.assertEqual(o1["streakDays"], 3)
        self.assertEqual(o1["today"], {"attempts": 1, "correct": 1, "goal": 15})



class P0HomePrefsSessionTests(unittest.TestCase):
    """P0 新接口：学科统计口径（去重）、学习偏好、练习会话（冻结题序 / 提交幂等 / 结果统计）、增量迁移。"""

    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(app)
        cls.client = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def setUp(self):
        for suffix in ("", "-wal", "-shm"):
            path = Path(os.environ["XIAOJU_DB"] + suffix)
            if path.exists():
                path.unlink()
        init_db()
        core.import_bank(copy.deepcopy(BANK), copy.deepcopy(NOTES))
        r = self.client.post("/api/auth/admin/setup", json={"username": ADMIN_USERNAME, "password": ADMIN_PW, "phone": ADMIN_PHONE})
        self.assertEqual(r.status_code, 200, r.text)
        self.admin = bearer(r.json()["token"])
        self.s1_login = self.login("wx_p0_student_01")
        self.s2_login = self.login("wx_p0_student_02")
        self.s1 = bearer(self.s1_login["token"])
        self.s2 = bearer(self.s2_login["token"])

    # ---------------------------------------------------------------- helpers
    def login(self, wxid: str) -> dict:
        state = self.client.post("/api/auth/wechat/authorize").json()["state"]
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": wxid})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def publish_all(self):
        r = self.client.post("/api/admin/batch", json={"action": "approve_publish", "scope": {"all": True}}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["affected"], 348)

    def scalar(self, sql: str, args: tuple = ()):
        conn = connect()
        try:
            return conn.execute(sql, args).fetchone()[0]
        finally:
            conn.close()

    def create_session(self, headers, **kw):
        body = {"grade": 7, "subject": "数学", "topics": [], "count": 5, "order": "order"}
        body.update(kw)
        return self.client.post("/api/practice/sessions", json=body, headers=headers)

    def answer_for(self, question: dict, correct: bool = True) -> str:
        """按 seed 里的标准答案（选项 id）选正确 / 错误选项；与选项展示顺序无关。"""
        raw = next(x for x in BANK if x["id"] == question["id"])
        if correct:
            return raw["answer"]
        return next(c["id"] for c in question["choices"] if c["id"] != raw["answer"])

    def submit(self, headers, sid: str, seq: int, option_id: str, client_attempt_id: str | None = None, content_version: str | None = None):
        body: dict = {"seq": seq, "optionId": option_id}
        if client_attempt_id:
            body["clientAttemptId"] = client_attempt_id
        if content_version:
            body["contentVersion"] = content_version
        return self.client.post(f"/api/practice/sessions/{sid}/answers", json=body, headers=headers)

    # ---------------------------------------------------------------- 学科统计口径
    def test_p0_catalog_stats_deduplicated_and_dynamic(self):
        self.publish_all()
        r = self.client.get("/api/home", headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        home = r.json()
        cat = home["catalog"]
        # 去重后的学科数 = 9（不是各年级 7+8+7=22）；题量 348
        self.assertEqual(cat["subjectCount"], 9)
        self.assertEqual(cat["totalPublished"], 348)
        self.assertEqual(
            [(g["grade"], g["subjectCount"], g["questionCount"]) for g in cat["grades"]],
            [(7, 7, 78), (8, 8, 118), (9, 7, 152)],
        )
        for g in cat["grades"]:
            self.assertEqual(sum(s["count"] for s in g["subjects"]), g["questionCount"])
            self.assertEqual(len(g["subjects"]), g["subjectCount"])
        # /api/meta 原有结构保持不变（22 是年级×学科组合数）
        meta = self.client.get("/api/meta").json()
        self.assertEqual(meta["totalPublished"], 348)
        self.assertEqual(sorted(meta.keys()), ["grades", "totalPublished"])
        self.assertEqual(sum(len(g["subjects"]) for g in meta["grades"]), 22)
        # 动态统计：下架八年级数学 60 题后，八年级变成 7 科 58 题；数学在七/九年级仍有 → 去重学科数仍为 9
        r = self.client.post("/api/admin/batch", json={"action": "unpublish", "scope": {"grade": 8, "subject": "数学"}}, headers=self.admin)
        self.assertEqual(r.json()["affected"], 60)
        cat = self.client.get("/api/home", headers=self.s1).json()["catalog"]
        self.assertEqual(cat["subjectCount"], 9)
        self.assertEqual(cat["totalPublished"], 288)
        self.assertEqual(
            [(g["grade"], g["subjectCount"], g["questionCount"]) for g in cat["grades"]],
            [(7, 7, 78), (8, 7, 58), (9, 7, 152)],
        )

    # ---------------------------------------------------------------- 学习偏好
    def test_p0_prefs_onboarding_save_and_validation(self):
        self.publish_all()
        self.assertEqual(self.client.get("/api/prefs").status_code, 401)
        self.assertEqual(self.client.get("/api/home").status_code, 401)
        self.assertEqual(self.client.get("/api/prefs", headers=self.admin).status_code, 403)
        self.assertEqual(self.client.get("/api/home", headers=self.admin).status_code, 403)

        p = self.client.get("/api/prefs", headers=self.s1).json()
        self.assertEqual((p["set"], p["step"], p["needsOnboarding"], p["hasRecords"]), (False, "onboarding", True, False))
        self.assertIsNone(p["grade"])
        self.assertEqual(p["suggested"], {"grade": 7, "subject": "数学"})

        # 新账号首页：需要首次设置，不显示建议练习；读接口不创建偏好 / 会话 / 答题记录
        home = self.client.get("/api/home", headers=self.s1).json()
        self.assertTrue(home["needsOnboarding"])
        self.assertIsNone(home["prefs"])
        self.assertIsNone(home["activeSession"])
        self.assertIsNone(home["suggestion"])
        self.assertFalse(home["hasRecords"])
        self.assertEqual(home["overview"]["totals"]["attempts"], 0)
        self.assertEqual(home["notesTotal"], 78)
        for _ in range(3):
            self.client.get("/api/home", headers=self.s1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM student_prefs"), 0)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM practice_sessions"), 0)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 0)

        # 校验：该年级没有该学科（七年级无物理）/ 非法年级 / 空学科
        self.assertEqual(self.client.put("/api/prefs", json={"grade": 7, "subject": "物理"}, headers=self.s1).status_code, 422)
        self.assertEqual(self.client.put("/api/prefs", json={"grade": 10, "subject": "数学"}, headers=self.s1).status_code, 422)
        self.assertEqual(self.client.put("/api/prefs", json={"grade": 7, "subject": ""}, headers=self.s1).status_code, 422)
        self.assertEqual(self.client.put("/api/prefs", json={"grade": 7, "subject": "数学"}).status_code, 401)
        self.assertEqual(self.client.put("/api/prefs", json={"grade": 7, "subject": "数学"}, headers=self.admin).status_code, 403)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM student_prefs"), 0)

        r = self.client.put("/api/prefs", json={"grade": 8, "subject": "数学"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        saved = r.json()
        self.assertEqual((saved["set"], saved["grade"], saved["subject"]), (True, 8, "数学"))
        p = self.client.get("/api/prefs", headers=self.s1).json()
        self.assertEqual((p["set"], p["step"], p["needsOnboarding"], p["grade"], p["subject"]), (True, "saved", False, 8, "数学"))

        home = self.client.get("/api/home", headers=self.s1).json()
        self.assertFalse(home["needsOnboarding"])
        self.assertEqual((home["prefs"]["grade"], home["prefs"]["subject"], home["prefs"]["source"]), (8, "数学", "saved"))
        sg = home["suggestion"]
        self.assertEqual((sg["grade"], sg["subject"], sg["available"], sg["count"], sg["topicCount"]), (8, "数学", 60, 5, 6))
        self.assertEqual(sg["note"]["topic"], "一次函数")  # 同科速记来自 notes 表（真实数据，按 count 倒序、topic 正序取第一条）
        self.assertTrue(sg["note"]["note"])

        # 修改偏好：仍是同一行；不影响另一名学生
        r = self.client.put("/api/prefs", json={"grade": 7, "subject": "语文"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM student_prefs"), 1)
        p = self.client.get("/api/prefs", headers=self.s1).json()
        self.assertEqual((p["grade"], p["subject"]), (7, "语文"))
        self.assertTrue(self.client.get("/api/prefs", headers=self.s2).json()["needsOnboarding"])

        # 该学科全部下架后：已保存的偏好不再生效；无记录账号仍需重新设置
        self.client.post("/api/admin/batch", json={"action": "unpublish", "scope": {"grade": 7, "subject": "语文"}}, headers=self.admin)
        p = self.client.get("/api/prefs", headers=self.s1).json()
        self.assertEqual((p["set"], p["needsOnboarding"]), (False, True))
        self.assertEqual((p["saved"]["grade"], p["saved"]["subject"]), (7, "语文"))

    def test_p0_existing_account_without_prefs_keeps_last_subject(self):
        self.publish_all()
        q = self.client.get("/api/questions", params={"grade": 8, "subject": "数学"}, headers=self.s1).json()["items"][0]
        r = self.client.post(
            "/api/attempts",
            json={"questionId": q["id"], "optionId": self.answer_for(q, True), "contentVersion": q["contentVersion"], "clientAttemptId": "legacy-0001"},
            headers=self.s1,
        )
        self.assertEqual(r.status_code, 200, r.text)
        p = self.client.get("/api/prefs", headers=self.s1).json()
        self.assertEqual((p["set"], p["step"], p["needsOnboarding"], p["grade"], p["subject"]), (False, "derived", False, 8, "数学"))
        home = self.client.get("/api/home", headers=self.s1).json()
        self.assertFalse(home["needsOnboarding"])
        self.assertEqual((home["prefs"]["grade"], home["prefs"]["subject"], home["prefs"]["source"]), (8, "数学", "derived"))
        self.assertTrue(home["hasRecords"])
        self.assertEqual(home["overview"]["totals"]["attempts"], 1)
        self.assertIsNotNone(home["suggestion"])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM student_prefs"), 0)  # 读接口不偷偷写偏好
        # 从未作答的另一名学生仍需首次设置
        self.assertTrue(self.client.get("/api/prefs", headers=self.s2).json()["needsOnboarding"])
        self.assertTrue(self.client.get("/api/home", headers=self.s2).json()["needsOnboarding"])

    # ---------------------------------------------------------------- 练习会话
    def test_p0_session_create_validation(self):
        # 题库尚未上架：不能创建会话，也不产生任何记录
        r = self.create_session(self.s1)
        self.assertEqual(r.status_code, 422, r.text)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM practice_sessions"), 0)
        self.publish_all()
        # 权限：管理员 token 不能当学生用；未登录 401
        self.assertEqual(self.create_session(self.admin).status_code, 403)
        self.assertEqual(self.client.get("/api/practice/sessions/active").status_code, 401)
        self.assertEqual(self.client.post("/api/practice/sessions", json={"grade": 7, "subject": "数学", "count": 5}).status_code, 401)
        # 校验：超出可用题量 / 知识点不属于该学科 / 该年级没有该学科 / 非法顺序 / 题量 0
        r = self.create_session(self.s1, count=61)
        self.assertEqual(r.status_code, 422, r.text)
        self.assertIn("60", r.json()["detail"])
        r = self.create_session(self.s1, topics=["有理数加法", "不存在的知识点"])
        self.assertEqual(r.status_code, 422, r.text)
        r = self.create_session(self.s1, grade=7, subject="物理")
        self.assertEqual(r.status_code, 422, r.text)
        r = self.create_session(self.s1, order="weird")
        self.assertEqual(r.status_code, 422, r.text)
        r = self.create_session(self.s1, count=0)
        self.assertEqual(r.status_code, 422, r.text)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM practice_sessions"), 0)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM practice_session_items"), 0)
        # 只取该知识点 10 题时最多 10 题；不重复抽题
        r = self.create_session(self.s1, topics=["有理数加法"], count=10, order="random")
        self.assertEqual(r.status_code, 200, r.text)
        s = r.json()
        self.assertEqual((s["total"], s["topics"], s["order"]), (10, ["有理数加法"], "random"))
        self.assertEqual(len({q["id"] for q in s["questions"]}), 10)
        self.assertTrue(all(q["topic"] == "有理数加法" for q in s["questions"]))
        r = self.create_session(self.s1, topics=["有理数加法"], count=11)
        self.assertEqual(r.status_code, 422, r.text)
        # 题量 = 可用上限 60 合法（替换掉刚才的未完成会话）
        r = self.create_session(self.s1, count=60, order="order")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["total"], 60)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM practice_sessions WHERE status = 'active'"), 1)

    def test_p0_session_frozen_order_submit_idempotent_and_result(self):
        self.publish_all()
        allq = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s1).json()["items"]
        r = self.create_session(self.s1, count=5, order="order")
        self.assertEqual(r.status_code, 200, r.text)
        sess = r.json()
        sid = sess["id"]
        self.assertEqual((sess["status"], sess["total"], sess["answered"], sess["remaining"], sess["currentSeq"]), ("active", 5, 0, 5, 1))
        # 按顺序 = 与 /api/questions 稳定顺序前 5 题一致；序号 1..5
        self.assertEqual([q["id"] for q in sess["questions"]], [q["id"] for q in allq[:5]])
        self.assertEqual([q["seq"] for q in sess["questions"]], [1, 2, 3, 4, 5])
        for q in sess["questions"]:
            for secret in ("answer", "explanation", "studyNote"):
                self.assertNotIn(secret, q)
        # 题序冻结：第 4 题下架后，会话仍是原来的 5 题与顺序，只把该题标记为不可用
        q4 = sess["questions"][3]
        self.client.post(f"/api/admin/questions/{q4['id']}/publish", json={"published": False}, headers=self.admin)
        again = self.client.get(f"/api/practice/sessions/{sid}", headers=self.s1).json()
        self.assertEqual([q["id"] for q in again["questions"]], [q["id"] for q in allq[:5]])
        self.assertEqual([q["available"] for q in again["questions"]], [True, True, True, False, True])

        # 第 1 题答对（带 clientAttemptId）
        q1, q2, q3, q5 = sess["questions"][0], sess["questions"][1], sess["questions"][2], sess["questions"][4]
        a1 = self.answer_for(q1, True)
        r = self.submit(self.s1, sid, 1, a1, "p0-ans-0001", q1["contentVersion"])
        self.assertEqual(r.status_code, 200, r.text)
        res = r.json()
        self.assertTrue(res["correct"])
        self.assertEqual(res["chosenOptionId"], a1)
        self.assertEqual(res["answerOptionId"], a1)
        self.assertEqual(res["progress"], {"answered": 1, "total": 5, "completed": False})
        self.assertTrue(res["explanation"] and res["studyNote"])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 1)
        self.assertEqual(self.scalar("SELECT session_id FROM attempts WHERE client_attempt_id = 'p0-ans-0001'"), sid)

        # 重复提交同一题：换答案、换提交编号，仍返回首次判分结果，不重复计分、不写错题
        r = self.submit(self.s1, sid, 1, self.answer_for(q1, False), "p0-ans-0002")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["correct"])
        self.assertEqual(r.json()["chosenOptionId"], a1)
        self.assertEqual(r.json()["progress"], {"answered": 1, "total": 5, "completed": False})
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM mistakes"), 0)

        # 同一 clientAttemptId 用在另一题 → 409
        r = self.submit(self.s1, sid, 2, self.answer_for(q2, True), "p0-ans-0001")
        self.assertEqual(r.status_code, 409, r.text)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 1)

        # 第 2 题答错：自动进错题本；重复提交（即使这次选对）不重复记分、不重复累计错误次数
        r = self.submit(self.s1, sid, 2, self.answer_for(q2, False), "p0-ans-0003")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["correct"])
        self.assertEqual(r.json()["progress"], {"answered": 2, "total": 5, "completed": False})
        r = self.submit(self.s1, sid, 2, self.answer_for(q2, True), "p0-ans-0004")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["correct"])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 2)
        self.assertEqual(self.scalar("SELECT wrong_count FROM mistakes WHERE question_id = ?", (q2["id"],)), 1)

        # 第 3 题：版本对不上 → 409 且不记分；正常提交成功
        r = self.submit(self.s1, sid, 3, self.answer_for(q3, True), None, "000000000000")
        self.assertEqual(r.status_code, 409, r.text)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 2)
        r = self.submit(self.s1, sid, 3, self.answer_for(q3, True), "p0-ans-0005", q3["contentVersion"])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["correct"])
        # 不存在的题号 / 下架中的第 4 题 → 409、不记分
        self.assertEqual(self.submit(self.s1, sid, 99, "0").status_code, 404)
        r = self.submit(self.s1, sid, 4, self.answer_for(q4, True))
        self.assertEqual(r.status_code, 409, r.text)
        self.assertIn("下架", r.json()["detail"])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 3)

        # 第 4 题重新上架后可继续作答（内容版本未变）
        self.client.post(f"/api/admin/questions/{q4['id']}/publish", json={"published": True}, headers=self.admin)
        r = self.submit(self.s1, sid, 4, self.answer_for(q4, True), "p0-ans-0006", q4["contentVersion"])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["correct"])
        self.assertFalse(r.json()["progress"]["completed"])

        # 第 5 题：提交后会话完成
        r = self.submit(self.s1, sid, 5, self.answer_for(q5, True), "p0-ans-0007", q5["contentVersion"])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["progress"], {"answered": 5, "total": 5, "completed": True})
        self.assertEqual(self.scalar("SELECT status FROM practice_sessions WHERE id = ?", (sid,)), "completed")
        self.assertIsNotNone(self.scalar("SELECT completed_at FROM practice_sessions WHERE id = ?", (sid,)))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 5)
        # 完成后再提交：仍只返回首次结果，不会多记分
        r = self.submit(self.s1, sid, 5, self.answer_for(q5, False), "p0-ans-0008")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["correct"])
        self.assertTrue(r.json()["progress"]["completed"])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 5)

        # 结果页统计由后端生成
        res = self.client.get(f"/api/practice/sessions/{sid}/result", headers=self.s1).json()
        self.assertEqual((res["status"], res["grade"], res["subject"], res["order"]), ("completed", 7, "数学", "order"))
        self.assertEqual((res["total"], res["answered"], res["unanswered"], res["correct"], res["wrong"]), (5, 5, 0, 4, 1))
        self.assertEqual(res["accuracy"], 0.8)
        self.assertGreaterEqual(res["elapsedSeconds"], 0)
        self.assertTrue(res["completedAt"])
        # 各知识点掌握情况：合计等于总题数 / 已答数 / 答对数 / 错题数
        self.assertEqual(sum(t["total"] for t in res["topicStats"]), 5)
        self.assertEqual(sum(t["answered"] for t in res["topicStats"]), 5)
        self.assertEqual(sum(t["correct"] for t in res["topicStats"]), 4)
        self.assertEqual(sum(t["wrong"] for t in res["topicStats"]), 1)
        self.assertEqual(sum(t["unanswered"] for t in res["topicStats"]), 0)
        self.assertEqual([t["topic"] for t in res["topicStats"]], ["一元一次方程"])
        # 错题列表：只含答错的第 2 题；选项顺序与学生端一致
        self.assertEqual(len(res["wrongItems"]), 1)
        wi = res["wrongItems"][0]
        self.assertEqual((wi["seq"], wi["questionId"]), (2, q2["id"]))
        self.assertEqual(wi["chosenOptionId"], self.answer_for(q2, False))
        self.assertEqual(wi["answerOptionId"], self.answer_for(q2, True))
        self.assertTrue(wi["explanation"] and wi["studyNote"])
        self.assertEqual([c["id"] for c in wi["choices"]], [c["id"] for c in q2["choices"]])

        # 完成后首页：不再显示续练；今日 / 累计 / 错题数据与真实提交一致
        home = self.client.get("/api/home", headers=self.s1).json()
        self.assertIsNone(home["activeSession"])
        self.assertEqual(home["overview"]["today"], {"attempts": 5, "correct": 4, "goal": 15})
        self.assertEqual(home["overview"]["totals"], {"attempts": 5, "correct": 4, "accuracy": 0.8})
        self.assertEqual(home["overview"]["mistakeCount"], 1)
        self.assertIsNone(self.client.get("/api/practice/sessions/active", headers=self.s1).json()["session"])

    def test_p0_session_resume_abandon_permissions_and_mistake_clear(self):
        self.publish_all()
        r = self.create_session(self.s1, count=5, order="order")
        sess = r.json()
        sid = sess["id"]
        self.assertEqual(self.submit(self.s1, sid, 1, self.answer_for(sess["questions"][0], True)).status_code, 200)
        self.assertEqual(self.submit(self.s1, sid, 2, self.answer_for(sess["questions"][1], False)).status_code, 200)

        # 首页只读：显示未完成练习（科目、知识点、已答、剩余、第一道未提交题）；多次读取不新建会话、不写数据
        home = self.client.get("/api/home", headers=self.s1).json()
        a = home["activeSession"]
        self.assertEqual(
            (a["id"], a["grade"], a["subject"], a["total"], a["answered"], a["remaining"], a["currentSeq"]),
            (sid, 7, "数学", 5, 2, 3, 3),
        )
        self.assertEqual(home["overview"]["today"]["attempts"], 2)
        self.client.get("/api/home", headers=self.s1)
        self.client.get("/api/practice/sessions/active", headers=self.s1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM practice_sessions"), 1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 2)

        # 恢复会话：第一道未提交题是 seq 3；前两题标记为已答
        s = self.client.get(f"/api/practice/sessions/{sid}", headers=self.s1).json()
        self.assertEqual((s["status"], s["currentSeq"], s["answered"], s["remaining"]), ("active", 3, 2, 3))
        self.assertEqual([q["answered"] for q in s["questions"]], [True, True, False, False, False])
        # 别的学生 / 管理员 / 未登录：一律拿不到别人的会话
        self.assertEqual(self.client.get(f"/api/practice/sessions/{sid}", headers=self.s2).status_code, 404)
        self.assertEqual(self.submit(self.s2, sid, 3, "0").status_code, 404)
        self.assertEqual(self.client.get(f"/api/practice/sessions/{sid}/result", headers=self.s2).status_code, 404)
        self.assertEqual(self.client.post(f"/api/practice/sessions/{sid}/abandon", headers=self.s2).status_code, 404)
        self.assertEqual(self.client.get(f"/api/practice/sessions/{sid}", headers=self.admin).status_code, 403)
        self.assertEqual(self.client.get(f"/api/practice/sessions/{sid}").status_code, 401)
        self.assertIsNone(self.client.get("/api/home", headers=self.s2).json()["activeSession"])
        self.assertEqual(self.client.get("/api/practice/sessions/active", headers=self.s2).json(), {"session": None})

        # 第 4 题临时下架：提交 → 409，不记分、不改变进度；重新上架后可继续
        q4 = sess["questions"][3]
        self.client.post(f"/api/admin/questions/{q4['id']}/publish", json={"published": False}, headers=self.admin)
        r = self.submit(self.s1, sid, 4, self.answer_for(q4, True))
        self.assertEqual(r.status_code, 409, r.text)
        self.assertIn("下架", r.json()["detail"])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 2)
        self.assertEqual(self.client.get(f"/api/practice/sessions/{sid}", headers=self.s1).json()["currentSeq"], 3)
        self.client.post(f"/api/admin/questions/{q4['id']}/publish", json={"published": True}, headers=self.admin)
        self.assertEqual(self.submit(self.s1, sid, 4, self.answer_for(q4, True)).status_code, 200)

        # 进行中的结果页也会给出当前真实统计（已答 3 / 未答 2 / 对 2 / 错 1）
        res = self.client.get(f"/api/practice/sessions/{sid}/result", headers=self.s1).json()
        self.assertEqual((res["status"], res["total"], res["answered"], res["unanswered"], res["correct"], res["wrong"]), ("active", 5, 3, 2, 2, 1))
        self.assertEqual(len(res["wrongItems"]), 1)

        # 带着未完成会话又点「开始练习」：旧会话标记为 abandoned（已答记录保留），新会话成为当前续练
        r2 = self.create_session(self.s1, count=1, order="order", topics=[sess["questions"][1]["topic"]])
        self.assertEqual(r2.status_code, 200, r2.text)
        sid2 = r2.json()["id"]
        self.assertEqual(self.client.get(f"/api/practice/sessions/{sid}", headers=self.s1).json()["status"], "abandoned")
        # 已放弃会话的未答题不能再提交
        r = self.submit(self.s1, sid, 5, self.answer_for(sess["questions"][4], True))
        self.assertEqual(r.status_code, 409, r.text)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM attempts"), 3)
        self.assertEqual(self.client.get("/api/home", headers=self.s1).json()["activeSession"]["id"], sid2)

        # 放弃当前会话（幂等）；之后首页不再显示续练
        r = self.client.post(f"/api/practice/sessions/{sid2}/abandon", headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "abandoned")
        self.assertEqual(self.client.post(f"/api/practice/sessions/{sid2}/abandon", headers=self.s1).json()["status"], "abandoned")
        self.assertIsNone(self.client.get("/api/home", headers=self.s1).json()["activeSession"])

        # 错题重练：新会话里再次答对之前答错的题 → 自动移出错题本
        wrong_qid = sess["questions"][1]["id"]
        wrong_topic = sess["questions"][1]["topic"]
        r3 = self.create_session(self.s1, count=10, order="order", topics=[wrong_topic])
        s3 = r3.json()
        self.assertEqual(s3["total"], 10)
        item = next(q for q in s3["questions"] if q["id"] == wrong_qid)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM mistakes"), 1)
        r = self.submit(self.s1, s3["id"], item["seq"], self.answer_for(item, True), None, item["contentVersion"])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["correct"])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM mistakes"), 0)

        # 多知识点掌握情况：跨两个知识点的 11 题会话，只答第 1 题（第一个知识点）和第 11 题（第二个知识点）
        allq = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s1).json()["items"]
        first_topic = allq[0]["topic"]
        second_topic = next(q["topic"] for q in allq if q["topic"] != first_topic)
        r4 = self.create_session(self.s1, count=11, order="order", topics=[first_topic, second_topic])
        s4 = r4.json()
        self.assertEqual((s4["topics"], s4["total"], s4["questions"][10]["topic"]), ([first_topic, second_topic], 11, second_topic))
        self.assertEqual(self.submit(self.s1, s4["id"], 1, self.answer_for(s4["questions"][0], True)).status_code, 200)
        self.assertEqual(self.submit(self.s1, s4["id"], 11, self.answer_for(s4["questions"][10], False)).status_code, 200)
        res = self.client.get(f"/api/practice/sessions/{s4['id']}/result", headers=self.s1).json()
        self.assertEqual((res["status"], res["total"], res["answered"], res["unanswered"], res["correct"], res["wrong"]), ("active", 11, 2, 9, 1, 1))
        stats = {t["topic"]: t for t in res["topicStats"]}
        self.assertEqual(set(stats), {first_topic, second_topic})
        self.assertEqual((stats[first_topic]["total"], stats[first_topic]["answered"], stats[first_topic]["correct"], stats[first_topic]["wrong"], stats[first_topic]["unanswered"]), (10, 1, 1, 0, 9))
        self.assertEqual((stats[second_topic]["total"], stats[second_topic]["answered"], stats[second_topic]["correct"], stats[second_topic]["wrong"], stats[second_topic]["unanswered"]), (1, 1, 0, 1, 0))

    # ---------------------------------------------------------------- 增量迁移
    def test_p0_incremental_migration_on_legacy_db_is_idempotent(self):
        legacy = Path(tempfile.mkdtemp(prefix="xiaoju_legacy_")) / "legacy.db"
        raw = sqlite3.connect(legacy)
        raw.executescript(
            """
            CREATE TABLE attempts (
              id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT NOT NULL, question_id TEXT NOT NULL,
              content_hash TEXT NOT NULL, presented_ids TEXT NOT NULL, chosen_id TEXT NOT NULL,
              is_correct INTEGER NOT NULL, client_attempt_id TEXT, created_at TEXT NOT NULL
            );
            CREATE TABLE users (
              id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, username_key TEXT NOT NULL UNIQUE,
              phone TEXT UNIQUE, password_hash TEXT, role TEXT NOT NULL DEFAULT 'student',
              wechat_openid TEXT UNIQUE, wechat_unionid TEXT, avatar_url TEXT,
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            INSERT INTO attempts (student_id, question_id, content_hash, presented_ids, chosen_id, is_correct, client_attempt_id, created_at)
            VALUES ('1', 'q1', 'h', '[]', '0', 1, 'legacy-1', '2026-01-01T00:00:00+00:00');
            INSERT INTO users (username, username_key, role, created_at, updated_at)
            VALUES ('旧学生', '旧学生', 'student', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00');
            """
        )
        raw.commit()
        raw.close()
        with mock.patch.object(config, "DB_PATH", legacy):
            init_db()
            init_db()  # 连续执行两次：幂等
            conn = connect()
            try:
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(attempts)").fetchall()}
                self.assertIn("session_id", cols)
                row = conn.execute("SELECT * FROM attempts WHERE client_attempt_id = 'legacy-1'").fetchone()
                self.assertEqual((row["student_id"], row["question_id"], row["chosen_id"], row["session_id"]), ("1", "q1", "0", None))
                tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                for t in ("student_prefs", "practice_sessions", "practice_session_items", "attempts", "users", "questions", "notes", "review_log"):
                    self.assertIn(t, tables)
                indexes = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
                self.assertIn("idx_attempts_session", indexes)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0], 1)
            finally:
                conn.close()

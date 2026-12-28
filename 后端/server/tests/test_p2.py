"""P2 后端接口测试：题库导入 / 知识点 / AI 模型 / 自动审核 / 异常隔离 / 学习分析 / 迁移幂等。

运行：PYTHONUTF8=1 python -m unittest discover -s tests（与 test_api 共用同一临时库环境变量；
单独运行本文件时自动设置独立临时目录）。
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

if "XIAOJU_DB" not in os.environ:
    _TMP = tempfile.mkdtemp(prefix="xiaoju_p2_test_")
    os.environ["XIAOJU_DATA_DIR"] = _TMP
    os.environ["XIAOJU_DB"] = str(Path(_TMP) / "test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app import core  # noqa: E402
from app.db import connect, init_db  # noqa: E402
from app.main import app  # noqa: E402

SEED = Path(__file__).resolve().parent.parent / "seed"
BANK = json.loads((SEED / "bank.json").read_text(encoding="utf-8-sig"))
NOTES = json.loads((SEED / "notes.json").read_text(encoding="utf-8-sig"))

ADMIN_PW = "Admin12345"
WX1 = "wx_p2_student_01"
TPL_ID = next(q["id"] for q in BANK if q.get("template"))
NON_TPL_ID = next(q["id"] for q in BANK if not q.get("template"))
# 每个用例导入一个小子集（含模板题与非模板题），保持测试快速
SUBSET = [q for q in BANK if q.get("template")][:12] + [q for q in BANK if not q.get("template")][:3]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + token}


def _ai_ok_content(option_id: str) -> dict:
    return {
        "choices": [{"message": {"content": json.dumps(
            {"optionId": option_id, "unique": True, "suitable": True, "explanation": "由题意独立计算可得。"}
        )}}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 40},
    }


class P2Tests(unittest.TestCase):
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
        stats = core.import_bank(copy.deepcopy(SUBSET), [])
        self.assertEqual(stats["inserted"], len(SUBSET))
        self.admin = self.setup_admin()
        self.admin_headers = bearer(self.admin["token"])
        self.s1 = bearer(self.mock_login(WX1)["token"])
        # 运行 auto-review 前把来源确认恢复默认（个别用例会改动设置）
        self.set_setting("source_original_confirmed", "1")
        self.set_setting("auto_publish_enabled", "1")
        self.set_setting("auto_review_paused", "0")

    # ---------------------------------------------------------------- helpers
    def setup_admin(self, username: str = "admin02", password: str = ADMIN_PW, phone: str | None = "13900000002") -> dict:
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

    def bank_item(self, qid: str) -> dict:
        return copy.deepcopy(next(q for q in BANK if q["id"] == qid))

    def new_item(self, qid: str) -> dict:
        item = self.bank_item(TPL_ID)
        item["id"] = qid
        return item

    def approve_publish(self, qid: str) -> None:
        r = self.client.post(f"/api/admin/questions/{qid}/review", json={"action": "approve", "note": "ok"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.post(f"/api/admin/questions/{qid}/publish", json={"published": True}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)

    def enable_model(self, daily_limit: int = 50, env: str = "ZHIPU_API_KEY") -> int:
        # 直接启用种子模型（避免与种子 (provider, model_id, purpose) 冲突）
        models = self.client.get("/api/admin/ai/models", headers=self.admin_headers).json()["items"]
        mid = models[0]["id"]
        payload = {
            "provider": models[0]["provider"], "model_id": models[0]["modelId"], "purpose": models[0]["purpose"],
            "base_url": models[0]["baseUrl"], "api_key_env": env, "free_status": "free",
            "license_basis": "测试启用", "daily_limit": daily_limit, "enabled": True,
        }
        r = self.client.put(f"/api/admin/ai/models/{mid}", json=payload, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        return mid

    def run_review(self, scope: dict | None = None, use_ai: bool = False, limit: int = 50, expect: int = 200) -> dict:
        r = self.client.post("/api/admin/auto-review/run", json={"scope": scope or {}, "useAi": use_ai, "limit": limit}, headers=self.admin_headers)
        self.assertEqual(r.status_code, expect, r.text)
        return r.json()

    # ---------------------------------------------------------------- 迁移与回填
    def test_01_migration_backfill_and_idempotent(self):
        self.db_exec("DELETE FROM question_versions")
        init_db()
        init_db()  # 重复启动不重复插入
        questions = self.db_rows("SELECT id, current_version FROM questions")
        versions = self.db_rows("SELECT question_id, version, created_by, change_note FROM question_versions")
        self.assertEqual(len(versions), len(questions))
        self.assertTrue(all(v["version"] == 1 and v["created_by"] == "migration" for v in versions))
        self.assertTrue(all(q["current_version"] == 1 for q in questions))
        settings = {r["key"]: r["value"] for r in self.db_rows("SELECT key, value FROM app_settings")}
        self.assertEqual(settings.get("auto_review_paused"), "0")
        self.assertEqual(settings.get("auto_publish_enabled"), "1")
        self.assertEqual(settings.get("ai_log_retention_days"), "30")
        self.assertEqual(settings.get("source_original_confirmed"), "1")
        models = self.db_rows("SELECT model_id, enabled, api_key_env, purpose FROM ai_models ORDER BY id")
        self.assertEqual([m["model_id"] for m in models], ["glm-4.5-flash", "glm-4.7-flash"])
        self.assertTrue(all(m["enabled"] == 0 and m["api_key_env"] == "ZHIPU_API_KEY" for m in models))
        cols = {r["name"] for r in self.db_rows("PRAGMA table_info(attempts)")}
        self.assertIn("question_version_id", cols)
        qcols = {r["name"] for r in self.db_rows("PRAGMA table_info(questions)")}
        self.assertLessEqual({"current_version", "validation_status", "quarantined"}, qcols)

    # ---------------------------------------------------------------- 题库导入
    def test_02_import_preview_counts_and_items(self):
        tpl_ids = [q["id"] for q in SUBSET if q.get("template")]
        changed = self.bank_item(tpl_ids[1])
        changed["explanation"] = changed["explanation"] + "（更新版）"
        bad = self.new_item("BAD-01")
        bad["choices"] = bad["choices"][:3]
        body = {"bank": [self.bank_item(TPL_ID), changed, bad, self.new_item("NEW-PV-01")]}  # 原样 / 更新 / 非法 / 新增
        r = self.client.post("/api/admin/import/preview", json=body, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["total"], 4)
        self.assertEqual(data["newCount"], 1)
        self.assertEqual(data["unchangedCount"], 1)
        self.assertEqual(data["updateCount"], 1)
        self.assertEqual(data["resetPublishedCount"], 0)
        self.assertEqual(data["invalid"], 1)
        self.assertEqual(data["duplicates"], 0)
        self.assertEqual(data["conflicts"], 0)
        self.assertTrue(data["errors"])
        actions = {it["action"] for it in data["items"]}
        self.assertLessEqual({"new", "unchanged", "update", "invalid"}, actions)
        # 输入内重复 id：相同内容计 duplicates，不同内容计 conflicts
        dup_body = {"bank": [self.new_item("DUP-01"), self.new_item("DUP-01")]}
        dup_body["bank"][1]["prompt"] = dup_body["bank"][1]["prompt"] + "？"
        data2 = self.client.post("/api/admin/import/preview", json=dup_body, headers=self.admin_headers).json()
        self.assertEqual(data2["conflicts"], 1)
        same_body = {"bank": [self.new_item("DUP-02"), self.new_item("DUP-02")]}
        data3 = self.client.post("/api/admin/import/preview", json=same_body, headers=self.admin_headers).json()
        self.assertEqual(data3["duplicates"], 1)

    def test_03_import_commit_new_pending_and_version(self):
        item = self.new_item("NEW-P2-01")
        r = self.client.post("/api/admin/import/commit", json={"bank": [item]}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["inserted"], 1)
        self.assertEqual(data["versionsCreated"], 1)
        row = self.db_rows("SELECT review_status, published, current_version, validation_status FROM questions WHERE id = 'NEW-P2-01'")[0]
        self.assertEqual((row["review_status"], row["published"], row["current_version"]), ("pending", 0, 1))
        versions = self.db_rows("SELECT version, created_by FROM question_versions WHERE question_id = 'NEW-P2-01'")
        self.assertEqual(versions, [{"version": 1, "created_by": self.admin["user"]["username"]}])
        logs = self.db_rows("SELECT action FROM review_log WHERE action = 'import_bank'")
        self.assertTrue(logs)
        # 重复导入同内容 → 跳过
        r2 = self.client.post("/api/admin/import/commit", json={"bank": [item]}, headers=self.admin_headers)
        self.assertEqual(r2.json()["unchanged"], 1)

    def test_04_import_commit_update_resets_published_and_creates_version(self):
        self.approve_publish(TPL_ID)
        changed = self.bank_item(TPL_ID)
        changed["explanation"] = changed["explanation"] + "（内容更新）"
        r = self.client.post("/api/admin/import/commit", json={"bank": [changed]}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["updated"], 1)
        self.assertEqual(data["resetPublished"], 1)
        self.assertEqual(data["versionsCreated"], 1)
        row = self.db_rows("SELECT review_status, published, current_version FROM questions WHERE id = ?", (TPL_ID,))[0]
        self.assertEqual((row["review_status"], row["published"], row["current_version"]), ("pending", 0, 2))
        versions = self.db_rows("SELECT version, change_note FROM question_versions WHERE question_id = ? ORDER BY version", (TPL_ID,))
        self.assertEqual([v["version"] for v in versions], [1, 2])
        self.assertEqual(versions[1]["change_note"], "导入更新内容")
        self.assertTrue(self.db_rows("SELECT id FROM review_log WHERE action = 'auto_reset_on_change' AND question_id = ?", (TPL_ID,)))

    def test_05_import_ignores_published_field(self):
        item = self.new_item("NEW-P2-02")
        item["published"] = 1
        item["review"] = "approved"
        r = self.client.post("/api/admin/import/commit", json={"bank": [item]}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        row = self.db_rows("SELECT review_status, published FROM questions WHERE id = 'NEW-P2-02'")[0]
        self.assertEqual((row["review_status"], row["published"]), ("pending", 0))

    def test_06_import_limits(self):
        big_text = "[" + ",".join(json.dumps(self.bank_item(TPL_ID), ensure_ascii=False) for _ in range(40)) + "]"
        r = self.client.post("/api/admin/import/preview", json={"text": "x" * (2 * 1024 * 1024 + 10)}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 413, r.text)
        r = self.client.post("/api/admin/import/preview", json={"text": big_text}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        many = []
        for i in range(1001):
            item = self.bank_item(TPL_ID)
            item["id"] = f"BULK-{i}"
            many.append(item)
        r = self.client.post("/api/admin/import/preview", json={"bank": many}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 422, r.text)

    # ---------------------------------------------------------------- 知识点与速记
    def test_07_topics_aggregate_and_note_upsert(self):
        r = self.client.get("/api/admin/topics", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertTrue(data["items"])
        first = data["items"][0]
        for key in ("grade", "subject", "topic", "total", "published", "pending", "rejected", "noteCount", "notePreview"):
            self.assertIn(key, first)
        grade = first["grade"]
        subject = first["subject"]
        topic = first["topic"]
        row = next(it for it in data["items"] if it["grade"] == grade and it["subject"] == subject and it["topic"] == topic)
        self.assertEqual(row["total"], row["published"] + row["pending"] + row["rejected"])
        # upsert 新速记
        r = self.client.put("/api/admin/notes", json={"grade": grade, "subject": subject, "topic": topic, "note": "P2 测试速记"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        notes = self.client.get("/api/admin/notes", params={"grade": grade, "subject": subject, "topic": topic}, headers=self.admin_headers).json()["items"]
        self.assertTrue(any(n["note"] == "P2 测试速记" for n in notes))
        # 替换旧速记
        r = self.client.put("/api/admin/notes", json={"grade": grade, "subject": subject, "topic": topic, "note": "P2 修订速记", "previousNote": "P2 测试速记"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        notes = self.client.get("/api/admin/notes", params={"topic": topic}, headers=self.admin_headers).json()["items"]
        texts = [n["note"] for n in notes]
        self.assertIn("P2 修订速记", texts)
        self.assertNotIn("P2 测试速记", texts)
        self.assertTrue(self.db_rows("SELECT id FROM review_log WHERE action = 'note_update'"))
        # 筛选与搜索
        r = self.client.get("/api/admin/topics", params={"q": topic[:2]}, headers=self.admin_headers)
        self.assertTrue(any(it["topic"] == topic for it in r.json()["items"]))

    # ---------------------------------------------------------------- AI 模型管理
    def test_08_ai_models_list_seed_and_key_secrecy(self):
        with mock.patch.dict(os.environ, {"ZHIPU_API_KEY": "super-secret-key-value"}):
            r = self.client.get("/api/admin/ai/models", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["total"], 2)
        first = data["items"][0]
        for key in ("id", "provider", "modelId", "purpose", "baseUrl", "apiKeyEnv", "freeStatus", "dailyLimit", "enabled", "keyConfigured", "todayCalls", "todayErrors", "lastCallAt"):
            self.assertIn(key, first)
        self.assertFalse(first["enabled"])
        self.assertTrue(first["keyConfigured"])
        self.assertNotIn("super-secret-key-value", r.text)
        # 无密钥环境时 keyConfigured=False
        env = {k: v for k, v in os.environ.items() if k != "ZHIPU_API_KEY"}
        with mock.patch.dict(os.environ, env, clear=True):
            r2 = self.client.get("/api/admin/ai/models", headers=self.admin_headers)
        self.assertFalse(r2.json()["items"][0]["keyConfigured"])

    def test_09_ai_model_crud_validation(self):
        payload = {
            "provider": "智谱 AI", "model_id": "glm-4.7-flash", "purpose": "explain",
            "base_url": "https://open.bigmodel.cn/api/paas/v4/chat/completions",
            "api_key_env": "ZHIPU_API_KEY", "free_status": "free", "license_basis": "测试", "daily_limit": 30, "enabled": False,
        }
        r = self.client.post("/api/admin/ai/models", json=payload, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        mid = r.json()["id"]
        # 重复（供应商+模型+用途）→ 409
        r = self.client.post("/api/admin/ai/models", json=payload, headers=self.admin_headers)
        self.assertEqual(r.status_code, 409, r.text)
        # 更新
        payload["daily_limit"] = 80
        r = self.client.put(f"/api/admin/ai/models/{mid}", json=payload, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["dailyLimit"], 80)
        # 校验失败
        for field, value in (("base_url", "http://insecure.example.com"), ("api_key_env", "lower_case"), ("daily_limit", 0), ("daily_limit", 1001), ("purpose", "paid")):
            bad = dict(payload)
            bad[field] = value
            r = self.client.post("/api/admin/ai/models", json=bad, headers=self.admin_headers)
            self.assertEqual(r.status_code, 422, f"{field}={value}: {r.text}")
        # 日志
        self.assertTrue(self.db_rows("SELECT id FROM review_log WHERE action = 'ai_model_save'"))

    def test_10_ai_model_test_unconfigured_and_disabled(self):
        mid = self.enable_model()
        # 未启用模型 → 409（先禁用种子，再建一个启用但未配置密钥的）
        env = {k: v for k, v in os.environ.items() if k != "ZHIPU_API_KEY"}
        with mock.patch.dict(os.environ, env, clear=True):
            r = self.client.post(f"/api/admin/ai/models/{mid}/test", headers=self.admin_headers)
            self.assertEqual(r.status_code, 409, r.text)
            self.assertIn("未配置服务端密钥", r.json()["detail"])
        # 未启用 → 409
        seed_id = self.db_rows("SELECT id FROM ai_models WHERE enabled = 0 ORDER BY id LIMIT 1")[0]["id"]
        r = self.client.post(f"/api/admin/ai/models/{seed_id}/test", headers=self.admin_headers)
        self.assertEqual(r.status_code, 409, r.text)
        self.assertIn("未启用", r.json()["detail"])

    def test_11_ai_model_test_with_mock_http(self):
        mid = self.enable_model()
        with mock.patch.dict(os.environ, {"ZHIPU_API_KEY": "test-key"}), mock.patch.object(core, "_ai_request", return_value=(200, _ai_ok_content("0"), "", "")) as mocked:
            r = self.client.post(f"/api/admin/ai/models/{mid}/test", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["status"], "ok")
        self.assertIn("连接成功", data["message"])
        mocked.assert_called_once()
        logs = self.db_rows("SELECT purpose, status FROM ai_call_logs WHERE model_row_id = ?", (mid,))
        self.assertEqual(logs, [{"purpose": "test", "status": "ok"}])
        verified = self.db_rows("SELECT verified_at FROM ai_models WHERE id = ?", (mid,))[0]["verified_at"]
        self.assertTrue(verified)
        # 429 → rate_limited，不切换模型
        with mock.patch.dict(os.environ, {"ZHIPU_API_KEY": "test-key"}), mock.patch.object(core, "_ai_request", return_value=(429, None, "rate_limited", "HTTP 429：额度用尽")):
            r = self.client.post(f"/api/admin/ai/models/{mid}/test", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["ok"])
        self.assertEqual(r.json()["status"], "rate_limited")
        # 超时 → timeout
        with mock.patch.dict(os.environ, {"ZHIPU_API_KEY": "test-key"}), mock.patch.object(core, "_ai_request", return_value=(None, None, "timeout", "请求超时")):
            r = self.client.post(f"/api/admin/ai/models/{mid}/test", headers=self.admin_headers)
        self.assertEqual(r.json()["status"], "timeout")

    def test_12_ai_calls_list_and_cleanup(self):
        self.db_exec(
            "INSERT INTO ai_call_logs (model_row_id, provider, model_id, purpose, status, created_at, expires_at) VALUES (1,'智谱 AI','glm-4.5-flash','test','ok',?,?)",
            ("2020-01-01T00:00:00+00:00", "2020-01-31T00:00:00+00:00"),
        )
        r = self.client.get("/api/admin/ai/calls", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()["items"]), 1)
        r = self.client.post("/api/admin/ai/calls/cleanup", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["deleted"], 1)
        self.assertEqual(self.db_rows("SELECT COUNT(*) AS c FROM ai_call_logs")[0]["c"], 0)

    # ---------------------------------------------------------------- 规则校验（纯函数）
    def test_13_validate_structure_unique(self):
        q = core._question_content(self._row(TPL_ID))
        self.assertEqual(core.validate_structure(q)["status"], "passed")
        bad = dict(q)
        bad["choices"] = q["choices"][:3]
        self.assertEqual(core.validate_structure(bad)["status"], "failed")
        bad = dict(q)
        bad["prompt"] = "  "
        self.assertEqual(core.validate_structure(bad)["status"], "failed")
        # 数值归一化去重：3 与 3.0、−2 与 -2
        dup = dict(q)
        dup["choices"] = [
            {"id": "0", "text": "3"}, {"id": "1", "text": "3.0"},
            {"id": "2", "text": "5"}, {"id": "3", "text": "7"},
        ]
        dup["answer"] = "2"
        self.assertEqual(core.validate_unique(dup)["status"], "failed")
        dup2 = dict(q)
        dup2["choices"] = [
            {"id": "0", "text": "−2"}, {"id": "1", "text": "-2"},
            {"id": "2", "text": "5"}, {"id": "3", "text": "7"},
        ]
        self.assertEqual(core.validate_unique(dup2)["status"], "failed")
        self.assertEqual(core.validate_unique(q)["status"], "passed")

    def test_14_validate_program_and_explanation_and_source(self):
        q = core._question_content(self._row(TPL_ID))
        program = core.validate_program(q)
        self.assertEqual(program["status"], "passed")
        # 篡改答案 → answer_conflict
        wrong = dict(q)
        wrong["answer"] = next(str(c["id"]) for c in q["choices"] if c["id"] != q["answer"])
        self.assertEqual(core.validate_program(wrong)["status"], "failed")
        # 非模板题 → not_applicable
        nq = core._question_content(self._row(NON_TPL_ID))
        self.assertEqual(core.validate_program(nq)["status"], "not_applicable")
        # 解析校验
        self.assertEqual(core.validate_explanation(q)["status"], "passed")
        ph = dict(q)
        ph["explanation"] = "同上"
        self.assertEqual(core.validate_explanation(ph)["status"], "failed")
        ph["explanation"] = "略"
        self.assertEqual(core.validate_explanation(ph)["status"], "failed")
        long = dict(q)
        long["explanation"] = "长" * 361
        self.assertEqual(core.validate_explanation(long)["status"], "failed")
        # 模板题解析必须含答案数值
        nonum = dict(q)
        nonum["explanation"] = "这道题需要仔细思考才能得出结论，请结合课堂例题理解。"
        self.assertEqual(core.validate_explanation(nonum)["status"], "failed")
        # 来源
        self.assertEqual(core.validate_source(q, True)["status"], "passed")
        self.assertEqual(core.validate_source(q, False)["status"], "needs_manual")

    def _row(self, qid: str):
        conn = connect()
        try:
            return conn.execute("SELECT * FROM questions WHERE id = ?", (qid,)).fetchone()
        finally:
            conn.close()

    # ---------------------------------------------------------------- 自动审核：运行 / 隔离 / 暂停 / 设置
    def test_15_auto_review_summary_and_run_template_publish(self):
        summary = self.client.get("/api/admin/auto-review/summary", headers=self.admin_headers).json()
        self.assertEqual(summary["pending"], len(SUBSET))
        self.assertEqual(summary["quarantined"], 0)
        self.assertFalse(summary["autoReviewPaused"])
        self.assertTrue(summary["autoPublishEnabled"])
        data = self.run_review(scope={"ids": [TPL_ID]})
        self.assertEqual(data["processed"], 1)
        self.assertEqual(data["passed"], 1)
        self.assertEqual(data["published"], 1)
        row = self.db_rows("SELECT review_status, published, validation_status, quarantined FROM questions WHERE id = ?", (TPL_ID,))[0]
        self.assertEqual((row["review_status"], row["published"], row["validation_status"], row["quarantined"]), ("approved", 1, "passed", 0))
        validations = self.db_rows("SELECT verdict, reason_code FROM question_validations WHERE question_id = ?", (TPL_ID,))
        self.assertEqual(validations[0]["verdict"], "passed")
        jobs = self.db_rows("SELECT stage, status FROM review_jobs WHERE question_id = ?", (TPL_ID,))
        self.assertEqual(jobs[0]["stage"], "rules")
        self.assertEqual(jobs[0]["status"], "done")
        self.assertTrue(self.db_rows("SELECT id FROM review_log WHERE action = 'auto_approve_publish' AND question_id = ?", (TPL_ID,)))
        # summary 更新
        summary2 = self.client.get("/api/admin/auto-review/summary", headers=self.admin_headers).json()
        self.assertEqual(summary2["pending"], len(SUBSET) - 1)
        self.assertEqual(summary2["passed"], 1)

    def test_16_run_quarantine_on_answer_conflict(self):
        # 篡改答案制造冲突（程序解 ≠ 标准答案）
        q = core._question_content(self._row(TPL_ID))
        program = core.validate_program(q)
        self.assertEqual(program["status"], "passed")
        wrong_answer = next(c["id"] for c in q["choices"] if c["id"] != q["answer"])
        self.db_exec("UPDATE questions SET answer = ? WHERE id = ?", (wrong_answer, TPL_ID))
        data = self.run_review(scope={"ids": [TPL_ID]})
        self.assertEqual(data["quarantined"], 1)
        self.assertEqual(data["published"], 0)
        row = self.db_rows("SELECT validation_status, quarantined, published FROM questions WHERE id = ?", (TPL_ID,))[0]
        self.assertEqual((row["validation_status"], row["quarantined"], row["published"]), ("quarantined", 1, 0))
        item = self.db_rows("SELECT question_id, reason_code, status FROM quarantine_items")[0]
        self.assertEqual((item["question_id"], item["reason_code"], item["status"]), (TPL_ID, "answer_conflict", "open"))
        # 学生端不可见（未上架）
        r = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s1)
        self.assertNotIn(TPL_ID, [q["id"] for q in r.json()["items"]])

    def test_17_run_non_template_pending_and_pause(self):
        data = self.run_review(scope={"ids": [NON_TPL_ID]}, use_ai=False)
        self.assertEqual(data["pending"], 1)
        row = self.db_rows("SELECT validation_status, published FROM questions WHERE id = ?", (NON_TPL_ID,))[0]
        self.assertEqual((row["validation_status"], row["published"]), ("pending", 0))
        # 暂停后运行 → 409
        r = self.client.post("/api/admin/auto-review/pause", json={"paused": True}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["autoReviewPaused"])
        r = self.client.post("/api/admin/auto-review/run", json={"scope": {}, "useAi": False}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 409, r.text)
        self.assertIn("已暂停", r.json()["detail"])
        # 恢复
        r = self.client.post("/api/admin/auto-review/pause", json={"paused": False}, headers=self.admin_headers)
        self.assertFalse(r.json()["autoReviewPaused"])
        # 自动上架关闭：通过但不发布
        r = self.client.put("/api/admin/auto-review/settings", json={"auto_publish_enabled": False}, headers=self.admin_headers)
        self.assertFalse(r.json()["autoPublishEnabled"])
        data = self.run_review(scope={"ids": [TPL_ID]})
        self.assertEqual(data["passed"], 1)
        self.assertEqual(data["published"], 0)
        row = self.db_rows("SELECT review_status, published, validation_status FROM questions WHERE id = ?", (TPL_ID,))[0]
        self.assertEqual((row["review_status"], row["published"], row["validation_status"]), ("pending", 0, "passed"))
        self.assertTrue(self.db_rows("SELECT id FROM review_log WHERE action = 'settings_update'"))

    def test_18_run_with_ai_mock_match_and_mismatch(self):
        mid = self.enable_model()
        q = core._question_content(self._row(NON_TPL_ID))
        answer = q["answer"]
        with mock.patch.dict(os.environ, {"ZHIPU_API_KEY": "test-key"}), mock.patch.object(core, "_ai_request", return_value=(200, _ai_ok_content(answer), "", "")):
            data = self.run_review(scope={"ids": [NON_TPL_ID]}, use_ai=True)
        self.assertEqual(data["passed"], 1)
        self.assertEqual(data["published"], 1)
        logs = self.db_rows("SELECT purpose, status FROM ai_call_logs WHERE question_id = ?", (NON_TPL_ID,))
        self.assertEqual(logs, [{"purpose": "review", "status": "ok"}])
        job = self.db_rows("SELECT stage, model_row_id FROM review_jobs WHERE question_id = ?", (NON_TPL_ID,))[0]
        self.assertEqual(job["stage"], "ai_review")
        self.assertEqual(job["model_row_id"], mid)
        # AI 选项不一致 → 隔离（answer_conflict），且不暂停
        wrong = "0" if answer != "0" else "1"
        self.db_exec("UPDATE questions SET review_status='pending', published=0, validation_status='' WHERE id = ?", (NON_TPL_ID,))
        with mock.patch.dict(os.environ, {"ZHIPU_API_KEY": "test-key"}), mock.patch.object(core, "_ai_request", return_value=(200, _ai_ok_content(wrong), "", "")):
            data = self.run_review(scope={"ids": [NON_TPL_ID]}, use_ai=True)
        self.assertEqual(data["quarantined"], 1)
        self.assertFalse(data["paused"])
        item = self.db_rows("SELECT reason_code FROM quarantine_items WHERE question_id = ?", (NON_TPL_ID,))[0]
        self.assertEqual(item["reason_code"], "answer_conflict")

    def test_19_run_ai_transport_error_pauses_queue(self):
        self.enable_model()
        with mock.patch.dict(os.environ, {"ZHIPU_API_KEY": "test-key"}), mock.patch.object(core, "_ai_request", return_value=(None, None, "timeout", "请求超时")):
            data = self.run_review(scope={"ids": [NON_TPL_ID]}, use_ai=True)
        self.assertEqual(data["quarantined"], 1)
        self.assertTrue(data["paused"])
        row = self.db_rows("SELECT reason_code FROM question_validations WHERE question_id = ? ORDER BY id DESC LIMIT 1", (NON_TPL_ID,))[0]
        self.assertEqual(row["reason_code"], "ai_unavailable")
        # 队列已暂停：再次运行 → 409
        r = self.client.post("/api/admin/auto-review/run", json={"scope": {}, "useAi": False}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 409, r.text)

    def test_20_run_daily_limit_skips_ai(self):
        mid = self.enable_model(daily_limit=1)
        now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        self.db_exec(
            "INSERT INTO ai_call_logs (model_row_id, provider, model_id, purpose, status, created_at, expires_at) VALUES (?, '智谱 AI', 'glm-4.5-flash', 'review', 'ok', ?, ?)",
            (mid, now, "2027-12-31T00:00:00+00:00"),
        )
        non_tpl = [r["id"] for r in self.db_rows("SELECT id FROM questions WHERE template IS NULL")][:2]
        with mock.patch.dict(os.environ, {"ZHIPU_API_KEY": "test-key"}), mock.patch.object(core, "_ai_request", return_value=(200, _ai_ok_content("0"), "", "")) as mocked:
            data = self.run_review(scope={"ids": non_tpl}, use_ai=True)
        self.assertEqual(data["pending"], 2)
        self.assertEqual(mocked.call_count, 0)  # 限额已用尽，不再发起调用
        skipped = self.db_rows("SELECT status FROM ai_call_logs WHERE status = 'skipped'")
        self.assertEqual(len(skipped), 2)

    # ---------------------------------------------------------------- 自动解析
    def test_21_explain_template_apply_creates_version(self):
        row_before = self.db_rows("SELECT explanation, current_version, published, review_status FROM questions WHERE id = ?", (TPL_ID,))[0]
        r = self.client.post("/api/admin/auto-review/explain", json={"question_id": TPL_ID, "apply": False}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["source"], "template")
        self.assertTrue(data["verified"])
        self.assertFalse(data["applied"])
        self.assertIn("故选", data["explanation"])
        self.assertFalse(self.db_rows("SELECT id FROM question_versions WHERE question_id = ? AND version = 2", (TPL_ID,)))
        # apply → 新版本 + 重置待审 + 下架
        self.approve_publish(TPL_ID)
        r = self.client.post("/api/admin/auto-review/explain", json={"question_id": TPL_ID, "apply": True}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["applied"])
        row = self.db_rows("SELECT explanation, current_version, review_status, published FROM questions WHERE id = ?", (TPL_ID,))[0]
        self.assertEqual(row["current_version"], 2)
        self.assertNotEqual(row["explanation"], row_before["explanation"])
        self.assertEqual((row["review_status"], row["published"]), ("pending", 0))
        versions = self.db_rows("SELECT version, change_note FROM question_versions WHERE question_id = ? ORDER BY version", (TPL_ID,))
        self.assertEqual([v["change_note"] for v in versions], ["导入新增", "模板解析生成"])
        self.assertTrue(self.db_rows("SELECT id FROM review_log WHERE action = 'ai_explain_apply'"))

    def test_22_explain_non_template_requires_model(self):
        r = self.client.post("/api/admin/auto-review/explain", json={"question_id": NON_TPL_ID}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 409, r.text)
        self.assertIn("未配置", r.json()["detail"])
        # 配置模型后走 AI（mock）
        self.enable_model()
        with mock.patch.dict(os.environ, {"ZHIPU_API_KEY": "test-key"}), mock.patch.object(
            core, "_ai_request",
            return_value=(200, {"choices": [{"message": {"content": json.dumps({"explanation": "通过独立计算得出答案。"})}}], "usage": {}}, "", ""),
        ):
            r = self.client.post("/api/admin/auto-review/explain", json={"question_id": NON_TPL_ID, "apply": False}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["source"], "ai")
        self.assertTrue(data["verified"])

    # ---------------------------------------------------------------- 异常隔离
    def _quarantine_one(self, qid: str) -> int:
        original = self.bank_item(qid)
        wrong_answer = next(c["id"] for c in original["choices"] if c["id"] != original["answer"])
        self.db_exec("UPDATE questions SET answer = ? WHERE id = ?", (wrong_answer, qid))
        data = self.run_review(scope={"ids": [qid]})
        self.assertEqual(data["quarantined"], 1)
        return self.db_rows("SELECT id FROM quarantine_items WHERE question_id = ? AND status = 'open' ORDER BY id DESC", (qid,))[0]["id"]

    def test_23_quarantine_list_and_counts(self):
        item_id = self._quarantine_one(TPL_ID)
        r = self.client.get("/api/admin/quarantine", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["counts"]["open"], 1)
        self.assertEqual(data["counts"]["answer_conflict"], 1)
        item = next(it for it in data["items"] if it["id"] == item_id)
        self.assertEqual(item["question"]["id"], TPL_ID)
        self.assertIn("程序解", item["reasonText"])
        self.assertIsNotNone(item["validation"])
        # 状态筛选
        r = self.client.get("/api/admin/quarantine", params={"status": "released"}, headers=self.admin_headers)
        self.assertEqual(r.json()["total"], 0)

    def test_24_quarantine_resolve_paths(self):
        item_id = self._quarantine_one(TPL_ID)
        # approve_publish 必须带备注
        r = self.client.post(f"/api/admin/quarantine/{item_id}/resolve", json={"action": "approve_publish", "note": ""}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 422, r.text)
        # 仅通过（不上架）
        r = self.client.post(f"/api/admin/quarantine/{item_id}/resolve", json={"action": "approve", "note": "人工核对无误"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        row = self.db_rows("SELECT review_status, published, quarantined FROM questions WHERE id = ?", (TPL_ID,))[0]
        self.assertEqual((row["review_status"], row["published"], row["quarantined"]), ("approved", 0, 0))
        item = self.db_rows("SELECT status, resolved_by FROM quarantine_items WHERE id = ?", (item_id,))[0]
        self.assertEqual((item["status"], item["resolved_by"]), ("released", self.admin["user"]["username"]))
        # 重复处理 → 409
        r = self.client.post(f"/api/admin/quarantine/{item_id}/resolve", json={"action": "release"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 409, r.text)
        # 驳回路径（先复位题目再重新制造隔离）
        self.db_exec("UPDATE questions SET review_status='pending', validation_status='' WHERE id = ?", (TPL_ID,))
        item2 = self._quarantine_one(TPL_ID)
        r = self.client.post(f"/api/admin/quarantine/{item2}/resolve", json={"action": "reject", "note": "答案有误"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        row = self.db_rows("SELECT review_status, published FROM questions WHERE id = ?", (TPL_ID,))[0]
        self.assertEqual((row["review_status"], row["published"]), ("rejected", 0))
        # release 路径：移出隔离回待审
        self.db_exec("UPDATE questions SET review_status='pending', validation_status='' WHERE id = ?", (TPL_ID,))
        item3 = self._quarantine_one(TPL_ID)
        r = self.client.post(f"/api/admin/quarantine/{item3}/resolve", json={"action": "release"}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        row = self.db_rows("SELECT review_status, validation_status, quarantined FROM questions WHERE id = ?", (TPL_ID,))[0]
        self.assertEqual((row["review_status"], row["validation_status"], row["quarantined"]), ("pending", "", 0))
        self.assertTrue(self.db_rows("SELECT id FROM review_log WHERE action = 'quarantine_release'"))

    def test_25_quarantine_revalidate_release(self):
        item_id = self._quarantine_one(TPL_ID)
        # 修复答案后重新验证 → 通过并关闭隔离
        q = self.bank_item(TPL_ID)
        self.db_exec("UPDATE questions SET answer = ? WHERE id = ?", (q["answer"], TPL_ID))
        r = self.client.post(f"/api/admin/quarantine/{item_id}/revalidate", json={"useAi": False}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["verdict"], "passed")
        self.assertEqual(data["status"], "released")
        row = self.db_rows("SELECT quarantined, validation_status FROM questions WHERE id = ?", (TPL_ID,))[0]
        self.assertEqual((row["quarantined"], row["validation_status"]), (0, "passed"))
        item = self.db_rows("SELECT status FROM quarantine_items WHERE id = ?", (item_id,))[0]
        self.assertEqual(item["status"], "released")

    # ---------------------------------------------------------------- 学习数据分析与容量
    def test_26_analytics_and_users_and_capacity(self):
        self.run_review(scope={"ids": [TPL_ID]})  # 发布一题
        # 学生答题：1 对 1 错
        q = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s1).json()["items"][0]
        self.client.post("/api/attempts", json={"questionId": q["id"], "optionId": q["choices"][0]["id"], "clientAttemptId": "p2att000001"}, headers=self.s1)
        # 找到错误选项再答一题
        detail = self.client.post("/api/attempts", json={"questionId": q["id"], "optionId": next(c["id"] for c in q["choices"] if c["id"] != q["choices"][0]["id"]), "clientAttemptId": "p2att000002"}, headers=self.s1)
        self.assertEqual(detail.status_code, 200, detail.text)
        r = self.client.get("/api/admin/analytics/overview", params={"days": 14}, headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["today"]["attempts"], 2)
        self.assertEqual(len(data["daily"]), 14)
        self.assertEqual(data["daily"][-1]["date"], data["daily"][-1]["date"])
        self.assertTrue(data["totals"]["attempts"] >= 2)
        self.assertTrue(any(g["attempts"] > 0 for g in data["byGrade"]))
        self.assertTrue(any(s["attempts"] > 0 for s in data["bySubject"]))
        # 错题 Top
        r = self.client.get("/api/admin/analytics/questions", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        items = r.json()["items"]
        self.assertTrue(items)
        self.assertIn("accuracy", items[0])
        # 知识点掌握
        r = self.client.get("/api/admin/analytics/topics", headers=self.admin_headers)
        topics = r.json()["items"]
        self.assertTrue(topics)
        self.assertIn(topics[0]["level"], ("掌握", "巩固", "薄弱"))
        # 学生列表（最小化字段，不含手机号/openid）
        r = self.client.get("/api/admin/users", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        users = r.json()["items"]
        self.assertEqual(len(users), 1)
        u = users[0]
        for key in ("id", "username", "createdAt", "attempts", "accuracy", "lastActiveAt"):
            self.assertIn(key, u)
        self.assertNotIn("phone", u)
        self.assertNotIn("openid", u)
        self.assertEqual(u["attempts"], 2)
        # 容量
        r = self.client.get("/api/admin/capacity", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        cap = r.json()
        self.assertGreater(cap["dbSizeBytes"], 0)
        self.assertEqual(cap["retentionDays"], 30)
        self.assertGreaterEqual(cap["questionVersions"], len(SUBSET))
        # 尝试记录带版本 id
        att = self.db_rows("SELECT question_version_id FROM attempts WHERE student_id = ? LIMIT 1", (str(self._student_id()),))[0]
        self.assertIsNotNone(att["question_version_id"])

    def _student_id(self) -> int:
        return self.db_rows("SELECT id FROM users WHERE role = 'student' LIMIT 1")[0]["id"]

    def test_27_capacity_cleanup_expired_only(self):
        now = datetime.now(timezone.utc)
        expired = (now - timedelta(days=1)).replace(microsecond=0).isoformat()
        future = (now + timedelta(days=1)).replace(microsecond=0).isoformat()
        self.db_exec(
            "INSERT INTO ai_call_logs (purpose, status, created_at, expires_at) VALUES ('test','ok',?,?)",
            ("2020-01-01T00:00:00+00:00", expired),
        )
        self.db_exec(
            "INSERT INTO ai_call_logs (purpose, status, created_at, expires_at) VALUES ('test','ok',?,?)",
            (now.replace(microsecond=0).isoformat(), future),
        )
        r = self.client.post("/api/admin/capacity/cleanup", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["deleted"], 1)
        self.assertEqual(self.db_rows("SELECT COUNT(*) AS c FROM ai_call_logs")[0]["c"], 1)

    # ---------------------------------------------------------------- 权限
    def test_28_new_endpoints_require_admin(self):
        paths = [
            ("get", "/api/admin/topics"), ("get", "/api/admin/notes"), ("put", "/api/admin/notes"),
            ("get", "/api/admin/ai/models"), ("post", "/api/admin/ai/models"), ("put", "/api/admin/ai/models/1"),
            ("post", "/api/admin/ai/models/1/test"), ("get", "/api/admin/ai/calls"), ("post", "/api/admin/ai/calls/cleanup"),
            ("get", "/api/admin/auto-review/summary"), ("post", "/api/admin/auto-review/run"),
            ("post", "/api/admin/auto-review/explain"), ("get", "/api/admin/auto-review/jobs"),
            ("post", "/api/admin/auto-review/pause"), ("put", "/api/admin/auto-review/settings"),
            ("get", "/api/admin/quarantine"), ("post", "/api/admin/quarantine/1/revalidate"), ("post", "/api/admin/quarantine/1/resolve"),
            ("get", "/api/admin/analytics/overview"), ("get", "/api/admin/analytics/questions"), ("get", "/api/admin/analytics/topics"),
            ("get", "/api/admin/users"), ("get", "/api/admin/capacity"), ("post", "/api/admin/capacity/cleanup"),
            ("post", "/api/admin/import/preview"), ("post", "/api/admin/import/commit"),
        ]
        for method, path in paths:
            r_no_token = getattr(self.client, method)(path, **({"json": {}} if method in ("post", "put") else {}))
            self.assertEqual(r_no_token.status_code, 401, f"{method} {path}: {r_no_token.text}")
            r_student = getattr(self.client, method)(path, headers=self.s1, **({"json": {}} if method in ("post", "put") else {}))
            self.assertEqual(r_student.status_code, 403, f"{method} {path}: {r_student.text}")


if __name__ == "__main__":
    unittest.main()

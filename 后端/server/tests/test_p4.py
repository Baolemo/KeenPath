"""P4-A 后端接口测试：册别维度（term/retired）/ 学科收窄 / 首页改版数据 / 成绩单 / 后台册别管理。

运行：PYTHONUTF8=1 python -m unittest discover -s tests（与 test_api / test_p2 / test_p3 / test_p3b 共用同一临时库
环境变量；单独运行本文件时自动设置独立临时目录）。
"""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date
from pathlib import Path

if "XIAOJU_DB" not in os.environ:
    _TMP = tempfile.mkdtemp(prefix="xiaoju_p4a_test_")
    os.environ["XIAOJU_DATA_DIR"] = _TMP
    os.environ["XIAOJU_DB"] = str(Path(_TMP) / "test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app import config, core  # noqa: E402
from app.db import connect, init_db  # noqa: E402
from app.main import app  # noqa: E402

ADMIN_PW = "Admin12345"
WX1 = "wx_p4a_student_01"
WX2 = "wx_p4a_student_02"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + token}


def make_q(qid: str, grade: int, subject: str, topic: str, term: str | None = None) -> dict:
    """构造一条最小合法候选题；term 可选（缺省 = 不带该字段，落库默认 up）。"""
    item = {
        "id": qid, "grade": grade, "subject": subject, "topic": topic, "kind": "single",
        "prompt": f"{qid} 的题干", "choices": [{"id": "0", "text": "甲"}, {"id": "1", "text": "乙"},
                                               {"id": "2", "text": "丙"}, {"id": "3", "text": "丁"}],
        "answer": "0", "explanation": f"{qid} 的解析", "studyNote": f"{qid} 的速记",
    }
    if term is not None:
        item["term"] = term
    return item


class P4ATests(unittest.TestCase):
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
        r = self.client.post("/api/auth/admin/setup", json={"username": "admin05", "password": ADMIN_PW, "phone": "13900000005"})
        self.assertEqual(r.status_code, 200, r.text)
        self.admin = bearer(r.json()["token"])
        self.s1 = bearer(self.mock_login(WX1))
        self.mock_login(WX2)

    # ---------------------------------------------------------------- helpers
    def mock_login(self, wxid: str) -> str:
        state = self.client.post("/api/auth/wechat/authorize").json()["state"]
        r = self.client.post("/api/auth/wechat/mock-login", json={"state": state, "wxid": wxid})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["token"]

    def consent(self, headers: dict[str, str]) -> None:
        r = self.client.post("/api/legal/consent", json={"docTypes": ["terms", "privacy", "minor"]}, headers=headers)
        self.assertEqual(r.status_code, 200, r.text)

    def import_bank(self, items: list[dict]) -> dict:
        r = self.client.post("/api/admin/import/commit", json={"bank": items}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def publish(self, grade: int, subject: str) -> None:
        r = self.client.post("/api/admin/batch", json={"action": "approve_publish", "scope": {"grade": grade, "subject": subject}}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)

    def add_note(self, grade: int, subject: str, topic: str, note: str) -> None:
        r = self.client.put("/api/admin/notes", json={"grade": grade, "subject": subject, "topic": topic, "note": note}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)

    def cols(self, table: str) -> set[str]:
        conn = connect()
        try:
            return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        finally:
            conn.close()

    # ---------------------------------------------------------------- 迁移
    def test_01_migration_columns_and_idempotent(self):
        self.assertIn("term", self.cols("questions"))
        self.assertIn("retired", self.cols("questions"))
        self.assertIn("term", self.cols("student_prefs"))
        self.assertIn("term", self.cols("practice_sessions"))
        # 语数英下线是幂等处置：对已有数据的库重新 init_db 后生效
        self.import_bank([make_q("P4-MATH-01", 7, "数学", "一元一次方程")])
        self.publish(7, "数学")
        conn = connect()
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS c FROM questions WHERE retired = 1").fetchone()["c"], 0)
        finally:
            conn.close()
        init_db()
        init_db()  # 幂等
        conn = connect()
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) AS c FROM questions WHERE retired = 1").fetchone()["c"], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) AS c FROM questions WHERE retired = 0").fetchone()["c"], 0)
        finally:
            conn.close()

    def test_02_expected_subjects_and_default_term(self):
        self.assertEqual(core.expected_subjects(7), ["道德与法治", "历史", "地理", "生物学"])
        self.assertEqual(core.expected_subjects(8), ["道德与法治", "历史", "地理", "生物学", "物理"])
        self.assertEqual(core.expected_subjects(9), ["道德与法治", "历史", "地理", "生物学", "物理", "化学"])
        self.assertEqual(core.default_term(date(2027, 1, 15)), "up")
        self.assertEqual(core.default_term(date(2027, 2, 1)), "down")
        self.assertEqual(core.default_term(date(2027, 7, 20)), "down")
        self.assertEqual(core.default_term(date(2027, 8, 10)), "up")
        self.assertEqual(core.default_term(date(2027, 9, 1)), "up")
        self.assertEqual(core.default_term(date(2027, 12, 3)), "up")

    # ---------------------------------------------------------------- meta / questions
    def test_03_meta_term_filter_and_empty_shape(self):
        self.assertEqual(self.client.get("/api/meta").json(), {"grades": [], "totalPublished": 0})
        self.assertEqual(self.client.get("/api/meta", params={"term": "up"}).json(), {"grades": [], "totalPublished": 0})
        self.import_bank([make_q("P4-D7U1", 7, "道德与法治", "自尊自信", "up"), make_q("P4-D7D1", 7, "道德与法治", "友谊", "down")])
        self.publish(7, "道德与法治")
        allm = self.client.get("/api/meta").json()
        self.assertEqual(allm["totalPublished"], 2)
        self.assertEqual(allm["grades"][0]["subjects"][0]["count"], 2)
        up = self.client.get("/api/meta", params={"term": "up"}).json()
        self.assertEqual(up["totalPublished"], 1)
        self.assertEqual(up["grades"][0]["subjects"][0]["topics"], [{"topic": "自尊自信", "count": 1}])
        down = self.client.get("/api/meta", params={"term": "down"}).json()
        self.assertEqual(down["totalPublished"], 1)
        self.assertEqual(down["grades"][0]["subjects"][0]["topics"][0]["topic"], "友谊")

    def test_04_questions_term_filter_and_retired_subject_422(self):
        self.import_bank([make_q("P4-D7U1", 7, "道德与法治", "自尊自信", "up"), make_q("P4-D7D1", 7, "道德与法治", "友谊", "down")])
        self.publish(7, "道德与法治")
        base = {"grade": 7, "subject": "道德与法治"}
        self.assertEqual(self.client.get("/api/questions", params=base, headers=self.s1).json()["total"], 2)
        self.assertEqual(self.client.get("/api/questions", params=dict(base, term="up"), headers=self.s1).json()["total"], 1)
        self.assertEqual(self.client.get("/api/questions", params=dict(base, term="down"), headers=self.s1).json()["total"], 1)
        self.assertEqual(self.client.get("/api/questions", params=dict(base, term="down"), headers=self.s1).json()["items"][0]["topic"], "友谊")
        # 未下线的测试库：数学查询保持旧行为（200 + 空或正常列表）
        r = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s1)
        self.assertEqual(r.status_code, 200)
        # 真实下线流程：init_db 触发语数英 retired=1 后，数学查询 422
        self.import_bank([make_q("P4-MATH-01", 7, "数学", "一元一次方程")])
        self.publish(7, "数学")
        init_db()
        r = self.client.get("/api/questions", params={"grade": 7, "subject": "数学"}, headers=self.s1)
        self.assertEqual(r.status_code, 422)
        self.assertIn("已下线", r.json()["detail"])
        # 未知学科保持 200 + 空
        r = self.client.get("/api/questions", params={"grade": 7, "subject": "天文学"}, headers=self.s1)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["total"], 0)

    # ---------------------------------------------------------------- home 新字段
    def test_05_home_new_fields(self):
        self.import_bank([
            make_q("P4-D7U1", 7, "道德与法治", "自尊自信", "up"),
            make_q("P4-D7U2", 7, "道德与法治", "友谊", "up"),
            make_q("P4-P8U1", 8, "物理", "长度测量", "up"),
        ])
        self.publish(7, "道德与法治")
        self.publish(8, "物理")
        r = self.client.put("/api/prefs", json={"grade": 7, "subject": "道德与法治"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        h = self.client.get("/api/home", headers=self.s1).json()
        self.assertEqual(h["prefs"], {"grade": 7, "term": "up", "subject": "道德与法治", "source": "saved", "updatedAt": h["prefs"]["updatedAt"]})
        self.assertFalse(h["termAuto"])
        self.assertEqual(h["notice"], "")
        self.assertEqual(h["today"], {"done": 0, "goal": 15, "remaining": 15})
        self.assertEqual(h["stats"], {"studyDays": 0, "streak": 0, "totalAttempts": 0, "accuracy": 0.0})
        labels = [v["label"] for v in h["volumes"]]
        self.assertEqual(labels, ["七上", "七下", "八上", "八下", "九上", "九下"])
        by_label = {v["label"]: v for v in h["volumes"]}
        self.assertEqual((by_label["七上"]["questionCount"], by_label["七上"]["subjectCount"], by_label["七上"]["available"]), (2, 1, True))
        self.assertEqual((by_label["七下"]["questionCount"], by_label["七下"]["available"]), (0, False))
        self.assertEqual((by_label["八上"]["questionCount"], by_label["八上"]["attempted"]), (1, 0))
        gs = {g["subject"]: g for g in h["gradeSubjects"]}
        self.assertEqual([g["subject"] for g in h["gradeSubjects"]], core.expected_subjects(7))
        self.assertEqual((gs["道德与法治"]["questionCount"], gs["道德与法治"]["topicCount"], gs["道德与法治"]["available"]), (2, 2, True))
        self.assertEqual((gs["历史"]["questionCount"], gs["历史"]["available"]), (0, False))
        ts = h["termSummary"]
        self.assertEqual((ts["grade"], ts["term"], ts["subjectCount"], ts["questionCount"], ts["attempted"]), (7, "up", 1, 2, 0))
        self.assertEqual(len(ts["subjects"]), 4)
        # 公告：后台保存后出现在学生首页（缺陷 ①）
        r = self.client.put("/api/admin/system/settings", json={"site_notice": "欢迎使用小橘练习"}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.client.get("/api/home", headers=self.s1).json()["notice"], "欢迎使用小橘练习")
        # 从未保存偏好的学生：termAuto = True（onboarding 阶段）
        h2 = self.client.get("/api/home", headers=bearer(WX2 and self.mock_login("wx_p4a_student_03"))).json()
        self.assertTrue(h2["needsOnboarding"])
        self.assertTrue(h2["termAuto"])

    # ---------------------------------------------------------------- prefs term
    def test_06_prefs_term_save_switch_and_validation(self):
        self.import_bank([make_q("P4-D7U1", 7, "道德与法治", "自尊自信", "up"), make_q("P4-P8U1", 8, "物理", "长度测量", "up")])
        self.publish(7, "道德与法治")
        self.publish(8, "物理")
        r = self.client.put("/api/prefs", json={"grade": 7, "subject": "道德与法治", "term": "down"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["term"], "down")
        p = self.client.get("/api/prefs", headers=self.s1).json()
        self.assertEqual((p["term"], p["termAuto"]), ("down", False))
        # 仅切册别（不带 subject）：沿用已保存学科
        r = self.client.put("/api/prefs", json={"grade": 7, "term": "up"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        p = self.client.get("/api/prefs", headers=self.s1).json()
        self.assertEqual((p["grade"], p["subject"], p["term"]), (7, "道德与法治", "up"))
        # 非法册别 422
        r = self.client.put("/api/prefs", json={"grade": 7, "term": "sideways"}, headers=self.s1)
        self.assertEqual(r.status_code, 422)
        # 换年级不带学科：沿用学科并保存新册别（该年级该学科 0 题也允许保存）
        r = self.client.put("/api/prefs", json={"grade": 9, "term": "up"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        p = self.client.get("/api/prefs", headers=self.s1).json()
        self.assertEqual((p["saved"]["grade"], p["saved"]["term"]), (9, "up"))
        # 该生还没有答题记录且九年级无题 → 回到首次引导（保留 P0 语义）
        h = self.client.get("/api/home", headers=self.s1).json()
        self.assertTrue(h["needsOnboarding"])
        # 有答题记录后：首页册别按已保存行展示（gradeSubjects 为九年级 6 科，0 题如实灰置）
        self.import_bank([make_q("P4-D7U9", 7, "道德与法治", "自尊自信", "up")])
        self.publish(7, "道德与法治")
        qs = self.client.get("/api/questions", params={"grade": 7, "subject": "道德与法治"}, headers=self.s1).json()["items"]
        r = self.client.post("/api/attempts", json={"questionId": qs[0]["id"], "optionId": "0", "contentVersion": qs[0]["contentVersion"], "clientAttemptId": "p4-pref-0001"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        h = self.client.get("/api/home", headers=self.s1).json()
        self.assertFalse(h["needsOnboarding"])
        self.assertEqual((h["prefs"]["grade"], h["prefs"]["term"], h["prefs"]["subject"]), (9, "up", "道德与法治"))
        self.assertEqual([g["subject"] for g in h["gradeSubjects"]], core.expected_subjects(9))
        self.assertTrue(all(not g["available"] for g in h["gradeSubjects"]))
        self.assertEqual(len(h["volumes"]), 6)

    # ---------------------------------------------------------------- 会话按册
    def test_07_session_term_snapshot_and_isolation(self):
        self.consent(self.s1)
        self.import_bank([
            make_q("P4-D7U1", 7, "道德与法治", "自尊自信", "up"),
            make_q("P4-D7U2", 7, "道德与法治", "友谊", "up"),
            make_q("P4-D7D1", 7, "道德与法治", "师长情谊", "down"),
        ])
        self.publish(7, "道德与法治")
        # 显式 term=down：只从下册组题
        r = self.client.post("/api/practice/sessions", json={"grade": 7, "subject": "道德与法治", "count": 1, "term": "down"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        s = r.json()
        self.assertEqual(s["term"], "down")
        self.assertEqual([q["topic"] for q in s["questions"]], ["师长情谊"])
        sid = s["id"]
        r = self.client.post(f"/api/practice/sessions/{sid}/answers", json={"seq": 1, "optionId": "0"}, headers=self.s1)
        self.assertEqual(r.status_code, 200, r.text)
        result = self.client.get(f"/api/practice/sessions/{sid}/result", headers=self.s1).json()
        self.assertEqual(result["term"], "down")
        # 缺省 term = 已保存偏好（保存 down 后不传也走 down）
        self.client.put("/api/prefs", json={"grade": 7, "subject": "道德与法治", "term": "down"}, headers=self.s1)
        r = self.client.post("/api/practice/sessions", json={"grade": 7, "subject": "道德与法治", "count": 1}, headers=self.s1)
        self.assertEqual(r.json()["term"], "down")
        # term=up 的会话不串册
        r = self.client.post("/api/practice/sessions", json={"grade": 7, "subject": "道德与法治", "count": 2, "term": "up"}, headers=self.s1)
        s2 = r.json()
        self.assertEqual(s2["term"], "up")
        self.assertEqual({q["topic"] for q in s2["questions"]}, {"自尊自信", "友谊"})
        # 未保存偏好的老客户端（不传 term）：不按册过滤（旧行为），快照记 up
        s3_token = self.mock_login("wx_p4a_student_04")
        self.consent(bearer(s3_token))
        r = self.client.post("/api/practice/sessions", json={"grade": 7, "subject": "道德与法治", "count": 3}, headers=bearer(s3_token))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["total"], 3)
        self.assertEqual(r.json()["term"], "up")

    # ---------------------------------------------------------------- overview / stats / report
    def test_08_overview_stats_report_term_filter(self):
        self.import_bank([
            make_q("P4-D7U1", 7, "道德与法治", "自尊自信", "up"),
            make_q("P4-D7D1", 7, "道德与法治", "师长情谊", "down"),
        ])
        self.publish(7, "道德与法治")
        self.client.put("/api/prefs", json={"grade": 7, "subject": "道德与法治", "term": "up"}, headers=self.s1)
        qs = self.client.get("/api/questions", params={"grade": 7, "subject": "道德与法治"}, headers=self.s1).json()["items"]
        by_topic = {q["topic"]: q for q in qs}
        r = self.client.post("/api/attempts", json={"questionId": by_topic["自尊自信"]["id"], "optionId": "0", "contentVersion": by_topic["自尊自信"]["contentVersion"], "clientAttemptId": "p4-ov-0001"}, headers=self.s1)
        self.assertTrue(r.json()["correct"])
        r = self.client.post("/api/attempts", json={"questionId": by_topic["师长情谊"]["id"], "optionId": "1", "contentVersion": by_topic["师长情谊"]["contentVersion"], "clientAttemptId": "p4-ov-0002"}, headers=self.s1)
        self.assertFalse(r.json()["correct"])
        ov_all = self.client.get("/api/overview", headers=self.s1).json()
        self.assertEqual(ov_all["totals"]["attempts"], 2)
        ov_up = self.client.get("/api/overview", params={"term": "up"}, headers=self.s1).json()
        self.assertEqual(ov_up["totals"]["attempts"], 1)
        self.assertEqual(ov_up["subjects"], [{"grade": 7, "subject": "道德与法治", "total": 1, "attempted": 1}])
        st_up = self.client.get("/api/stats", params={"term": "up"}, headers=self.s1).json()
        self.assertEqual((st_up["totalAttempts"], st_up["correctAttempts"]), (1, 1))
        rep = self.client.get("/api/report", params={"term": "up"}, headers=self.s1).json()
        self.assertEqual(rep["totals"]["attempts"], 1)
        self.assertEqual(rep["studyDays"], 1)
        self.assertEqual(len(rep["subjects"]), 1)
        self.assertEqual((rep["subjects"][0]["grade"], rep["subjects"][0]["subject"], rep["subjects"][0]["accuracy"]), (7, "道德与法治", 1.0))
        # 成绩单：一次完整练习进入最近练习
        self.consent(self.s1)
        r = self.client.post("/api/practice/sessions", json={"grade": 7, "subject": "道德与法治", "count": 1, "term": "up"}, headers=self.s1)
        sid = r.json()["id"]
        self.client.post(f"/api/practice/sessions/{sid}/answers", json={"seq": 1, "optionId": "0"}, headers=self.s1)
        rep = self.client.get("/api/report", params={"term": "up"}, headers=self.s1).json()
        self.assertEqual(len(rep["recentSessions"]), 1)
        rs = rep["recentSessions"][0]
        self.assertEqual((rs["term"], rs["total"], rs["answered"], rs["correct"]), ("up", 1, 1, 1))

    # ---------------------------------------------------------------- 后台册别管理
    def test_09_admin_subjects_set_term_and_filters(self):
        self.import_bank([
            make_q("P4-D7U1", 7, "道德与法治", "自尊自信"),
            make_q("P4-D7U2", 7, "道德与法治", "友谊"),
            make_q("P4-D7U3", 7, "道德与法治", "师长情谊"),
        ])
        self.publish(7, "道德与法治")
        subs = self.client.get("/api/admin/subjects", headers=self.admin).json()
        self.assertEqual(subs["total"], 1)
        g = subs["items"][0]
        self.assertEqual((g["grade"], g["subject"], g["term"], g["total"], g["published"], g["pending"], g["retired"]), (7, "道德与法治", "up", 3, 3, 0, 0))
        # 按 ids 批量设下册
        r = self.client.post("/api/admin/questions/set-term", json={"ids": ["P4-D7U1", "P4-D7U2"], "toTerm": "down"}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["updated"], 2)
        lst = lambda **kw: self.client.get("/api/admin/questions", headers=self.admin, params=kw).json()
        self.assertEqual(lst(grade=7, term="up")["total"], 1)
        self.assertEqual(lst(grade=7, term="down")["total"], 2)
        items = lst(grade=7, term="down")["items"]
        self.assertEqual({i["term"] for i in items}, {"down"})
        # 按条件批量（down → up）
        r = self.client.post("/api/admin/questions/set-term", json={"grade": 7, "subject": "道德与法治", "fromTerm": "down", "toTerm": "up"}, headers=self.admin)
        self.assertEqual(r.json()["updated"], 2)
        self.assertEqual(lst(grade=7, term="up")["total"], 3)
        # 校验：空 ids / 超量 / 非法册别
        r = self.client.post("/api/admin/questions/set-term", json={"ids": [], "toTerm": "up"}, headers=self.admin)
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/api/admin/questions/set-term", json={"ids": [f"x{i}" for i in range(201)], "toTerm": "up"}, headers=self.admin)
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/api/admin/questions/set-term", json={"ids": ["P4-D7U1"], "toTerm": "sideways"}, headers=self.admin)
        self.assertEqual(r.status_code, 422)
        # 已下线筛选：默认排除 retired，retired=true 才显示
        self.import_bank([make_q("P4-MATH-01", 7, "数学", "一元一次方程")])
        self.publish(7, "数学")
        init_db()
        self.assertEqual(lst(grade=7)["total"], 3)
        retired = lst(grade=7, retired="true")
        self.assertEqual(retired["total"], 1)
        self.assertEqual(retired["items"][0]["subject"], "数学")
        self.assertTrue(retired["items"][0]["retired"])

    def test_10_import_term_normalization(self):
        stats = self.import_bank([
            make_q("P4-T-UP", 7, "道德与法治", "自尊自信", "上"),
            make_q("P4-T-UP2", 7, "道德与法治", "友谊", "上册"),
            make_q("P4-T-UP3", 7, "道德与法治", "师长情谊", "up"),
            make_q("P4-T-DN", 7, "道德与法治", "生命教育", "down"),
            make_q("P4-T-DN2", 7, "道德与法治", "家庭", "下"),
            make_q("P4-T-DN3", 7, "道德与法治", "集体", "下册"),
            make_q("P4-T-NONE", 7, "道德与法治", "憧憬"),
            make_q("P4-T-ODD", 7, "道德与法治", "担当", "左右"),  # 非法册别 → 默认 up，不报错
        ])
        self.assertEqual(stats["inserted"], 8)
        conn = connect()
        try:
            terms = {r["id"]: r["term"] for r in conn.execute("SELECT id, term FROM questions").fetchall()}
        finally:
            conn.close()
        self.assertEqual(terms["P4-T-UP"], "up")
        self.assertEqual(terms["P4-T-UP2"], "up")
        self.assertEqual(terms["P4-T-UP3"], "up")
        self.assertEqual(terms["P4-T-DN"], "down")
        self.assertEqual(terms["P4-T-DN2"], "down")
        self.assertEqual(terms["P4-T-DN3"], "down")
        self.assertEqual(terms["P4-T-NONE"], "up")
        self.assertEqual(terms["P4-T-ODD"], "up")
        # 册别不属于内容指纹：同题换册重导 → unchanged，term 不被重置
        again = self.import_bank([make_q("P4-T-DN", 7, "道德与法治", "生命教育", "上册")])
        self.assertEqual(again["unchanged"], 1)
        conn = connect()
        try:
            self.assertEqual(conn.execute("SELECT term FROM questions WHERE id = 'P4-T-DN'").fetchone()["term"], "down")
        finally:
            conn.close()

    def test_11_notes_term_reverse_lookup(self):
        self.import_bank([
            make_q("P4-D7U1", 7, "道德与法治", "自尊自信", "up"),
            make_q("P4-D7D1", 7, "道德与法治", "师长情谊", "down"),
        ])
        self.publish(7, "道德与法治")
        self.add_note(7, "道德与法治", "自尊自信", "自信是成功的基石。")
        self.add_note(7, "道德与法治", "师长情谊", "尊师重教。")
        self.add_note(7, "道德与法治", "无题知识点", "这条没有对应题目。")
        self.assertEqual(self.client.get("/api/notes", headers=self.s1).json()["total"], 3)
        up = self.client.get("/api/notes", params={"grade": 7, "term": "up"}, headers=self.s1).json()
        self.assertEqual([n["topic"] for n in up["items"]], ["自尊自信"])
        down = self.client.get("/api/notes", params={"grade": 7, "term": "down"}, headers=self.s1).json()
        self.assertEqual([n["topic"] for n in down["items"]], ["师长情谊"])
        # 题目全部下架后按册反查为空（不造数据）
        self.client.post("/api/admin/questions/P4-D7D1/publish", json={"published": False}, headers=self.admin)
        down = self.client.get("/api/notes", params={"grade": 7, "term": "down"}, headers=self.s1).json()
        self.assertEqual(down["total"], 0)

    def test_12_topics_term_filter(self):
        self.import_bank([
            make_q("P4-D7U1", 7, "道德与法治", "自尊自信", "up"),
            make_q("P4-D7D1", 7, "道德与法治", "师长情谊", "down"),
        ])
        t = self.client.get("/api/admin/topics", headers=self.admin, params={"grade": 7, "term": "up"}).json()
        self.assertEqual([x["topic"] for x in t["items"]], ["自尊自信"])
        t = self.client.get("/api/admin/topics", headers=self.admin, params={"grade": 7}).json()
        self.assertEqual(t["total"], 2)


if __name__ == "__main__":
    unittest.main()

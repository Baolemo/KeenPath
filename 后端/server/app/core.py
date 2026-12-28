"""业务核心：题库导入、组卷乱序、服务端判分、错题/收藏、后台审核发布。

安全约束（测试版即按商用口径处理）：
- 只有 published=1 且 review_status='approved' 的题会下发给学生端或参与判分。
- 提交前下发的数据不含 answer / explanation / studyNote。
- 判分只认 optionId，不依赖选项显示位置。
"""
from __future__ import annotations

import hashlib
import json
import random
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

from .db import now_iso, transaction

SUBJECT_ORDER = ["数学", "物理", "化学", "语文", "英语", "历史", "道德与法治", "地理", "生物学"]
DAILY_GOAL = 15  # 首页「今日目标」题数（只读展示，不可配置）
CONTENT_FIELDS = ("id", "grade", "subject", "topic", "prompt", "choices", "answer", "explanation", "studyNote")
PUBLISHED_SQL = "q.published = 1 AND q.review_status = 'approved'"


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def subject_rank(subject: str) -> int:
    return SUBJECT_ORDER.index(subject) if subject in SUBJECT_ORDER else len(SUBJECT_ORDER)


# ---------------------------------------------------------------- 哈希与导入

def compute_content_hash(data: dict[str, Any]) -> str:
    payload = {k: data[k] for k in CONTENT_FIELDS}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _normalize_bank_item(raw: dict[str, Any]) -> dict[str, Any]:
    """校验并规范一条候选题；不合法直接抛 ValueError。"""
    qid = str(raw["id"]).strip()
    choices = [{"id": str(c["id"]), "text": str(c["text"]).strip()} for c in raw["choices"]]
    if len(choices) != 4 or {c["id"] for c in choices} != {"0", "1", "2", "3"}:
        raise ValueError(f"{qid}: 必须恰好 4 个选项且 id 为 0-3")
    if len({c["text"] for c in choices}) != 4:
        raise ValueError(f"{qid}: 选项文本重复")
    answer = str(raw["answer"])
    if answer not in {"0", "1", "2", "3"}:
        raise ValueError(f"{qid}: answer 非选项 id")
    item = {
        "id": qid,
        "grade": int(raw["grade"]),
        "subject": str(raw["subject"]).strip(),
        "topic": str(raw["topic"]).strip(),
        "kind": str(raw.get("kind") or "single"),
        "prompt": str(raw["prompt"]).strip(),
        "choices": choices,
        "answer": answer,
        "explanation": str(raw["explanation"]).strip(),
        "studyNote": str(raw["studyNote"]).strip(),
        "template": raw.get("template"),
        "variant": raw.get("variant"),
        "source": str(raw.get("source") or "original_draft"),
    }
    if item["grade"] not in (7, 8, 9):
        raise ValueError(f"{qid}: grade 必须是 7/8/9")
    if not all(item[k] for k in ("subject", "topic", "prompt", "explanation", "studyNote")):
        raise ValueError(f"{qid}: 存在空字段")
    return item


def import_bank(bank: Iterable[dict[str, Any]], notes: Iterable[dict[str, Any]] | None = None) -> dict[str, int]:
    """按 id 和内容版本导入。内容变更的已发布题会自动退回待审并下架。"""
    stats = {"inserted": 0, "updated": 0, "unchanged": 0, "reset_published": 0, "notes": 0, "skipped": 0}
    now = now_iso()
    with transaction() as conn:
        for raw in bank:
            try:
                item = _normalize_bank_item(raw)
            except (KeyError, ValueError, TypeError):
                stats["skipped"] += 1
                continue
            content_hash = compute_content_hash(item)
            choices_json = json.dumps(item["choices"], ensure_ascii=False)
            row = conn.execute("SELECT content_hash, published, review_status FROM questions WHERE id = ?", (item["id"],)).fetchone()
            if row is None:
                conn.execute(
                    """INSERT INTO questions (id, grade, subject, topic, kind, prompt, choices_json, answer, explanation,
                           study_note, template, variant, source, content_hash, review_status, review_note, published,
                           created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'pending','',0,?,?)""",
                    (item["id"], item["grade"], item["subject"], item["topic"], item["kind"], item["prompt"],
                     choices_json, item["answer"], item["explanation"], item["studyNote"], item["template"],
                     item["variant"], item["source"], content_hash, now, now),
                )
                stats["inserted"] += 1
            elif row["content_hash"] == content_hash:
                stats["unchanged"] += 1
            else:
                was_live = row["published"] == 1 or row["review_status"] != "pending"
                conn.execute(
                    """UPDATE questions SET grade=?, subject=?, topic=?, kind=?, prompt=?, choices_json=?, answer=?,
                           explanation=?, study_note=?, template=?, variant=?, source=?, content_hash=?,
                           review_status='pending', review_note='', reviewed_at=NULL, published=0, updated_at=?
                       WHERE id=?""",
                    (item["grade"], item["subject"], item["topic"], item["kind"], item["prompt"], choices_json,
                     item["answer"], item["explanation"], item["studyNote"], item["template"], item["variant"],
                     item["source"], content_hash, now, item["id"]),
                )
                stats["updated"] += 1
                if was_live:
                    stats["reset_published"] += 1
                    _log(conn, item["id"], "auto_reset_on_change", "import", "内容版本变化，已退回待审并下架")
        for n in notes or []:
            conn.execute(
                """INSERT INTO notes (grade, subject, topic, note, count) VALUES (?,?,?,?,?)
                   ON CONFLICT(grade, subject, topic, note) DO UPDATE SET count = excluded.count""",
                (int(n["grade"]), str(n["subject"]), str(n["topic"]), str(n["note"]), int(n.get("count") or 0)),
            )
            stats["notes"] += 1
    return stats


def _log(conn: sqlite3.Connection, question_id: str | None, action: str, actor: str, note: str = "", detail: str = "") -> None:
    conn.execute(
        "INSERT INTO review_log (question_id, action, actor, note, detail, created_at) VALUES (?,?,?,?,?,?)",
        (question_id, action, actor, note, detail, now_iso()),
    )


# ---------------------------------------------------------------- 学生端

def ordered_choices(row: sqlite3.Row | dict[str, Any], student_id: str) -> list[dict[str, str]]:
    """按 学生+题目+内容版本 确定性打乱并冻结选项顺序（不依赖答案位置）。"""
    choices = json.loads(row["choices_json"])
    seed = hashlib.sha256(f"{student_id}|{row['id']}|{row['content_hash']}".encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(seed[:8], "big"))
    arr = [{"id": str(c["id"]), "text": str(c["text"])} for c in choices]
    rng.shuffle(arr)
    return arr


def to_public(row: sqlite3.Row, student_id: str) -> dict[str, Any]:
    return {
        "id": row["id"],
        "grade": row["grade"],
        "subject": row["subject"],
        "topic": row["topic"],
        "prompt": row["prompt"],
        "choices": ordered_choices(row, student_id),
        "contentVersion": row["content_hash"][:12],
    }


def get_meta(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute(
        f"SELECT q.grade, q.subject, q.topic, COUNT(*) AS c FROM questions q WHERE {PUBLISHED_SQL} GROUP BY q.grade, q.subject, q.topic"
    ).fetchall()
    grades: dict[int, dict[str, dict[str, Any]]] = {}
    total = 0
    for r in rows:
        total += r["c"]
        g = grades.setdefault(r["grade"], {})
        s = g.setdefault(r["subject"], {"subject": r["subject"], "count": 0, "topics": []})
        s["count"] += r["c"]
        s["topics"].append({"topic": r["topic"], "count": r["c"]})
    out = []
    for grade in sorted(grades):
        subjects = sorted(grades[grade].values(), key=lambda s: (subject_rank(s["subject"]), s["subject"]))
        for s in subjects:
            s["topics"].sort(key=lambda t: (-t["count"], t["topic"]))
        out.append({"grade": grade, "subjects": subjects})
    return {"grades": out, "totalPublished": total}


def list_questions(conn: sqlite3.Connection, student_id: str, grade: int, subject: str, topic: str | None) -> list[dict[str, Any]]:
    sql = f"SELECT q.* FROM questions q WHERE {PUBLISHED_SQL} AND q.grade = ? AND q.subject = ?"
    args: list[Any] = [grade, subject]
    if topic:
        sql += " AND q.topic = ?"
        args.append(topic)
    sql += " ORDER BY q.topic, CASE WHEN q.template IS NULL THEN 0 ELSE 1 END, q.variant, q.id"
    return [to_public(r, student_id) for r in conn.execute(sql, args).fetchall()]


def _get_live_question(conn: sqlite3.Connection, question_id: str) -> sqlite3.Row:
    row = conn.execute(f"SELECT q.* FROM questions q WHERE q.id = ? AND {PUBLISHED_SQL}", (question_id,)).fetchone()
    if row is None:
        raise ApiError(404, "题目不存在或已下架")
    return row


def _attempt_response(row: sqlite3.Row, chosen_id: str, is_correct: bool) -> dict[str, Any]:
    return {
        "questionId": row["id"],
        "correct": is_correct,
        "chosenOptionId": chosen_id,
        "answerOptionId": row["answer"],
        "explanation": row["explanation"],
        "studyNote": row["study_note"],
        "contentVersion": row["content_hash"][:12],
    }


def submit_attempt(conn: sqlite3.Connection, student_id: str, question_id: str, option_id: str,
                   content_version: str | None, client_attempt_id: str | None = None) -> dict[str, Any]:
    row = _get_live_question(conn, question_id)
    if content_version is not None and row["content_hash"][:12] != content_version:
        raise ApiError(409, "题目已更新，请刷新题目列表后重做")
    presented = [c["id"] for c in ordered_choices(row, student_id)]
    if option_id not in presented:
        raise ApiError(422, "选项不存在")
    if client_attempt_id:
        # 网络重试幂等：同一 clientAttemptId 只记一次分，返回首次判分结果
        prev = conn.execute(
            "SELECT * FROM attempts WHERE student_id = ? AND client_attempt_id = ?", (student_id, client_attempt_id)
        ).fetchone()
        if prev is not None:
            if prev["question_id"] != question_id or prev["content_hash"] != row["content_hash"]:
                raise ApiError(409, "clientAttemptId 已被其他题目使用")
            return _attempt_response(row, prev["chosen_id"], bool(prev["is_correct"]))
    correct = option_id == row["answer"]
    now = now_iso()
    with transaction() as tx:
        # 重新确认题目在事务内仍为已发布状态
        live = tx.execute(f"SELECT q.content_hash FROM questions q WHERE q.id = ? AND {PUBLISHED_SQL}", (question_id,)).fetchone()
        if live is None or live["content_hash"] != row["content_hash"]:
            raise ApiError(409, "题目已更新或下架，请刷新后重做")
        if client_attempt_id:
            prev = tx.execute(
                "SELECT * FROM attempts WHERE student_id = ? AND client_attempt_id = ?", (student_id, client_attempt_id)
            ).fetchone()
            if prev is not None:
                return _attempt_response(row, prev["chosen_id"], bool(prev["is_correct"]))
        tx.execute(
            "INSERT INTO attempts (student_id, question_id, content_hash, presented_ids, chosen_id, is_correct, client_attempt_id, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (student_id, question_id, row["content_hash"], json.dumps(presented), option_id, int(correct), client_attempt_id, now),
        )
        if correct:
            tx.execute("DELETE FROM mistakes WHERE student_id = ? AND question_id = ?", (student_id, question_id))
        else:
            tx.execute(
                """INSERT INTO mistakes (student_id, question_id, content_hash, wrong_count, created_at, updated_at)
                   VALUES (?,?,?,1,?,?)
                   ON CONFLICT(student_id, question_id) DO UPDATE SET
                     wrong_count = CASE WHEN mistakes.content_hash = excluded.content_hash THEN mistakes.wrong_count + 1 ELSE 1 END,
                     content_hash = excluded.content_hash,
                     updated_at = excluded.updated_at""",
                (student_id, question_id, row["content_hash"], now, now),
            )
    return _attempt_response(row, option_id, correct)


def list_mistakes(conn: sqlite3.Connection, student_id: str, grade: int | None = None, subject: str | None = None) -> list[dict[str, Any]]:
    sql = (f"SELECT q.*, m.wrong_count, m.updated_at AS wrong_at FROM mistakes m "
           f"JOIN questions q ON q.id = m.question_id AND q.content_hash = m.content_hash "
           f"WHERE m.student_id = ? AND {PUBLISHED_SQL}")
    args: list[Any] = [student_id]
    if grade is not None:
        sql += " AND q.grade = ?"
        args.append(grade)
    if subject:
        sql += " AND q.subject = ?"
        args.append(subject)
    sql += " ORDER BY m.updated_at DESC, q.id"
    items = []
    for r in conn.execute(sql, args).fetchall():
        p = to_public(r, student_id)
        p["wrongCount"] = r["wrong_count"]
        items.append(p)
    return items


def remove_mistake(conn: sqlite3.Connection, student_id: str, question_id: str) -> None:
    with transaction() as tx:
        tx.execute("DELETE FROM mistakes WHERE student_id = ? AND question_id = ?", (student_id, question_id))


def list_favorites(conn: sqlite3.Connection, student_id: str) -> list[dict[str, Any]]:
    sql = (f"SELECT q.* FROM favorites f JOIN questions q ON q.id = f.question_id "
           f"WHERE f.student_id = ? AND {PUBLISHED_SQL} ORDER BY f.created_at DESC, q.id")
    return [to_public(r, student_id) for r in conn.execute(sql, (student_id,)).fetchall()]


def add_favorite(conn: sqlite3.Connection, student_id: str, question_id: str) -> None:
    _get_live_question(conn, question_id)
    with transaction() as tx:
        tx.execute("INSERT OR IGNORE INTO favorites (student_id, question_id, created_at) VALUES (?,?,?)", (student_id, question_id, now_iso()))


def remove_favorite(conn: sqlite3.Connection, student_id: str, question_id: str) -> None:
    with transaction() as tx:
        tx.execute("DELETE FROM favorites WHERE student_id = ? AND question_id = ?", (student_id, question_id))


def list_notes(conn: sqlite3.Connection, grade: int | None = None, subject: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT grade, subject, topic, note, count FROM notes WHERE 1=1"
    args: list[Any] = []
    if grade is not None:
        sql += " AND grade = ?"
        args.append(grade)
    if subject:
        sql += " AND subject = ?"
        args.append(subject)
    rows = conn.execute(sql, args).fetchall()
    rows = sorted(rows, key=lambda r: (r["grade"], subject_rank(r["subject"]), r["subject"], r["topic"], -r["count"], r["note"]))
    return [dict(r) for r in rows]


def get_stats(conn: sqlite3.Connection, student_id: str) -> dict[str, Any]:
    a = conn.execute("SELECT COUNT(*) AS total, COALESCE(SUM(is_correct), 0) AS correct FROM attempts WHERE student_id = ?", (student_id,)).fetchone()
    m = conn.execute(
        f"SELECT COUNT(*) AS c FROM mistakes m JOIN questions q ON q.id = m.question_id AND q.content_hash = m.content_hash WHERE m.student_id = ? AND {PUBLISHED_SQL}",
        (student_id,),
    ).fetchone()
    f = conn.execute(
        f"SELECT COUNT(*) AS c FROM favorites f JOIN questions q ON q.id = f.question_id WHERE f.student_id = ? AND {PUBLISHED_SQL}", (student_id,)
    ).fetchone()
    total, correct = a["total"], a["correct"]
    return {
        "totalAttempts": total,
        "correctAttempts": correct,
        "accuracy": round(correct / total, 4) if total else 0.0,
        "mistakeCount": m["c"],
        "favoriteCount": f["c"],
    }


def get_overview(conn: sqlite3.Connection, student_id: str) -> dict[str, Any]:
    """首页只读汇总。口径见 docs/UI-优化方案.md 2.5；totals / mistakeCount / favoriteCount 复用 get_stats。"""
    stats = get_stats(conn, student_id)
    t = conn.execute(
        "SELECT COUNT(*) AS attempts, COALESCE(SUM(is_correct), 0) AS correct FROM attempts "
        "WHERE student_id = ? AND date(created_at, 'localtime') = date('now', 'localtime')",
        (student_id,),
    ).fetchone()

    # 只列已上架题目数 > 0 的年级+学科；attempted = 该生在这些已上架题里答过的不同题目数
    subject_rows = conn.execute(
        f"""SELECT q.grade, q.subject, COUNT(*) AS total,
                   COUNT(DISTINCT CASE WHEN a.question_id IS NOT NULL THEN a.question_id END) AS attempted
            FROM questions q
            LEFT JOIN (SELECT DISTINCT question_id FROM attempts WHERE student_id = ?) a ON a.question_id = q.id
            WHERE {PUBLISHED_SQL}
            GROUP BY q.grade, q.subject""",
        (student_id,),
    ).fetchall()
    subjects = [
        {"grade": r["grade"], "subject": r["subject"], "total": r["total"], "attempted": r["attempted"]}
        for r in subject_rows
    ]
    subjects.sort(key=lambda s: (s["grade"], subject_rank(s["subject"]), s["subject"]))

    # 连续学习天数：按本地日期去重，从今天往前数；今天还没练则从昨天往前数
    day_rows = conn.execute(
        "SELECT DISTINCT date(created_at, 'localtime') AS d FROM attempts WHERE student_id = ?",
        (student_id,),
    ).fetchall()
    day_set = {r["d"] for r in day_rows if r["d"]}
    clock = conn.execute("SELECT date('now', 'localtime') AS today, date('now', 'localtime', '-1 day') AS yesterday").fetchone()
    streak_days = 0
    cursor: date | None = None
    if clock["today"] in day_set:
        cursor = date.fromisoformat(clock["today"])
    elif clock["yesterday"] in day_set:
        cursor = date.fromisoformat(clock["yesterday"])
    while cursor is not None and cursor.isoformat() in day_set:
        streak_days += 1
        cursor -= timedelta(days=1)

    # 最近 5 条答题记录（题目已下架也返回）
    recent_rows = conn.execute(
        """SELECT a.question_id, a.is_correct, a.created_at, q.grade, q.subject, q.topic
           FROM attempts a JOIN questions q ON q.id = a.question_id
           WHERE a.student_id = ? ORDER BY a.created_at DESC, a.id DESC LIMIT 5""",
        (student_id,),
    ).fetchall()
    recent = [
        {"questionId": r["question_id"], "grade": r["grade"], "subject": r["subject"], "topic": r["topic"],
         "isCorrect": bool(r["is_correct"]), "createdAt": r["created_at"]}
        for r in recent_rows
    ]

    return {
        "today": {"attempts": t["attempts"], "correct": t["correct"], "goal": DAILY_GOAL},
        "streakDays": streak_days,
        "totals": {"attempts": stats["totalAttempts"], "correct": stats["correctAttempts"], "accuracy": stats["accuracy"]},
        "mistakeCount": stats["mistakeCount"],
        "favoriteCount": stats["favoriteCount"],
        "subjects": subjects,
        "recent": recent,
    }


# ---------------------------------------------------------------- 学习偏好 / 练习会话 / 首页摘要（P0）

GRADE_LABELS = {7: "七", 8: "八", 9: "九"}
ANSWER_TIME_GAP_CAP_MS = 5 * 60 * 1000  # 相邻两次提交间隔超过 5 分钟按 5 分钟计，避免挂机时长混入「实际答题时间」


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _gap_ms(prev: datetime | None, now: datetime) -> int:
    if prev is None:
        return 0
    return max(0, min(ANSWER_TIME_GAP_CAP_MS, int((now - prev).total_seconds() * 1000)))


def get_catalog(conn: sqlite3.Connection) -> dict[str, Any]:
    """按已上架且审核通过的题目统计：各年级的学科数与题量，以及跨年级去重后的学科数。

    注意：subjectCount 是去重后的学科种数（例如七/八/九共 9 科），不是各年级学科数之和。
    """
    rows = conn.execute(
        f"SELECT q.grade, q.subject, COUNT(*) AS c FROM questions q WHERE {PUBLISHED_SQL} GROUP BY q.grade, q.subject"
    ).fetchall()
    grades: dict[int, list[dict[str, Any]]] = {}
    subjects: set[str] = set()
    total = 0
    for r in rows:
        grades.setdefault(r["grade"], []).append({"subject": r["subject"], "count": r["c"]})
        subjects.add(r["subject"])
        total += r["c"]
    out = []
    for g in sorted(grades):
        subs = sorted(grades[g], key=lambda s: (subject_rank(s["subject"]), s["subject"]))
        out.append({
            "grade": g,
            "subjectCount": len(subs),
            "questionCount": sum(s["count"] for s in subs),
            "subjects": subs,
        })
    return {"subjectCount": len(subjects), "totalPublished": total, "grades": out}


def _published_count(conn: sqlite3.Connection, grade: int, subject: str) -> int:
    row = conn.execute(
        f"SELECT COUNT(*) AS c FROM questions q WHERE {PUBLISHED_SQL} AND q.grade = ? AND q.subject = ?", (grade, subject)
    ).fetchone()
    return int(row["c"])


def _grade_subject_exists(conn: sqlite3.Connection, grade: int, subject: str) -> bool:
    return _published_count(conn, grade, subject) > 0


def _last_attempt_target(conn: sqlite3.Connection, student_id: str) -> tuple[int, str] | None:
    """该生最近一次作答的年级 + 学科（仍在上架时）。只用真实答题记录。"""
    row = conn.execute(
        """SELECT q.grade AS grade, q.subject AS subject FROM attempts a JOIN questions q ON q.id = a.question_id
           WHERE a.student_id = ? ORDER BY a.created_at DESC, a.id DESC LIMIT 1""",
        (student_id,),
    ).fetchone()
    if row is not None and _grade_subject_exists(conn, row["grade"], row["subject"]):
        return int(row["grade"]), str(row["subject"])
    return None


def _default_target(conn: sqlite3.Connection) -> tuple[int, str] | None:
    """默认建议：优先七年级数学，否则七年级第一个学科，否则题库里第一个年级的第一个学科。"""
    catalog = get_catalog(conn)
    if not catalog["grades"]:
        return None
    g7 = next((g for g in catalog["grades"] if g["grade"] == 7), catalog["grades"][0])
    math = next((s for s in g7["subjects"] if s["subject"] == "数学"), g7["subjects"][0])
    return int(g7["grade"]), str(math["subject"])


def has_attempts(conn: sqlite3.Connection, student_id: str) -> bool:
    return conn.execute("SELECT 1 FROM attempts WHERE student_id = ? LIMIT 1", (student_id,)).fetchone() is not None


def resolve_prefs(conn: sqlite3.Connection, student_id: str) -> dict[str, Any]:
    """当前生效的学习偏好。优先级：已保存 > 有记录的老账号沿用上次学科 > 首次设置（onboarding）。"""
    row = conn.execute(
        "SELECT grade, subject, updated_at FROM student_prefs WHERE student_id = ?", (student_id,)
    ).fetchone()
    saved = {"grade": row["grade"], "subject": row["subject"], "updatedAt": row["updated_at"]} if row is not None else None
    if row is not None and _grade_subject_exists(conn, row["grade"], row["subject"]):
        return {"step": "saved", "grade": int(row["grade"]), "subject": str(row["subject"]), "updatedAt": row["updated_at"]}
    # 已保存但学科已全部下架，或从未保存：有真实答题记录的老账号沿用上次学科，不重复强制引导
    last = _last_attempt_target(conn, student_id)
    if last is not None:
        return {"step": "derived", "grade": last[0], "subject": last[1], "updatedAt": None, "saved": saved}
    if has_attempts(conn, student_id):
        default = _default_target(conn)
        if default is not None:
            return {"step": "derived", "grade": default[0], "subject": default[1], "updatedAt": None, "saved": saved}
    return {"step": "onboarding", "grade": None, "subject": None, "updatedAt": None, "saved": saved}


def get_prefs(conn: sqlite3.Connection, student_id: str) -> dict[str, Any]:
    r = resolve_prefs(conn, student_id)
    default = _default_target(conn)
    return {
        "set": r["step"] == "saved",
        "step": r["step"],
        "needsOnboarding": r["step"] == "onboarding",
        "grade": r["grade"],
        "subject": r["subject"],
        "updatedAt": r["updatedAt"],
        "saved": r.get("saved"),
        "hasRecords": has_attempts(conn, student_id),
        "suggested": {"grade": default[0], "subject": default[1]} if default else None,
    }


def set_prefs(conn: sqlite3.Connection, student_id: str, grade: int, subject: str) -> dict[str, Any]:
    if grade not in (7, 8, 9):
        raise ApiError(422, "年级只能是七年级、八年级或九年级")
    subject = (subject or "").strip()
    if not _grade_subject_exists(conn, grade, subject):
        raise ApiError(422, "这个年级暂时没有该学科的已上架题目")
    now = now_iso()
    with transaction() as tx:
        tx.execute(
            """INSERT INTO student_prefs (student_id, grade, subject, created_at, updated_at) VALUES (?,?,?,?,?)
               ON CONFLICT(student_id) DO UPDATE SET grade = excluded.grade, subject = excluded.subject, updated_at = excluded.updated_at""",
            (student_id, grade, subject, now, now),
        )
    return {"set": True, "grade": grade, "subject": subject, "updatedAt": now}


# ---------------------------------------------------------------- 练习会话

def _session_pool(conn: sqlite3.Connection, grade: int, subject: str, topics: list[str]) -> list[sqlite3.Row]:
    sql = f"SELECT q.* FROM questions q WHERE {PUBLISHED_SQL} AND q.grade = ? AND q.subject = ?"
    args: list[Any] = [grade, subject]
    if topics:
        sql += f" AND q.topic IN ({','.join('?' * len(topics))})"
        args += topics
    sql += " ORDER BY q.topic, CASE WHEN q.template IS NULL THEN 0 ELSE 1 END, q.variant, q.id"
    return conn.execute(sql, args).fetchall()


def _clean_topics(conn: sqlite3.Connection, grade: int, subject: str, topics: list[Any]) -> list[str]:
    """校验知识点属于该年级学科（已上架）；去重保序。空列表 = 全部知识点。"""
    out: list[str] = []
    if not topics:
        return out
    rows = conn.execute(
        f"SELECT DISTINCT q.topic FROM questions q WHERE {PUBLISHED_SQL} AND q.grade = ? AND q.subject = ?",
        (grade, subject),
    ).fetchall()
    valid = {r["topic"] for r in rows}
    for raw in topics:
        t = str(raw).strip()
        if not t or t in out:
            continue
        if t not in valid:
            raise ApiError(422, f"知识点「{t}」不属于{GRADE_LABELS.get(grade, grade)}年级{subject}的已上架题目")
        out.append(t)
    return out


def create_session(conn: sqlite3.Connection, student_id: str, grade: int, subject: str,
                   topics: list[Any] | None, count: int, order_mode: str) -> dict[str, Any]:
    """学生点击「开始练习」后才创建会话：冻结题序到 practice_session_items，并替换该生之前的未完成会话。"""
    if grade not in (7, 8, 9):
        raise ApiError(422, "年级只能是七年级、八年级或九年级")
    if order_mode not in ("random", "order"):
        raise ApiError(422, "出题顺序只能是随机或顺序")
    subject = (subject or "").strip()
    if not _grade_subject_exists(conn, grade, subject):
        raise ApiError(422, "这个年级暂时没有该学科的已上架题目")
    clean = _clean_topics(conn, grade, subject, topics or [])
    pool = _session_pool(conn, grade, subject, clean)
    available = len(pool)
    if available == 0:
        raise ApiError(422, "所选知识点下没有可用题目，请调整知识点或换一个学科")
    if count is None or int(count) < 1:
        raise ApiError(422, "题量至少 1 题")
    count = int(count)
    if count > available:
        raise ApiError(422, f"可用题目不足，当前只有 {available} 题")
    picked = random.SystemRandom().sample(pool, count) if order_mode == "random" else pool[:count]
    now = now_iso()
    sid = uuid.uuid4().hex
    with transaction() as tx:
        # 题池在事务外选取；写入前再核对一次，避免选中刚被下架或改版的题
        ids = [r["id"] for r in picked]
        live = {
            r["id"]: r["content_hash"]
            for r in tx.execute(f"SELECT q.id, q.content_hash FROM questions q WHERE q.id IN ({','.join('?' * len(ids))}) AND {PUBLISHED_SQL}", ids).fetchall()
        }
        if any(live.get(r["id"]) != r["content_hash"] for r in picked):
            raise ApiError(409, "题库刚刚有更新，请重新开始练习")
        # 每个学生同一时间只保留一个进行中的会话；旧的未完成会话标记为已放弃（已作答记录保留）
        tx.execute("UPDATE practice_sessions SET status = 'abandoned' WHERE student_id = ? AND status = 'active'", (student_id,))
        tx.execute(
            """INSERT INTO practice_sessions (id, student_id, grade, subject, topics_json, order_mode, total, status,
                   active_ms, started_at, last_activity_at, completed_at, created_at)
               VALUES (?,?,?,?,?,?,?,'active',0,?,?,NULL,?)""",
            (sid, student_id, grade, subject, json.dumps(clean, ensure_ascii=False), order_mode, count, now, now, now),
        )
        for seq, row in enumerate(picked, 1):
            tx.execute(
                "INSERT INTO practice_session_items (session_id, seq, question_id, content_hash) VALUES (?,?,?,?)",
                (sid, seq, row["id"], row["content_hash"]),
            )
    return get_session(conn, student_id, sid)


def _session_row(conn: sqlite3.Connection, student_id: str, session_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM practice_sessions WHERE id = ? AND student_id = ?", (session_id, student_id)).fetchone()
    if row is None:
        raise ApiError(404, "练习不存在")
    return row


def _session_progress(conn: sqlite3.Connection, session_id: str) -> tuple[int, int | None, int]:
    rows = conn.execute("SELECT seq, answered_at FROM practice_session_items WHERE session_id = ? ORDER BY seq", (session_id,)).fetchall()
    answered = sum(1 for r in rows if r["answered_at"])
    current = next((r["seq"] for r in rows if not r["answered_at"]), None)
    return answered, current, len(rows)


def get_session(conn: sqlite3.Connection, student_id: str, session_id: str) -> dict[str, Any]:
    s = _session_row(conn, student_id, session_id)
    rows = conn.execute(
        """SELECT i.seq AS seq, i.question_id AS item_question_id, i.content_hash AS item_hash,
                  i.answered_at AS item_answered_at, q.*
           FROM practice_session_items i JOIN questions q ON q.id = i.question_id
           WHERE i.session_id = ? ORDER BY i.seq""",
        (session_id,),
    ).fetchall()
    questions: list[dict[str, Any]] = []
    answered = 0
    current: int | None = None
    for r in rows:
        pub = to_public(r, student_id)
        is_answered = r["item_answered_at"] is not None
        if is_answered:
            answered += 1
        elif current is None:
            current = int(r["seq"])
        pub["seq"] = int(r["seq"])
        pub["answered"] = is_answered
        # 题目在会话开始后被下架或改版：前端据此提示无法继续
        pub["available"] = bool(r["published"] == 1 and r["review_status"] == "approved" and r["item_hash"] == r["content_hash"])
        questions.append(pub)
    total = len(questions)
    return {
        "id": s["id"],
        "grade": s["grade"],
        "subject": s["subject"],
        "topics": json.loads(s["topics_json"] or "[]"),
        "order": s["order_mode"],
        "status": s["status"],
        "total": total,
        "answered": answered,
        "remaining": total - answered,
        "currentSeq": current,
        "startedAt": s["started_at"],
        "lastActivityAt": s["last_activity_at"],
        "completedAt": s["completed_at"],
        "elapsedSeconds": int((s["active_ms"] or 0) // 1000),
        "questions": questions,
    }


def get_active_session(conn: sqlite3.Connection, student_id: str) -> dict[str, Any] | None:
    s = conn.execute(
        "SELECT * FROM practice_sessions WHERE student_id = ? AND status = 'active' ORDER BY created_at DESC, id DESC LIMIT 1",
        (student_id,),
    ).fetchone()
    if s is None:
        return None
    answered, current, total = _session_progress(conn, s["id"])
    return {
        "id": s["id"],
        "grade": s["grade"],
        "subject": s["subject"],
        "topics": json.loads(s["topics_json"] or "[]"),
        "order": s["order_mode"],
        "total": total,
        "answered": answered,
        "remaining": total - answered,
        "currentSeq": current,
        "startedAt": s["started_at"],
        "lastActivityAt": s["last_activity_at"],
    }


def _session_attempt_payload(qrow: sqlite3.Row, chosen_id: str, is_correct: bool, answered: int, total: int, completed: bool) -> dict[str, Any]:
    return {
        "questionId": qrow["id"],
        "correct": is_correct,
        "chosenOptionId": chosen_id,
        "answerOptionId": qrow["answer"],
        "explanation": qrow["explanation"],
        "studyNote": qrow["study_note"],
        "contentVersion": qrow["content_hash"][:12],
        "progress": {"answered": answered, "total": total, "completed": completed},
    }


def submit_session_answer(conn: sqlite3.Connection, student_id: str, session_id: str, seq: int, option_id: str,
                          content_version: str | None = None, client_attempt_id: str | None = None) -> dict[str, Any]:
    """会话内提交一题：同一会话同一题只记一次分（重复提交 / 重试返回首次判分结果）。"""
    now_dt = datetime.now(timezone.utc).replace(microsecond=0)
    now = now_dt.isoformat()
    with transaction() as tx:
        s = tx.execute("SELECT * FROM practice_sessions WHERE id = ? AND student_id = ?", (session_id, student_id)).fetchone()
        if s is None:
            raise ApiError(404, "练习不存在")
        item = tx.execute("SELECT * FROM practice_session_items WHERE session_id = ? AND seq = ?", (session_id, seq)).fetchone()
        if item is None:
            raise ApiError(404, "题目不在本次练习中")
        qrow = tx.execute("SELECT * FROM questions WHERE id = ?", (item["question_id"],)).fetchone()
        if qrow is None:
            raise ApiError(404, "题目不存在")
        total = int(s["total"])
        # 已作答：无论重试多少次都只返回首次结果，不重复记分
        if item["answered_at"] is not None:
            answered, _, _ = _session_progress(tx, session_id)
            return _session_attempt_payload(qrow, item["chosen_id"], bool(item["is_correct"]), answered, total, s["status"] == "completed")
        if s["status"] != "active":
            raise ApiError(409, "本次练习已结束，不能再提交答案")
        # 幂等：同一 clientAttemptId 只记一次分
        if client_attempt_id:
            prev = tx.execute("SELECT * FROM attempts WHERE student_id = ? AND client_attempt_id = ?", (student_id, client_attempt_id)).fetchone()
            if prev is not None:
                if prev["question_id"] != item["question_id"] or prev["session_id"] != session_id:
                    raise ApiError(409, "clientAttemptId 已被其他题目使用")
                answered, _, _ = _session_progress(tx, session_id)
                return _session_attempt_payload(qrow, prev["chosen_id"], bool(prev["is_correct"]), answered, total, answered >= total)
        # 题目必须仍是已上架且内容版本与冻结时一致
        if qrow["published"] != 1 or qrow["review_status"] != "approved":
            raise ApiError(409, "本题已下架，本次练习无法继续，请返回首页重新开始")
        if item["content_hash"] != qrow["content_hash"]:
            raise ApiError(409, "本题内容已更新，本次练习无法继续，请返回首页重新开始")
        if content_version is not None and qrow["content_hash"][:12] != content_version:
            raise ApiError(409, "题目版本不一致，请刷新后重试")
        presented = [c["id"] for c in ordered_choices(qrow, student_id)]
        if option_id not in presented:
            raise ApiError(422, "选项不存在")
        correct = option_id == qrow["answer"]
        cur = tx.execute(
            """INSERT INTO attempts (student_id, question_id, content_hash, presented_ids, chosen_id, is_correct, client_attempt_id, session_id, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (student_id, qrow["id"], qrow["content_hash"], json.dumps(presented), option_id, int(correct), client_attempt_id, session_id, now),
        )
        attempt_id = cur.lastrowid
        tx.execute(
            "UPDATE practice_session_items SET answered_at = ?, chosen_id = ?, is_correct = ?, attempt_id = ? WHERE session_id = ? AND seq = ?",
            (now, option_id, int(correct), attempt_id, session_id, seq),
        )
        if correct:
            tx.execute("DELETE FROM mistakes WHERE student_id = ? AND question_id = ?", (student_id, qrow["id"]))
        else:
            tx.execute(
                """INSERT INTO mistakes (student_id, question_id, content_hash, wrong_count, created_at, updated_at)
                   VALUES (?,?,?,1,?,?)
                   ON CONFLICT(student_id, question_id) DO UPDATE SET
                     wrong_count = CASE WHEN mistakes.content_hash = excluded.content_hash THEN mistakes.wrong_count + 1 ELSE 1 END,
                     content_hash = excluded.content_hash,
                     updated_at = excluded.updated_at""",
                (student_id, qrow["id"], qrow["content_hash"], now, now),
            )
        answered, current, total_items = _session_progress(tx, session_id)
        completed = answered >= total_items
        active_ms = int(s["active_ms"] or 0) + _gap_ms(_parse_iso(s["last_activity_at"]), now_dt)
        if completed:
            tx.execute(
                "UPDATE practice_sessions SET active_ms = ?, last_activity_at = ?, completed_at = ?, status = 'completed' WHERE id = ?",
                (active_ms, now, now, session_id),
            )
        else:
            tx.execute("UPDATE practice_sessions SET active_ms = ?, last_activity_at = ? WHERE id = ?", (active_ms, now, session_id))
    return _session_attempt_payload(qrow, option_id, correct, answered, total_items, completed)


def abandon_session(conn: sqlite3.Connection, student_id: str, session_id: str) -> dict[str, Any]:
    """放弃未完成练习（已作答记录保留，不再出现在首页续练卡）。"""
    with transaction() as tx:
        s = tx.execute("SELECT * FROM practice_sessions WHERE id = ? AND student_id = ?", (session_id, student_id)).fetchone()
        if s is None:
            raise ApiError(404, "练习不存在")
        if s["status"] == "active":
            tx.execute("UPDATE practice_sessions SET status = 'abandoned' WHERE id = ?", (session_id,))
    return {"ok": True, "id": session_id, "status": "abandoned" if s["status"] == "active" else s["status"]}


def get_session_result(conn: sqlite3.Connection, student_id: str, session_id: str) -> dict[str, Any]:
    """答题完成结果页数据（全部由后端按已提交记录统计）。"""
    s = _session_row(conn, student_id, session_id)
    rows = conn.execute(
        """SELECT i.seq AS seq, i.answered_at AS answered_at, i.chosen_id AS chosen_id, i.is_correct AS is_correct,
                  q.id AS id, q.grade AS grade, q.subject AS subject, q.topic AS topic, q.prompt AS prompt,
                  q.choices_json AS choices_json, q.answer AS answer, q.explanation AS explanation,
                  q.study_note AS study_note, q.content_hash AS content_hash, q.published AS published,
                  q.review_status AS review_status
           FROM practice_session_items i JOIN questions q ON q.id = i.question_id
           WHERE i.session_id = ? ORDER BY i.seq""",
        (session_id,),
    ).fetchall()
    items: list[dict[str, Any]] = []
    topic_stats: dict[str, dict[str, Any]] = {}
    for r in rows:
        t = topic_stats.setdefault(r["topic"], {"topic": r["topic"], "total": 0, "answered": 0, "correct": 0, "wrong": 0, "unanswered": 0})
        t["total"] += 1
        if r["answered_at"] is None:
            t["unanswered"] += 1
        else:
            t["answered"] += 1
            if r["is_correct"]:
                t["correct"] += 1
            else:
                t["wrong"] += 1
        items.append({
            "seq": int(r["seq"]),
            "questionId": r["id"],
            "topic": r["topic"],
            "prompt": r["prompt"],
            "choices": ordered_choices(r, student_id),
            "answered": r["answered_at"] is not None,
            "chosenOptionId": r["chosen_id"],
            "answerOptionId": r["answer"],
            "isCorrect": bool(r["is_correct"]) if r["answered_at"] is not None else None,
            "explanation": r["explanation"],
            "studyNote": r["study_note"],
            "contentVersion": r["content_hash"][:12],
            "wrongAt": r["answered_at"] if r["answered_at"] is not None and not r["is_correct"] else None,
            "live": bool(r["published"] == 1 and r["review_status"] == "approved"),
        })
    topics = sorted(topic_stats.values(), key=lambda t: (-t["total"], t["topic"]))
    answered = sum(t["answered"] for t in topics)
    correct = sum(t["correct"] for t in topics)
    total = len(items)
    wrong = answered - correct
    if s["status"] == "completed":
        elapsed = int((s["active_ms"] or 0) // 1000)
    else:
        elapsed = int(s["active_ms"] or 0) // 1000 + _gap_ms(_parse_iso(s["last_activity_at"]), datetime.now(timezone.utc).replace(microsecond=0)) // 1000
    return {
        "sessionId": s["id"],
        "status": s["status"],
        "grade": s["grade"],
        "subject": s["subject"],
        "topics": json.loads(s["topics_json"] or "[]"),
        "order": s["order_mode"],
        "total": total,
        "answered": answered,
        "unanswered": total - answered,
        "correct": correct,
        "wrong": wrong,
        "accuracy": round(correct / answered, 4) if answered else 0.0,
        "elapsedSeconds": elapsed,
        "startedAt": s["started_at"],
        "completedAt": s["completed_at"],
        "topicStats": topics,
        "wrongItems": [
            {k: it[k] for k in ("seq", "questionId", "topic", "prompt", "choices", "chosenOptionId", "answerOptionId", "explanation", "studyNote", "contentVersion")}
            for it in items if it["answered"] and it["isCorrect"] is False
        ],
    }


def _note_preview(conn: sqlite3.Connection, grade: int, subject: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT topic, note, count FROM notes WHERE grade = ? AND subject = ? ORDER BY count DESC, topic, note LIMIT 1",
        (grade, subject),
    ).fetchone()
    return dict(row) if row is not None else None


def get_home(conn: sqlite3.Connection, student_id: str) -> dict[str, Any]:
    """学生首页只读汇总（不创建会话、不改学习数据）：偏好、题库口径、今日进度、未完成练习、新用户建议。"""
    prefs = resolve_prefs(conn, student_id)
    overview = get_overview(conn, student_id)
    catalog = get_catalog(conn)
    active = get_active_session(conn, student_id)
    has_records = overview["totals"]["attempts"] > 0
    notes_total = conn.execute("SELECT COUNT(*) AS c FROM notes").fetchone()["c"]
    payload: dict[str, Any] = {
        "needsOnboarding": prefs["step"] == "onboarding",
        "hasRecords": has_records,
        "prefs": None,
        "suggested": None,
        "catalog": catalog,
        "overview": overview,
        "activeSession": active,
        "notesTotal": notes_total,
        "suggestion": None,
    }
    if prefs["step"] == "onboarding":
        default = _default_target(conn)
        saved = prefs.get("saved")
        payload["suggested"] = saved if saved and _grade_subject_exists(conn, saved["grade"], saved["subject"]) else (
            {"grade": default[0], "subject": default[1]} if default else None
        )
        return payload
    g, sub = int(prefs["grade"]), str(prefs["subject"])
    payload["prefs"] = {"grade": g, "subject": sub, "source": prefs["step"], "updatedAt": prefs["updatedAt"]}
    available = _published_count(conn, g, sub)
    payload["suggestion"] = {
        "grade": g,
        "subject": sub,
        "available": available,
        "count": min(5, available),
        "note": _note_preview(conn, g, sub),
        "topicCount": conn.execute(
            f"SELECT COUNT(DISTINCT q.topic) AS c FROM questions q WHERE {PUBLISHED_SQL} AND q.grade = ? AND q.subject = ?", (g, sub)
        ).fetchone()["c"],
    }
    return payload


# ---------------------------------------------------------------- 后台

def _row_to_admin(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"], "grade": row["grade"], "subject": row["subject"], "topic": row["topic"],
        "prompt": row["prompt"], "choices": json.loads(row["choices_json"]), "answer": row["answer"],
        "explanation": row["explanation"], "studyNote": row["study_note"], "template": row["template"],
        "variant": row["variant"], "source": row["source"], "contentHash": row["content_hash"],
        "reviewStatus": row["review_status"], "reviewNote": row["review_note"], "reviewedAt": row["reviewed_at"],
        "published": bool(row["published"]), "updatedAt": row["updated_at"],
    }


def admin_summary(conn: sqlite3.Connection) -> dict[str, Any]:
    totals = {"total": 0, "pending": 0, "approved": 0, "rejected": 0, "published": 0}
    for r in conn.execute("SELECT review_status, published, COUNT(*) AS c FROM questions GROUP BY review_status, published").fetchall():
        totals["total"] += r["c"]
        totals[r["review_status"]] = totals.get(r["review_status"], 0) + r["c"]
        if r["published"] and r["review_status"] == "approved":
            totals["published"] += r["c"]
    groups = []
    for r in conn.execute(
        """SELECT grade, subject, COUNT(*) AS total,
                  SUM(CASE WHEN published = 1 AND review_status = 'approved' THEN 1 ELSE 0 END) AS published,
                  SUM(CASE WHEN review_status = 'pending' THEN 1 ELSE 0 END) AS pending,
                  SUM(CASE WHEN review_status = 'rejected' THEN 1 ELSE 0 END) AS rejected
           FROM questions GROUP BY grade, subject"""
    ).fetchall():
        groups.append(dict(r))
    groups.sort(key=lambda g: (g["grade"], subject_rank(g["subject"]), g["subject"]))
    # 优先复核口径：待审核且带审核备注（此前已有审核结论，退回待审后需优先人工复核）
    totals["pendingNote"] = conn.execute(
        "SELECT COUNT(*) AS c FROM questions WHERE review_status = 'pending' AND TRIM(COALESCE(review_note, '')) <> ''"
    ).fetchone()["c"]
    # 学习侧真实统计（仅管理员可见；口径与学生端 overview 一致，按本地日期）
    today = "date('now', 'localtime')"
    learning = {
        "users": conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'student'").fetchone()["c"],
        "usersToday": conn.execute(f"SELECT COUNT(*) AS c FROM users WHERE role = 'student' AND date(created_at, 'localtime') = {today}").fetchone()["c"],
        "activeToday": conn.execute(f"SELECT COUNT(DISTINCT student_id) AS c FROM attempts WHERE date(created_at, 'localtime') = {today}").fetchone()["c"],
        "attemptsToday": conn.execute(f"SELECT COUNT(*) AS c FROM attempts WHERE date(created_at, 'localtime') = {today}").fetchone()["c"],
        "attemptsTotal": conn.execute("SELECT COUNT(*) AS c FROM attempts").fetchone()["c"],
    }
    att = conn.execute("SELECT COALESCE(SUM(is_correct), 0) AS ok, COUNT(*) AS c FROM attempts").fetchone()
    learning["accuracy"] = round(att["ok"] * 100 / att["c"], 1) if att["c"] else 0.0
    return {"totals": totals, "groups": groups, "learning": learning}


def admin_batch_preview(conn: sqlite3.Connection, action: str, scope: dict[str, Any]) -> dict[str, Any]:
    """批量预检：返回与 admin_batch 的 UPDATE 口径一致的影响题数（只读，不写库）。"""
    if action not in ("approve_publish", "approve", "reject", "reset", "unpublish"):
        raise ApiError(422, "不支持的批量操作")
    where = ["1=1"]
    args: list[Any] = []
    if scope.get("ids"):
        ids = [str(i) for i in scope["ids"]]
        where.append(f"id IN ({','.join('?' * len(ids))})"); args.extend(ids)
    if scope.get("grade") is not None:
        where.append("grade = ?"); args.append(int(scope["grade"]))
    if scope.get("subject"):
        where.append("subject = ?"); args.append(str(scope["subject"]))
    if scope.get("topic"):
        where.append("topic = ?"); args.append(str(scope["topic"]))
    clause = " AND ".join(where)
    if action in ("approve_publish", "approve"):
        clause += " AND review_status <> 'rejected'"
    total = conn.execute(f"SELECT COUNT(*) AS c FROM questions WHERE {clause}", args).fetchone()["c"]
    return {"action": action, "scope": scope, "affected": total}


def admin_list_questions(conn: sqlite3.Connection, *, grade: int | None, subject: str | None, review_status: str | None,
                         published: bool | None, keyword: str | None, page: int, page_size: int) -> dict[str, Any]:
    where = ["1=1"]
    args: list[Any] = []
    if grade is not None:
        where.append("grade = ?"); args.append(grade)
    if subject:
        where.append("subject = ?"); args.append(subject)
    if review_status:
        where.append("review_status = ?"); args.append(review_status)
    if published is not None:
        where.append("published = ?"); args.append(int(published))
    if keyword:
        where.append("(id LIKE ? OR prompt LIKE ? OR topic LIKE ?)")
        like = f"%{keyword}%"
        args.extend([like, like, like])
    clause = " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) AS c FROM questions WHERE {clause}", args).fetchone()["c"]
    page = max(1, page)
    page_size = min(100, max(1, page_size))
    rows = conn.execute(
        f"""SELECT * FROM questions WHERE {clause}
            ORDER BY CASE review_status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, grade, subject, id
            LIMIT ? OFFSET ?""",
        args + [page_size, (page - 1) * page_size],
    ).fetchall()
    return {"total": total, "page": page, "pageSize": page_size, "items": [_row_to_admin(r) for r in rows]}


def admin_review(conn: sqlite3.Connection, question_id: str, action: str, note: str, actor: str = "admin") -> dict[str, Any]:
    if action not in ("approve", "reject", "reset"):
        raise ApiError(422, "action 只能是 approve / reject / reset")
    now = now_iso()
    with transaction() as tx:
        row = tx.execute("SELECT id, published FROM questions WHERE id = ?", (question_id,)).fetchone()
        if row is None:
            raise ApiError(404, "题目不存在")
        if action == "approve":
            tx.execute("UPDATE questions SET review_status='approved', review_note=?, reviewed_at=?, updated_at=? WHERE id=?", (note, now, now, question_id))
        elif action == "reject":
            tx.execute("UPDATE questions SET review_status='rejected', review_note=?, reviewed_at=?, published=0, updated_at=? WHERE id=?", (note, now, now, question_id))
        else:
            tx.execute("UPDATE questions SET review_status='pending', review_note=?, reviewed_at=NULL, published=0, updated_at=? WHERE id=?", (note, now, question_id))
        _log(tx, question_id, "review_" + action, actor or "admin", note)
    return _row_to_admin(conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone())


def admin_publish(conn: sqlite3.Connection, question_id: str, published: bool, actor: str = "admin") -> dict[str, Any]:
    now = now_iso()
    with transaction() as tx:
        row = tx.execute("SELECT id, review_status FROM questions WHERE id = ?", (question_id,)).fetchone()
        if row is None:
            raise ApiError(404, "题目不存在")
        if published and row["review_status"] != "approved":
            raise ApiError(409, "需先审核通过才能上架")
        tx.execute("UPDATE questions SET published=?, updated_at=? WHERE id=?", (int(published), now, question_id))
        _log(tx, question_id, "publish" if published else "unpublish", actor or "admin", "")
    return _row_to_admin(conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone())


def admin_batch(conn: sqlite3.Connection, action: str, scope: dict[str, Any], note: str = "", actor: str = "admin") -> dict[str, Any]:
    """按条件批量处理。scope 支持 grade / subject / topic / ids / all，至少给出一项。"""
    if action not in ("approve_publish", "approve", "reject", "reset", "unpublish"):
        raise ApiError(422, "不支持的批量操作")
    where = ["1=1"]
    args: list[Any] = []
    if scope.get("ids"):
        ids = [str(i) for i in scope["ids"]]
        where.append(f"id IN ({','.join('?' * len(ids))})"); args.extend(ids)
    if scope.get("grade") is not None:
        where.append("grade = ?"); args.append(int(scope["grade"]))
    if scope.get("subject"):
        where.append("subject = ?"); args.append(str(scope["subject"]))
    if scope.get("topic"):
        where.append("topic = ?"); args.append(str(scope["topic"]))
    if not scope.get("ids") and scope.get("grade") is None and not scope.get("subject") and not scope.get("topic"):
        if not scope.get("all"):
            raise ApiError(422, "批量操作必须指定范围（年级/学科/知识点/题号或 all=true）")
    clause = " AND ".join(where)
    now = now_iso()
    with transaction() as tx:
        if action == "approve_publish":
            cur = tx.execute(
                f"UPDATE questions SET review_status='approved', published=1, reviewed_at=COALESCE(reviewed_at, ?), review_note=CASE WHEN ?<>'' THEN ? ELSE review_note END, updated_at=? WHERE {clause} AND review_status <> 'rejected'",
                [now, note, note, now] + args,
            )
        elif action == "approve":
            cur = tx.execute(f"UPDATE questions SET review_status='approved', reviewed_at=COALESCE(reviewed_at, ?), review_note=CASE WHEN ?<>'' THEN ? ELSE review_note END, updated_at=? WHERE {clause} AND review_status <> 'rejected'", [now, note, note, now] + args)
        elif action == "reject":
            cur = tx.execute(f"UPDATE questions SET review_status='rejected', published=0, review_note=?, reviewed_at=?, updated_at=? WHERE {clause}", [note, now, now] + args)
        elif action == "reset":
            cur = tx.execute(f"UPDATE questions SET review_status='pending', published=0, reviewed_at=NULL, updated_at=? WHERE {clause}", [now] + args)
        else:  # unpublish
            cur = tx.execute(f"UPDATE questions SET published=0, updated_at=? WHERE {clause}", [now] + args)
        count = cur.rowcount
        _log(tx, None, "batch_" + action, actor or "admin", note, json.dumps({"scope": scope, "count": count}, ensure_ascii=False))
    return {"action": action, "affected": count}


def admin_logs(conn: sqlite3.Connection, limit: int = 30) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT id, question_id, action, actor, note, detail, created_at FROM review_log ORDER BY id DESC LIMIT ?", (min(200, max(1, limit)),)).fetchall()
    return [dict(r) for r in rows]

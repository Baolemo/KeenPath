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
from datetime import date, timedelta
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
    return {"totals": totals, "groups": groups}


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

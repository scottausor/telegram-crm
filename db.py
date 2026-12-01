"""SQLite storage for the CRM: users -> companies -> projects -> tasks.

All rows are scoped to a Telegram chat_id, so one bot instance can serve
several people with fully separated data.
Datetimes are stored as naive local time, ISO format "YYYY-MM-DD HH:MM".
"""
import sqlite3
from datetime import datetime, timedelta

from config import DB_PATH

DT_FMT = "%Y-%m-%d %H:%M"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                chat_id    INTEGER PRIMARY KEY,
                name       TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS companies (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL REFERENCES users(chat_id),
                name    TEXT NOT NULL,
                UNIQUE (chat_id, name COLLATE NOCASE)
            );
            CREATE TABLE IF NOT EXISTS projects (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
                name       TEXT NOT NULL,
                UNIQUE (company_id, name COLLATE NOCASE)
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id      INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                title           TEXT NOT NULL,
                due_at          TEXT,
                status          TEXT NOT NULL DEFAULT 'open',
                created_at      TEXT NOT NULL,
                done_at         TEXT,
                remind_24h_sent INTEGER NOT NULL DEFAULT 0,
                remind_due_sent INTEGER NOT NULL DEFAULT 0
            );
            """
        )


def _now() -> str:
    return datetime.now().strftime(DT_FMT)


# ---------- users ----------

def upsert_user(chat_id: int, name: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO users (chat_id, name, created_at) VALUES (?, ?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET name = excluded.name",
            (chat_id, name, _now()),
        )


def all_chat_ids() -> list[int]:
    with get_conn() as conn:
        return [r["chat_id"] for r in conn.execute("SELECT chat_id FROM users")]


def list_users() -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute("SELECT * FROM users ORDER BY created_at").fetchall()


# ---------- companies ----------

def add_company(chat_id: int, name: str) -> sqlite3.Row | None:
    """Returns the new row, or None if a company with that name exists."""
    try:
        with get_conn() as conn:
            cur = conn.execute(
                "INSERT INTO companies (chat_id, name) VALUES (?, ?)",
                (chat_id, name.strip()),
            )
            return conn.execute(
                "SELECT * FROM companies WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
    except sqlite3.IntegrityError:
        return None


def list_companies(chat_id: int) -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM companies WHERE chat_id = ? ORDER BY name COLLATE NOCASE",
            (chat_id,),
        ).fetchall()


def get_company(chat_id: int, company_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM companies WHERE id = ? AND chat_id = ?",
            (company_id, chat_id),
        ).fetchone()


def find_company(chat_id: int, query: str) -> list[sqlite3.Row]:
    """Exact (case-insensitive) match first, otherwise substring matches."""
    with get_conn() as conn:
        exact = conn.execute(
            "SELECT * FROM companies WHERE chat_id = ? AND name = ? COLLATE NOCASE",
            (chat_id, query.strip()),
        ).fetchall()
        if exact:
            return exact
        return conn.execute(
            "SELECT * FROM companies WHERE chat_id = ? AND name LIKE ? COLLATE NOCASE "
            "ORDER BY name",
            (chat_id, f"%{query.strip()}%"),
        ).fetchall()


# ---------- projects ----------

def add_project(company_id: int, name: str) -> sqlite3.Row | None:
    try:
        with get_conn() as conn:
            cur = conn.execute(
                "INSERT INTO projects (company_id, name) VALUES (?, ?)",
                (company_id, name.strip()),
            )
            return conn.execute(
                "SELECT * FROM projects WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
    except sqlite3.IntegrityError:
        return None


def list_projects(company_id: int) -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM projects WHERE company_id = ? ORDER BY name COLLATE NOCASE",
            (company_id,),
        ).fetchall()


def get_project(chat_id: int, project_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute(
            "SELECT p.*, c.name AS company_name FROM projects p "
            "JOIN companies c ON c.id = p.company_id "
            "WHERE p.id = ? AND c.chat_id = ?",
            (project_id, chat_id),
        ).fetchone()


def find_project(company_id: int, query: str) -> list[sqlite3.Row]:
    with get_conn() as conn:
        exact = conn.execute(
            "SELECT * FROM projects WHERE company_id = ? AND name = ? COLLATE NOCASE",
            (company_id, query.strip()),
        ).fetchall()
        if exact:
            return exact
        return conn.execute(
            "SELECT * FROM projects WHERE company_id = ? AND name LIKE ? COLLATE NOCASE "
            "ORDER BY name",
            (company_id, f"%{query.strip()}%"),
        ).fetchall()


# ---------- tasks ----------

_TASK_SELECT = (
    "SELECT t.*, p.name AS project_name, c.name AS company_name, c.chat_id AS chat_id "
    "FROM tasks t "
    "JOIN projects p ON p.id = t.project_id "
    "JOIN companies c ON c.id = p.company_id "
)


def add_task(project_id: int, title: str, due_at: datetime | None) -> sqlite3.Row:
    due = due_at.strftime(DT_FMT) if due_at else None
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (project_id, title, due_at, created_at) VALUES (?, ?, ?, ?)",
            (project_id, title.strip(), due, _now()),
        )
        return conn.execute(
            _TASK_SELECT + "WHERE t.id = ?", (cur.lastrowid,)
        ).fetchone()


def get_task(chat_id: int, task_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute(
            _TASK_SELECT + "WHERE t.id = ? AND c.chat_id = ?", (task_id, chat_id)
        ).fetchone()


def open_tasks(chat_id: int, company_id: int | None = None) -> list[sqlite3.Row]:
    sql = _TASK_SELECT + "WHERE c.chat_id = ? AND t.status = 'open' "
    params: list = [chat_id]
    if company_id is not None:
        sql += "AND c.id = ? "
        params.append(company_id)
    sql += (
        "ORDER BY c.name COLLATE NOCASE, p.name COLLATE NOCASE, "
        "t.due_at IS NULL, t.due_at"
    )
    with get_conn() as conn:
        return conn.execute(sql, params).fetchall()


def due_tasks(chat_id: int, horizon: datetime) -> list[sqlite3.Row]:
    """Open tasks that are overdue or due before `horizon`, soonest first."""
    with get_conn() as conn:
        return conn.execute(
            _TASK_SELECT
            + "WHERE c.chat_id = ? AND t.status = 'open' AND t.due_at IS NOT NULL "
            "AND t.due_at <= ? ORDER BY t.due_at",
            (chat_id, horizon.strftime(DT_FMT)),
        ).fetchall()


def complete_task(chat_id: int, task_id: int) -> sqlite3.Row | None:
    task = get_task(chat_id, task_id)
    if task is None or task["status"] != "open":
        return None
    with get_conn() as conn:
        conn.execute(
            "UPDATE tasks SET status = 'done', done_at = ? WHERE id = ?",
            (_now(), task_id),
        )
    return get_task(chat_id, task_id)


def delete_task(chat_id: int, task_id: int) -> bool:
    task = get_task(chat_id, task_id)
    if task is None:
        return False
    with get_conn() as conn:
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    return True


def reschedule_task(chat_id: int, task_id: int, due_at: datetime) -> sqlite3.Row | None:
    task = get_task(chat_id, task_id)
    if task is None:
        return None
    with get_conn() as conn:
        conn.execute(
            "UPDATE tasks SET due_at = ?, remind_24h_sent = 0, remind_due_sent = 0 "
            "WHERE id = ?",
            (due_at.strftime(DT_FMT), task_id),
        )
    return get_task(chat_id, task_id)


def reopen_task(chat_id: int, task_id: int) -> sqlite3.Row | None:
    task = get_task(chat_id, task_id)
    if task is None or task["status"] != "done":
        return None
    with get_conn() as conn:
        conn.execute(
            "UPDATE tasks SET status = 'open', done_at = NULL, "
            "remind_24h_sent = 0, remind_due_sent = 0 WHERE id = ?",
            (task_id,),
        )
    return get_task(chat_id, task_id)


def recent_done(chat_id: int, limit: int = 10) -> list[sqlite3.Row]:
    with get_conn() as conn:
        return conn.execute(
            _TASK_SELECT
            + "WHERE c.chat_id = ? AND t.status = 'done' ORDER BY t.done_at DESC LIMIT ?",
            (chat_id, limit),
        ).fetchall()


def delete_project(chat_id: int, project_id: int) -> bool:
    if get_project(chat_id, project_id) is None:
        return False
    with get_conn() as conn:
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    return True


def delete_company(chat_id: int, company_id: int) -> bool:
    if get_company(chat_id, company_id) is None:
        return False
    with get_conn() as conn:
        conn.execute("DELETE FROM companies WHERE id = ?", (company_id,))
    return True


# ---------- reminders ----------

def tasks_needing_reminder(now: datetime) -> tuple[list[sqlite3.Row], list[sqlite3.Row]]:
    """Returns (due_now, due_within_24h) open tasks whose reminder wasn't sent yet."""
    now_s = now.strftime(DT_FMT)
    soon_s = (now + timedelta(hours=24)).strftime(DT_FMT)
    with get_conn() as conn:
        due_now = conn.execute(
            _TASK_SELECT
            + "WHERE t.status = 'open' AND t.due_at IS NOT NULL "
            "AND t.due_at <= ? AND t.remind_due_sent = 0",
            (now_s,),
        ).fetchall()
        due_soon = conn.execute(
            _TASK_SELECT
            + "WHERE t.status = 'open' AND t.due_at IS NOT NULL "
            "AND t.due_at > ? AND t.due_at <= ? AND t.remind_24h_sent = 0",
            (now_s, soon_s),
        ).fetchall()
    return due_now, due_soon


def mark_reminded(task_id: int, *, due: bool) -> None:
    col = "remind_due_sent" if due else "remind_24h_sent"
    with get_conn() as conn:
        # A "due" reminder supersedes the 24h one.
        if due:
            conn.execute(
                "UPDATE tasks SET remind_due_sent = 1, remind_24h_sent = 1 WHERE id = ?",
                (task_id,),
            )
        else:
            conn.execute(f"UPDATE tasks SET {col} = 1 WHERE id = ?", (task_id,))

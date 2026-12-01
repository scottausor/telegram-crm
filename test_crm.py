"""Smoke tests for the storage layer and date parsing. Run: python test_crm.py"""
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import db

db.DB_PATH = Path(tempfile.mkdtemp()) / "test_crm.db"

from dates import fmt_due, parse_due  # noqa: E402


def test_dates():
    now = datetime.now()
    assert parse_due("skip") is None
    assert parse_due("none") is None

    d = parse_due("2h")
    assert timedelta(minutes=119) < (d - now) < timedelta(minutes=121)

    d = parse_due("3d")
    assert timedelta(days=2, hours=23) < (d - now) < timedelta(days=3, hours=1)

    d = parse_due("tomorrow 5pm")
    assert d.date() == (now + timedelta(days=1)).date() and d.hour == 17

    d = parse_due("friday")
    assert d > now and d.weekday() == 4 and d.hour == 9  # date-only defaults to 09:00

    d = parse_due("18/09")  # day-first
    assert d.day == 18 and d.month == 9 and d > now

    try:
        parse_due("blorp")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
    print("dates OK")


def test_db():
    db.init_db()
    db.upsert_user(111, "Scott")
    db.upsert_user(222, "Friend")

    acme = db.add_company(111, "Acme")
    assert acme is not None
    assert db.add_company(111, "acme") is None  # duplicate, case-insensitive
    assert db.add_company(222, "Acme") is not None  # same name ok for another user

    refi = db.add_project(acme["id"], "Refinancing")
    assert db.add_project(acme["id"], "refinancing") is None

    due = datetime.now() + timedelta(hours=3)
    t = db.add_task(refi["id"], "Send term sheet", due)
    assert t["company_name"] == "Acme" and t["project_name"] == "Refinancing"
    t2 = db.add_task(refi["id"], "No-deadline task", None)

    # user isolation
    assert db.get_task(222, t["id"]) is None
    assert db.open_tasks(222) == []

    assert len(db.open_tasks(111)) == 2
    assert [x["id"] for x in db.due_tasks(111, datetime.now() + timedelta(days=1))] == [t["id"]]

    # reminders: due in 3h -> 24h reminder pending, not the due one
    due_now, due_soon = db.tasks_needing_reminder(datetime.now())
    assert [x["id"] for x in due_soon] == [t["id"]] and due_now == []
    db.mark_reminded(t["id"], due=False)
    assert db.tasks_needing_reminder(datetime.now())[1] == []
    # once overdue -> due reminder fires
    due_now, _ = db.tasks_needing_reminder(datetime.now() + timedelta(hours=4))
    assert [x["id"] for x in due_now] == [t["id"]]

    # snooze re-arms reminders
    db.mark_reminded(t["id"], due=True)
    db.reschedule_task(111, t["id"], datetime.now() + timedelta(days=2))
    fresh = db.get_task(111, t["id"])
    assert fresh["remind_due_sent"] == 0 and fresh["remind_24h_sent"] == 0

    assert db.complete_task(111, t["id"])["status"] == "done"
    assert db.complete_task(111, t["id"]) is None  # already done
    assert db.delete_task(111, t2["id"])
    assert db.open_tasks(111) == []

    # fuzzy matching
    assert db.find_company(111, "acm")[0]["name"] == "Acme"
    assert fmt_due(None) == "no deadline"
    print("db OK")


def test_web():
    import web

    client = web.app.test_client()

    # fresh db from test_db: user 111 has Acme but no open tasks left
    page = client.get("/").data.decode()
    assert "CRM dashboard" in page and "Acme" in page

    # create company, project and a task via the forms
    client.post("/company", data={"u": 111, "name": "Globex"})
    page = client.get("/?u=111").data.decode()
    assert "Globex" in page
    globex = db.find_company(111, "Globex")[0]

    client.post("/project", data={"u": 111, "company_id": globex["id"], "name": "Expansion"})
    proj = db.find_project(globex["id"], "Expansion")[0]

    client.post(
        "/task",
        data={"u": 111, "project_id": proj["id"], "title": "Kickoff call", "due": "2d"},
    )
    tasks = db.open_tasks(111)
    assert [t["title"] for t in tasks] == ["Kickoff call"]
    page = client.get("/?u=111").data.decode()
    assert "Kickoff call" in page

    # user isolation in the web layer too
    page = client.get("/?u=222").data.decode()
    assert "Globex" not in page and "Kickoff call" not in page

    # complete + reopen + snooze + delete round-trip
    tid = tasks[0]["id"]
    client.post(f"/task/{tid}/done", data={"u": 111})
    assert db.get_task(111, tid)["status"] == "done"
    client.post(f"/task/{tid}/reopen", data={"u": 111})
    assert db.get_task(111, tid)["status"] == "open"
    client.post(f"/task/{tid}/snooze", data={"u": 111, "due": "1w"})
    assert db.get_task(111, tid)["remind_24h_sent"] == 0
    client.post(f"/task/{tid}/delete", data={"u": 111})
    assert db.get_task(111, tid) is None

    # local (web-only) workspace gets a non-Telegram id <= 0
    client.post("/workspace", data={"name": "Web only"})
    assert min(db.all_chat_ids()) <= 0
    print("web OK")


if __name__ == "__main__":
    test_dates()
    test_db()
    test_web()
    print("All tests passed.")

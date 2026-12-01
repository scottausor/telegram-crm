"""Local web dashboard over the same crm.db the Telegram bot uses.

Completely independent of the bot: works with the bot stopped, and with any
bot token. Data is per user (workspace); the bot's /start creates a workspace
keyed by Telegram chat id, and the dashboard can also create local ones.

Run with:  python web.py   (serves http://127.0.0.1:<WEB_PORT>, local only)
"""
import logging
import os
from datetime import datetime, timedelta

from flask import Flask, abort, flash, redirect, render_template, request, url_for

import config
import db
from dates import fmt_delta, fmt_due, parse_due, parse_stored

app = Flask(__name__)
app.secret_key = os.urandom(16)  # only used for flash messages, local app

app.jinja_env.globals["fmt_due"] = fmt_due


def _current_user() -> tuple[int | None, list]:
    users = db.list_users()
    raw = request.args.get("u", request.form.get("u", ""))
    if raw:
        try:
            uid = int(raw)
            if any(x["chat_id"] == uid for x in users):
                return uid, users
        except ValueError:
            pass
    return (users[0]["chat_id"] if users else None), users


def _back(chat_id: int):
    return redirect(url_for("dashboard", u=chat_id))


def _require_user() -> int:
    chat_id, _ = _current_user()
    if chat_id is None:
        abort(400, "No workspace yet")
    return chat_id


@app.get("/")
def dashboard():
    chat_id, users = _current_user()
    if chat_id is None:
        return render_template("dashboard.html", no_workspace=True, users=[])

    now = datetime.now()
    open_tasks = db.open_tasks(chat_id)
    overdue_ids = set()
    soon_ids = set()
    for t in open_tasks:
        if t["due_at"]:
            due = parse_stored(t["due_at"])
            if due < now:
                overdue_ids.add(t["id"])
            elif due <= now + timedelta(days=7):
                soon_ids.add(t["id"])

    # Companies tree, including empty companies/projects
    tree = []
    tasks_by_project: dict[int, list] = {}
    for t in open_tasks:
        tasks_by_project.setdefault(t["project_id"], []).append(t)
    for c in db.list_companies(chat_id):
        projects = [
            {"row": p, "tasks": tasks_by_project.get(p["id"], [])}
            for p in db.list_projects(c["id"])
        ]
        tree.append({"row": c, "projects": projects})

    due_list = sorted(
        (t for t in open_tasks if t["id"] in overdue_ids or t["id"] in soon_ids),
        key=lambda t: t["due_at"],
    )

    return render_template(
        "dashboard.html",
        no_workspace=False,
        users=users,
        chat_id=chat_id,
        user_name=next((u["name"] or str(u["chat_id"])) for u in users if u["chat_id"] == chat_id),
        stats={
            "open": len(open_tasks),
            "overdue": len(overdue_ids),
            "week": len(soon_ids),
            "companies": len(tree),
        },
        due_list=due_list,
        overdue_ids=overdue_ids,
        tree=tree,
        done_list=db.recent_done(chat_id),
    )


@app.post("/workspace")
def create_workspace():
    name = request.form.get("name", "").strip() or "Local workspace"
    # Local (non-Telegram) workspaces get ids <= 0 so they never collide
    # with Telegram chat ids.
    existing = [u["chat_id"] for u in db.list_users()]
    new_id = min([1] + existing) - 1
    db.upsert_user(new_id, name)
    flash(f"Workspace “{name}” created. Note: Telegram reminders only apply to "
          "workspaces created by messaging the bot (/start).")
    return _back(new_id)


@app.post("/company")
def add_company():
    chat_id = _require_user()
    name = request.form.get("name", "").strip()
    if name and db.add_company(chat_id, name) is None:
        flash(f"Company “{name}” already exists.")
    return _back(chat_id)


@app.post("/company/<int:company_id>/delete")
def delete_company(company_id: int):
    chat_id = _require_user()
    db.delete_company(chat_id, company_id)
    return _back(chat_id)


@app.post("/project")
def add_project():
    chat_id = _require_user()
    name = request.form.get("name", "").strip()
    company = db.get_company(chat_id, int(request.form["company_id"]))
    if company is None:
        abort(404)
    if name and db.add_project(company["id"], name) is None:
        flash(f"Project “{name}” already exists under {company['name']}.")
    return _back(chat_id)


@app.post("/project/<int:project_id>/delete")
def delete_project(project_id: int):
    chat_id = _require_user()
    db.delete_project(chat_id, project_id)
    return _back(chat_id)


@app.post("/task")
def add_task():
    chat_id = _require_user()
    project = db.get_project(chat_id, int(request.form["project_id"]))
    if project is None:
        abort(404)
    title = request.form.get("title", "").strip()
    if not title:
        return _back(chat_id)
    due = None
    due_text = request.form.get("due", "").strip()
    if due_text:
        try:
            due = parse_due(due_text)
        except ValueError as e:
            flash(str(e))
            return _back(chat_id)
    db.add_task(project["id"], title, due)
    return _back(chat_id)


@app.post("/task/<int:task_id>/done")
def task_done(task_id: int):
    chat_id = _require_user()
    db.complete_task(chat_id, task_id)
    return _back(chat_id)


@app.post("/task/<int:task_id>/reopen")
def task_reopen(task_id: int):
    chat_id = _require_user()
    db.reopen_task(chat_id, task_id)
    return _back(chat_id)


@app.post("/task/<int:task_id>/delete")
def task_delete(task_id: int):
    chat_id = _require_user()
    db.delete_task(chat_id, task_id)
    return _back(chat_id)


@app.post("/task/<int:task_id>/snooze")
def task_snooze(task_id: int):
    chat_id = _require_user()
    text = request.form.get("due", "").strip()
    if text:
        try:
            due = parse_due(text)
            if due is None:
                raise ValueError("Give a new deadline, e.g. 2d or friday")
            db.reschedule_task(chat_id, task_id, due)
        except ValueError as e:
            flash(str(e))
    return _back(chat_id)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    db.init_db()
    print(f"CRM dashboard -> http://127.0.0.1:{config.WEB_PORT}")
    app.run(host="127.0.0.1", port=config.WEB_PORT, debug=False)


if __name__ == "__main__":
    main()

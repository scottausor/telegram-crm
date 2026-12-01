"""Scheduled jobs: deadline reminders and the morning digest."""
import html
import logging
from datetime import datetime, timedelta

from telegram.constants import ParseMode
from telegram.ext import ContextTypes

import db
from dates import fmt_due, parse_stored

log = logging.getLogger(__name__)


def _line(task) -> str:
    return (
        f"#{task['id']} {html.escape(task['title'])}\n"
        f"      {html.escape(task['company_name'])} / {html.escape(task['project_name'])}"
        f" — {fmt_due(task['due_at'])}"
    )


async def _send(context: ContextTypes.DEFAULT_TYPE, chat_id: int, text: str) -> None:
    try:
        await context.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)
    except Exception:
        log.exception("Failed to send reminder to chat %s", chat_id)


async def check_reminders(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Runs every few minutes; sends 'due now' and 'due in <24h' alerts once each."""
    due_now, due_soon = db.tasks_needing_reminder(datetime.now())

    for task in due_now:
        await _send(
            context,
            task["chat_id"],
            f"⏰ <b>Task due now</b>\n{_line(task)}\n\n"
            f"/done_{task['id']} when finished, or /snooze {task['id']} 1d",
        )
        db.mark_reminded(task["id"], due=True)

    for task in due_soon:
        await _send(
            context,
            task["chat_id"],
            f"🔔 <b>Due within 24h</b>\n{_line(task)}",
        )
        db.mark_reminded(task["id"], due=False)


async def daily_digest(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Morning summary per user: overdue tasks + everything due today."""
    end_of_day = datetime.now().replace(hour=23, minute=59)
    for chat_id in db.all_chat_ids():
        tasks = db.due_tasks(chat_id, end_of_day)
        if not tasks:
            continue
        now = datetime.now()
        overdue = [t for t in tasks if parse_stored(t["due_at"]) < now]
        today = [t for t in tasks if parse_stored(t["due_at"]) >= now]
        parts = ["☀️ <b>Good morning — today's agenda</b>"]
        if overdue:
            parts.append("\n🔴 <b>Overdue</b>")
            parts += [_line(t) for t in overdue]
        if today:
            parts.append("\n🗓 <b>Due today</b>")
            parts += [_line(t) for t in today]
        await _send(context, chat_id, "\n".join(parts))

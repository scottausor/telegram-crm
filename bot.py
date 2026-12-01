"""Personal CRM Telegram bot: companies -> projects -> tasks with deadlines.

Run with:  python bot.py
"""
import html
import logging
import re
import sys
import time as time_module
import warnings
from datetime import datetime, time, timedelta

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import InvalidToken, NetworkError
from telegram.warnings import PTBUserWarning
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

import config
import db
from dates import fmt_due, parse_due
from reminders import check_reminders, daily_digest

logging.basicConfig(
    format="%(asctime)s %(name)s %(levelname)s %(message)s", level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)

# The /add conversation mixes button and text steps on purpose; the tracking
# limitation this warns about doesn't affect it.
warnings.filterwarnings("ignore", category=PTBUserWarning)

PICK_CO, NEW_CO, PICK_PR, NEW_PR, TITLE, DUE = range(6)

HELP = (
    "<b>Your CRM commands</b>\n\n"
    "📋 <b>Set up</b>\n"
    "/addco &lt;name&gt; — add a company\n"
    "/addproj &lt;company&gt; | &lt;project&gt; — add a project\n"
    "/companies — list companies &amp; projects\n\n"
    "✅ <b>Tasks</b>\n"
    "/add — add a task (guided, with buttons)\n"
    "/quick &lt;company&gt; | &lt;project&gt; | &lt;task&gt; | &lt;due&gt; — one-line add\n"
    "/tasks [company] — open tasks, grouped\n"
    "/due [days] — what's overdue / coming up (default 7 days)\n"
    "/done &lt;id&gt; — mark a task done\n"
    "/snooze &lt;id&gt; &lt;when&gt; — push a deadline (e.g. /snooze 12 2d)\n"
    "/del &lt;id&gt; — delete a task\n\n"
    "Deadlines understand plain words: <i>friday</i>, <i>tomorrow 5pm</i>, "
    "<i>18/09</i>, <i>in 2 hours</i>, <i>2d</i>, <i>1w</i>…\n"
    "You'll get a reminder 24h before each deadline, one when it's due, "
    "and a morning digest."
)


def esc(text: str) -> str:
    return html.escape(str(text))


def task_line(task, *, with_context: bool = True) -> str:
    ctx = f" — {esc(task['company_name'])} / {esc(task['project_name'])}" if with_context else ""
    return f"#{task['id']} {esc(task['title'])}{ctx}\n      🕑 {fmt_due(task['due_at'])}"


async def reply(update: Update, text: str, **kwargs) -> None:
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.HTML, **kwargs
    )


# ---------- basic commands ----------

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    db.upsert_user(update.effective_chat.id, user.full_name if user else "")
    await reply(
        update,
        f"👋 Hi {esc(user.first_name if user else 'there')}! "
        "I keep track of your counterparties, projects and deadlines.\n\n" + HELP,
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, HELP)


async def cmd_addco(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    name = " ".join(context.args).strip()
    if not name:
        await reply(update, "Usage: /addco Company Name")
        return
    db.upsert_user(update.effective_chat.id, update.effective_user.full_name)
    row = db.add_company(update.effective_chat.id, name)
    if row is None:
        await reply(update, f"⚠️ Company <b>{esc(name)}</b> already exists.")
    else:
        await reply(
            update,
            f"🏢 Added company <b>{esc(name)}</b>.\n"
            f"Add a project with: /addproj {esc(name)} | Project name",
        )


async def cmd_addproj(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = " ".join(context.args)
    parts = [p.strip() for p in re.split(r"[|/]", text, maxsplit=1)]
    if len(parts) != 2 or not all(parts):
        await reply(update, "Usage: /addproj Company | Project name")
        return
    company = _resolve_company(update.effective_chat.id, parts[0])
    if isinstance(company, str):
        await reply(update, company)
        return
    row = db.add_project(company["id"], parts[1])
    if row is None:
        await reply(
            update,
            f"⚠️ Project <b>{esc(parts[1])}</b> already exists under "
            f"<b>{esc(company['name'])}</b>.",
        )
    else:
        await reply(
            update,
            f"📁 Added project <b>{esc(parts[1])}</b> under <b>{esc(company['name'])}</b>.",
        )


async def cmd_companies(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    companies = db.list_companies(chat_id)
    if not companies:
        await reply(update, "No companies yet. Start with /addco Company Name")
        return
    open_by_project: dict[int, int] = {}
    for t in db.open_tasks(chat_id):
        open_by_project[t["project_id"]] = open_by_project.get(t["project_id"], 0) + 1
    lines = []
    for c in companies:
        lines.append(f"🏢 <b>{esc(c['name'])}</b>")
        projects = db.list_projects(c["id"])
        if not projects:
            lines.append("      <i>(no projects yet)</i>")
        for p in projects:
            n = open_by_project.get(p["id"], 0)
            suffix = f" — {n} open task{'s' if n != 1 else ''}" if n else ""
            lines.append(f"      📁 {esc(p['name'])}{suffix}")
    await reply(update, "\n".join(lines))


# ---------- resolving names ----------

def _resolve_company(chat_id: int, query: str):
    """Returns a company row, or an error message string."""
    matches = db.find_company(chat_id, query)
    if not matches:
        names = ", ".join(esc(c["name"]) for c in db.list_companies(chat_id))
        return (
            f"❓ No company matching <b>{esc(query)}</b>."
            + (f"\nYou have: {names}" if names else "\nAdd one with /addco Name")
        )
    if len(matches) > 1:
        names = ", ".join(esc(c["name"]) for c in matches)
        return f"❓ <b>{esc(query)}</b> matches several companies: {names}. Be more specific."
    return matches[0]


def _resolve_project(company, query: str):
    matches = db.find_project(company["id"], query)
    if not matches:
        names = ", ".join(esc(p["name"]) for p in db.list_projects(company["id"]))
        return (
            f"❓ No project matching <b>{esc(query)}</b> under <b>{esc(company['name'])}</b>."
            + (f"\nIt has: {names}" if names else "\nAdd one with /addproj")
        )
    if len(matches) > 1:
        names = ", ".join(esc(p["name"]) for p in matches)
        return f"❓ <b>{esc(query)}</b> matches several projects: {names}. Be more specific."
    return matches[0]


# ---------- task listing ----------

async def cmd_tasks(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    company_id = None
    header = "📋 <b>Open tasks</b>"
    if context.args:
        company = _resolve_company(chat_id, " ".join(context.args))
        if isinstance(company, str):
            await reply(update, company)
            return
        company_id = company["id"]
        header = f"📋 <b>Open tasks — {esc(company['name'])}</b>"
    tasks = db.open_tasks(chat_id, company_id)
    if not tasks:
        await reply(update, "🎉 No open tasks. Add one with /add")
        return
    lines, current = [header], None
    for t in tasks:
        group = (t["company_name"], t["project_name"])
        if group != current:
            current = group
            lines.append(f"\n🏢 <b>{esc(group[0])}</b> / 📁 {esc(group[1])}")
        lines.append(task_line(t, with_context=False))
    lines.append("\n/done &lt;id&gt; · /snooze &lt;id&gt; &lt;when&gt; · /del &lt;id&gt;")
    await reply(update, "\n".join(lines))


async def cmd_due(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    days = 7
    if context.args:
        try:
            days = max(1, int(context.args[0]))
        except ValueError:
            await reply(update, "Usage: /due [days]")
            return
    tasks = db.due_tasks(update.effective_chat.id, datetime.now() + timedelta(days=days))
    if not tasks:
        await reply(update, f"🎉 Nothing due in the next {days} days.")
        return
    lines = [f"⏳ <b>Overdue &amp; due within {days} days</b>\n"]
    buttons = []
    for t in tasks:
        lines.append(task_line(t))
        buttons.append(
            InlineKeyboardButton(f"✅ #{t['id']}", callback_data=f"done:{t['id']}")
        )
    keyboard = [buttons[i : i + 3] for i in range(0, len(buttons), 3)]
    await reply(update, "\n".join(lines), reply_markup=InlineKeyboardMarkup(keyboard))


# ---------- task actions ----------

async def cmd_done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args or not context.args[0].isdigit():
        await reply(update, "Usage: /done <task id> (see ids in /tasks)")
        return
    await _complete(update, context, int(context.args[0]))


async def cmd_done_underscore(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    m = re.match(r"^/done_(\d+)", update.effective_message.text or "")
    if m:
        await _complete(update, context, int(m.group(1)))


async def _complete(update: Update, context: ContextTypes.DEFAULT_TYPE, task_id: int) -> None:
    task = db.complete_task(update.effective_chat.id, task_id)
    if task is None:
        await reply(update, f"❓ No open task #{task_id}.")
    else:
        await reply(
            update,
            f"✅ Done: <b>{esc(task['title'])}</b> "
            f"({esc(task['company_name'])} / {esc(task['project_name'])})",
        )


async def on_done_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    task_id = int(query.data.split(":")[1])
    task = db.complete_task(update.effective_chat.id, task_id)
    if task is None:
        await query.answer(f"Task #{task_id} is already closed.")
        return
    await query.answer(f"Done: {task['title']}")
    await query.message.reply_text(
        f"✅ Done: <b>{esc(task['title'])}</b> "
        f"({esc(task['company_name'])} / {esc(task['project_name'])})",
        parse_mode=ParseMode.HTML,
    )


async def cmd_snooze(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 2 or not context.args[0].isdigit():
        await reply(update, "Usage: /snooze <task id> <when>  e.g. /snooze 12 2d")
        return
    try:
        due = parse_due(" ".join(context.args[1:]))
    except ValueError as e:
        await reply(update, f"⚠️ {esc(e)}")
        return
    if due is None:
        await reply(update, "⚠️ Give a new deadline, e.g. /snooze 12 tomorrow 5pm")
        return
    task = db.reschedule_task(update.effective_chat.id, int(context.args[0]), due)
    if task is None:
        await reply(update, f"❓ No task #{esc(context.args[0])}.")
    else:
        await reply(
            update,
            f"⏰ Rescheduled <b>{esc(task['title'])}</b> to {fmt_due(task['due_at'])}.",
        )


async def cmd_del(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args or not context.args[0].isdigit():
        await reply(update, "Usage: /del <task id>")
        return
    task_id = int(context.args[0])
    task = db.get_task(update.effective_chat.id, task_id)
    if task is None:
        await reply(update, f"❓ No task #{task_id}.")
        return
    db.delete_task(update.effective_chat.id, task_id)
    await reply(update, f"🗑 Deleted #{task_id} <b>{esc(task['title'])}</b>.")


# ---------- one-line add ----------

async def cmd_quick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    db.upsert_user(chat_id, update.effective_user.full_name)
    text = " ".join(context.args)
    sep = "|" if "|" in text else "/"
    parts = [p.strip() for p in text.split(sep)]
    if len(parts) < 3 or not all(parts[:3]):
        await reply(
            update,
            "Usage: /quick Company | Project | Task | due\n"
            "Example: /quick Company 3 | Refinancing | Send term sheet | friday",
        )
        return
    company = _resolve_company(chat_id, parts[0])
    if isinstance(company, str):
        await reply(update, company)
        return
    project = _resolve_project(company, parts[1])
    if isinstance(project, str):
        await reply(update, project)
        return
    due = None
    if len(parts) >= 4 and parts[3]:
        try:
            due = parse_due(parts[3])
        except ValueError as e:
            await reply(update, f"⚠️ {esc(e)}")
            return
    task = db.add_task(project["id"], parts[2], due)
    await reply(update, f"✅ Added:\n{task_line(task)}")


# ---------- guided /add conversation ----------

def _company_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(f"🏢 {c['name']}", callback_data=f"co:{c['id']}")]
        for c in db.list_companies(chat_id)
    ]
    rows.append([InlineKeyboardButton("➕ New company", callback_data="co:new")])
    rows.append([InlineKeyboardButton("✖️ Cancel", callback_data="cancel")])
    return InlineKeyboardMarkup(rows)


def _project_keyboard(company_id: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(f"📁 {p['name']}", callback_data=f"pr:{p['id']}")]
        for p in db.list_projects(company_id)
    ]
    rows.append([InlineKeyboardButton("➕ New project", callback_data="pr:new")])
    rows.append([InlineKeyboardButton("✖️ Cancel", callback_data="cancel")])
    return InlineKeyboardMarkup(rows)


async def add_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    chat_id = update.effective_chat.id
    db.upsert_user(chat_id, update.effective_user.full_name)
    context.user_data.clear()
    await reply(update, "Which company?", reply_markup=_company_keyboard(chat_id))
    return PICK_CO


async def add_pick_company(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    if query.data == "cancel":
        await query.edit_message_text("Cancelled.")
        return ConversationHandler.END
    if query.data == "co:new":
        await query.edit_message_text("Type the new company's name:")
        return NEW_CO
    company = db.get_company(update.effective_chat.id, int(query.data.split(":")[1]))
    if company is None:
        await query.edit_message_text("That company no longer exists. /add to retry.")
        return ConversationHandler.END
    context.user_data["company"] = dict(company)
    await query.edit_message_text(
        f"🏢 {company['name']} — which project?",
        reply_markup=_project_keyboard(company["id"]),
    )
    return PICK_PR


async def add_new_company(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    name = update.effective_message.text.strip()
    chat_id = update.effective_chat.id
    company = db.add_company(chat_id, name) or db.find_company(chat_id, name)[0]
    context.user_data["company"] = dict(company)
    await reply(
        update,
        f"🏢 {esc(company['name'])} — which project?",
        reply_markup=_project_keyboard(company["id"]),
    )
    return PICK_PR


async def add_pick_project(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    if query.data == "cancel":
        await query.edit_message_text("Cancelled.")
        return ConversationHandler.END
    if query.data == "pr:new":
        await query.edit_message_text("Type the new project's name:")
        return NEW_PR
    project = db.get_project(update.effective_chat.id, int(query.data.split(":")[1]))
    if project is None:
        await query.edit_message_text("That project no longer exists. /add to retry.")
        return ConversationHandler.END
    context.user_data["project"] = dict(project)
    await query.edit_message_text(
        f"🏢 {context.user_data['company']['name']} / 📁 {project['name']}\n"
        "What's the task?"
    )
    return TITLE


async def add_new_project(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    name = update.effective_message.text.strip()
    company = context.user_data["company"]
    project = db.add_project(company["id"], name) or db.find_project(company["id"], name)[0]
    context.user_data["project"] = dict(project)
    await reply(
        update,
        f"🏢 {esc(company['name'])} / 📁 {esc(project['name'])}\nWhat's the task?",
    )
    return TITLE


async def add_title(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["title"] = update.effective_message.text.strip()
    await reply(
        update,
        "When is it due? (<i>friday</i>, <i>tomorrow 5pm</i>, <i>18/09</i>, "
        "<i>2d</i>… or <i>skip</i> for no deadline)",
    )
    return DUE


async def add_due(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        due = parse_due(update.effective_message.text)
    except ValueError as e:
        await reply(update, f"⚠️ {esc(e)}\nTry again, or <i>skip</i>.")
        return DUE
    task = db.add_task(context.user_data["project"]["id"], context.user_data["title"], due)
    context.user_data.clear()
    await reply(update, f"✅ Added:\n{task_line(task)}")
    return ConversationHandler.END


async def add_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await reply(update, "Cancelled.")
    return ConversationHandler.END


# ---------- fallback ----------

async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply(update, "I didn't get that — see /help, or /add to create a task.")


def build_app():
    # Generous timeouts: the PTB defaults (5s) are easily exceeded on a slow
    # or just-woken-up connection, which would crash the bot at startup.
    app = (
        ApplicationBuilder()
        .token(config.BOT_TOKEN)
        .connect_timeout(20)
        .read_timeout(20)
        .write_timeout(20)
        .pool_timeout(20)
        .get_updates_connect_timeout(20)
        .get_updates_read_timeout(30)
        .build()
    )

    conv = ConversationHandler(
        entry_points=[CommandHandler("add", add_start)],
        states={
            PICK_CO: [CallbackQueryHandler(add_pick_company, pattern=r"^(co:|cancel)")],
            NEW_CO: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_new_company)],
            PICK_PR: [CallbackQueryHandler(add_pick_project, pattern=r"^(pr:|cancel)")],
            NEW_PR: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_new_project)],
            TITLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_title)],
            DUE: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_due)],
        },
        fallbacks=[CommandHandler("cancel", add_cancel)],
    )
    app.add_handler(conv)

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("addco", cmd_addco))
    app.add_handler(CommandHandler("addproj", cmd_addproj))
    app.add_handler(CommandHandler("companies", cmd_companies))
    app.add_handler(CommandHandler("tasks", cmd_tasks))
    app.add_handler(CommandHandler("due", cmd_due))
    app.add_handler(CommandHandler("done", cmd_done))
    app.add_handler(CommandHandler("snooze", cmd_snooze))
    app.add_handler(CommandHandler("del", cmd_del))
    app.add_handler(CommandHandler("quick", cmd_quick))
    app.add_handler(CommandHandler("cancel", add_cancel))
    app.add_handler(
        MessageHandler(filters.COMMAND & filters.Regex(r"^/done_\d+"), cmd_done_underscore)
    )
    app.add_handler(CallbackQueryHandler(on_done_button, pattern=r"^done:\d+$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    app.job_queue.run_repeating(
        check_reminders, interval=config.REMINDER_CHECK_MINUTES * 60, first=10
    )
    local_tz = datetime.now().astimezone().tzinfo
    app.job_queue.run_daily(daily_digest, time(hour=config.DIGEST_HOUR, tzinfo=local_tz))

    return app


def main() -> None:
    config.require_token()
    db.init_db()

    while True:
        app = build_app()
        log.info("CRM bot starting (long polling)…")
        try:
            app.run_polling(allowed_updates=Update.ALL_TYPES, bootstrap_retries=-1)
            return  # clean shutdown (Ctrl+C / window closed)
        except InvalidToken:
            sys.exit(
                "Telegram rejected your bot token.\n"
                "Delete the .env file in this folder and start again to re-enter it."
            )
        except NetworkError as e:
            log.warning(
                "Can't reach Telegram right now (%s). Retrying in 15 seconds — "
                "I'll keep trying; close this window to stop.",
                e,
            )
            time_module.sleep(15)


if __name__ == "__main__":
    main()

# Your personal CRM, in Telegram 📇

This little app keeps track of **companies → projects → tasks with deadlines**,
and messages you on Telegram when something is due. You use it straight from
Telegram (like chatting with a contact) and/or from a simple web page on your
computer.

Everything stays on your own computer — no account, no cloud, no subscription.

---

## Setting it up (10 minutes, one time only)

You need a Windows computer and Telegram. **You do not need to install
anything technical first** — the app sets itself up.

### Step 1 — Put this folder somewhere permanent

If you received a ZIP file: right-click it → **Extract All…** → choose
somewhere like your **Documents** folder. Don't run things from inside the ZIP.

### Step 2 — Create your own Telegram bot (2 minutes, free)

Your bot is your private door into the CRM — only you will use it.

1. Open Telegram and search for **BotFather** (blue verified checkmark).
2. Send it the message: `/newbot`
3. It asks for a **name** — anything you like, e.g. `My CRM`.
4. It asks for a **username** — must end in `bot` and be unused,
   e.g. `annas_crm_2026_bot`.
5. BotFather replies with a **token**: a long code like
   `123456789:AAF8xkT2...`. Keep that message open — you'll paste it in the
   next step. **Treat it like a password.**

### Step 3 — Start the app

1. In this folder, double-click **`Start CRM Bot.bat`**.
   (If Windows shows a blue "protected your PC" warning: click **More info**
   → **Run anyway**. It's your own local app.)
2. A black window opens and sets everything up. **The first start takes a few
   minutes** and needs internet:
   - If Python isn't on your computer, it downloads the official installer
     from python.org (about 26 MB) and installs a **private copy just for this
     app**, in `AppData\Local\TelegramCRM\python`. Nothing else on your
     computer is changed — no admin rights, no changes to existing programs.
     A progress window appears for a minute; let it finish.
   - If you already have Python, that one is used instead.
3. It then asks you to **paste your token**: right-click in the black window
   to paste, then press Enter. You're only asked once.
4. When it says *"Starting the CRM bot"*, you're live. **Keep the window
   open** — minimize it, don't close it.

### Step 4 — Say hello

In Telegram, open the chat with **your** bot (search for the username you
chose) and send: `/start`

It replies with everything it can do. That's it — you're set up. 🎉

---

## Everyday use (from Telegram)

| You type | What happens |
|---|---|
| `/addco Acme` | Adds the company "Acme" |
| `/addproj Acme \| Refinancing` | Adds a project under Acme |
| `/add` | Adds a task — it walks you through with buttons |
| `/tasks` | Shows all open tasks, grouped by company |
| `/due` | Shows what's overdue and coming up, with ✅ buttons |
| `/done 12` | Marks task #12 as done |
| `/snooze 12 2d` | Pushes task #12's deadline by 2 days |
| `/companies` | Shows your companies and projects |
| `/help` | Shows the full list |

**Deadlines are plain words** — English or French: `friday`, `tomorrow 5pm`,
`18/09`, `in 2 hours`, `2d`, `1w`. A date without a time means 9:00 that day.
Dates are day-first (`18/09` = 18 September).

**You get notified automatically:** 24 hours before each deadline, again when
it's due, and a morning summary at 8:00 of everything due today or overdue.
Reminders come from your own computer, so they arrive while the bot window is
running.

## The web dashboard (optional)

Double-click **`Start Dashboard.bat`** — your browser opens a page with your
overdue list, all companies/projects/tasks, and buttons to add, complete,
snooze or delete anything. It's only visible on your own computer.

The dashboard and the bot show the same data: add a task in Telegram, it
appears on the page; tick it off on the page, it's done in Telegram. Either
one works with the other switched off.

## Start it automatically when you turn on the PC (recommended)

1. Right-click **`Start CRM Bot.bat`** → **Show more options** (Windows 11)
   → **Create shortcut**.
2. Press **Windows key + R**, type `shell:startup` and press Enter — a folder
   opens.
3. Drag the shortcut you just made into that folder.

From now on the bot starts by itself when you log in. (A black window will
appear — minimize it.)

## Sharing this with someone else

Double-click **`Make Shareable Zip.bat`**. It puts `Telegram-CRM.zip` on your
Desktop containing only the app's files — deliberately **without** your bot
token, your data, or this computer's setup files. Send them that ZIP; they
follow this same README with their own bot. Nothing is shared between you.

Don't hand-zip the folder yourself: a copied `.venv` folder points at the
Python on *your* computer and won't work on theirs. (If it happens anyway,
the app now detects it and rebuilds automatically on first start.)

## If something goes wrong

- **The black window closes instantly** — make sure you double-clicked the
  `.bat` file (not `run.ps1`), and that you extracted the ZIP first.
- **"running scripts is disabled on this system"** — a work/school PC policy is
  blocking PowerShell. Whoever manages the computer has to allow it; there's no
  way around it from here.
- **"Could not download Python"** — you're offline, or a company network is
  blocking it. Connect and try again, or install Python yourself from
  https://www.python.org/downloads/ (tick **Add python.exe to PATH**) and
  start the app again.
- **Bot says the token is wrong** — delete the file called `.env` in this
  folder and double-click `Start CRM Bot.bat` again to re-enter it.
- **"Can't reach Telegram right now"** — internet is down or slow; the bot
  keeps retrying by itself every 15 seconds, no action needed.
- **No reminders arriving** — is the bot window still running on the PC?
  Reminders are sent by your computer, so it must be on with the bot running.
- **Dashboard page doesn't load** — wait 5 seconds and refresh; make sure the
  dashboard window is open.
- **Start over from scratch** — delete the `.venv` folder in this directory
  and start the app again; it rebuilds itself. (Deleting `crm.db` erases your
  companies, projects and tasks, so only do that on purpose.)

---

## For the technically curious

Python 3 + SQLite, no server or public URL. `bot.py` (python-telegram-bot,
long polling) and `web.py` (Flask on 127.0.0.1:8090, `WEB_PORT` in `.env`) are
two independent frontends over the same `crm.db`. Data is scoped per Telegram
chat id, so one instance can serve several users with isolated data; the
dashboard has a workspace picker (web-only workspaces get ids ≤ 0 and no
Telegram reminders). Natural-language deadlines via `dateparser` (en/fr,
day-first). Reminder flags are per task and re-armed on snooze.

`_bootstrap.ps1` (shared by both launchers) locates a usable Python — a
previously installed private copy, the `py` launcher, `PATH`, then the usual
install locations including Anaconda — rejecting the WindowsApps stub and
anything that isn't a real PE executable. **Minimum 3.10**: the code's
`X | None` annotations are evaluated at function-definition time and raise
`TypeError` on 3.9. With none found it performs a per-user python.org install
(amd64 or arm64 to match the PC) into `%LOCALAPPDATA%\TelegramCRM\python`
(`InstallAllUsers=0 PrependPath=0`, no admin, no PATH changes). It then
validates `.venv` by reading `pyvenv.cfg` — a venv copied from another machine
names a `home` that doesn't exist locally — and rebuilds it when unusable,
which is what makes a hand-zipped folder self-heal. Every path-taking cmdlet
uses `-LiteralPath`, because a folder such as `Telegram-CRM [1]` (how a browser
names a second download) is otherwise parsed as a wildcard and silently fails.

Settings live in `.env` (see `.env.example`: `BOT_TOKEN`, `DIGEST_HOUR`,
`REMINDER_CHECK_MINUTES`, `WEB_PORT`). Smoke tests, covering date parsing,
storage and the web routes: `.venv\Scripts\python.exe test_crm.py`.
Mac/Linux: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`,
then `.venv/bin/python bot.py` or `web.py`.

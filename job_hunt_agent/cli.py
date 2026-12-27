"""Command line: job-hunt demo | check | scan | bot | setup-telegram"""

from __future__ import annotations

import argparse
import logging
import sys

from .agent import Agent, describe, summary
from .bot import Bot, Telegram, TelegramError, cv_note
from .config import EXAMPLE_SETTINGS, ConfigError, Paths, Secrets, load_preferences, settings_path
from .llm import load_model
from .sources.sample import SampleJobs
from .tracker import TrackerBusy


def demo(args: argparse.Namespace) -> None:
    """Made-up jobs and a made-up CV. No keys, no network."""
    paths = Paths.demo()
    for old in (paths.database, paths.tracker):
        old.unlink(missing_ok=True)
    agent = Agent(load_preferences(EXAMPLE_SETTINGS), paths, [SampleJobs()])
    ask_in_terminal(agent, "yes" if args.yes else None)


def scan(args: argparse.Namespace) -> None:
    agent = Agent.from_settings(Secrets())
    if args.dry_run:
        state = agent.scan()
        for decision in state["selected"] + state["unverified"]:
            print(f"[{decision.verdict}] {describe(decision)}\n")
        print(summary(state))
    else:
        ask_in_terminal(agent)


def ask_in_terminal(agent: Agent, always: str | None = None) -> None:
    state = agent.scan()
    print(summary(state), "\n")
    for decision in state["unverified"]:
        job = decision.job
        print(f"Check yourself: {job.title}, {job.company}: {decision.reason}\n  {job.url}")
        agent.store.mark_shown(decision)
    for decision in state["selected"]:
        print(f"\n{describe(decision)}")
        answer = always or input("Tailor a CV for this job? [y/n, q to quit] ").strip().lower()
        if answer.startswith("q"):
            break
        answer = "yes" if answer.startswith("y") else "no"
        agent.open(decision)
        short_id = decision.job.short_id
        result = agent.applications.answer(short_id, answer)
        agent.store.mark_shown(decision)
        if agent.applications.waiting_for(short_id) == "job_text":
            print("The alert has no job text. Paste the post, then an empty line:")
            result = agent.applications.answer(short_id, "\n".join(iter(input, "")))
        if answer == "yes":
            print(f"CV: {result['pdf_path']}\n{cv_note(result)}")
    print(f"\nTracker: {agent.paths.tracker}")


def check(args: argparse.Namespace) -> None:
    """Shows what is set up. Makes no request except one small one to your model."""
    secrets, prefs = Secrets(), load_preferences()
    print(f"Settings: {settings_path().name}")
    paths = Paths.real(prefs.files.folder)
    print(f"CV:       {paths.cv}")
    print(f"Tracker:  {paths.tracker}")
    print(f"CVs:      {paths.cvs}")
    agent = Agent.from_settings(secrets)
    names = [s.name for s in agent.scan_deps.sources]
    print(f"Sources:  {len(names)} ({', '.join(n for n in names if '/' not in n)}, company boards)")
    print(f"Titles:   {', '.join(prefs.titles.include)}")
    print(
        f"Skip:     {len(agent.seen)} jobs from data/seen_jobs.csv"
        if len(agent.seen)
        else "Skip:     none (add data/seen_jobs.csv to skip jobs you already have)"
    )
    print(f"Telegram: {'ready' if secrets.telegram_chat_id else 'not set up'}")
    if secrets.model:
        reply = load_model(secrets.model).invoke("Reply with the word ready.")
        print(f"Model:    {secrets.model}, replied {reply.text!r}")
    else:
        print("Model:    none, using simple rules")


def bot(args: argparse.Namespace) -> None:
    secrets = Secrets()
    if not (secrets.telegram_bot_token and secrets.telegram_chat_id):
        raise ConfigError("Telegram is not set up yet. Run: job-hunt setup-telegram")
    telegram = Telegram(secrets.telegram_bot_token, secrets.telegram_chat_id)
    print("The bot is running. Keep this window open. Ctrl+C stops it.")
    Bot(Agent.from_settings(secrets), telegram).run()


def setup_telegram(args: argparse.Namespace) -> None:
    token = Secrets().telegram_bot_token
    if not token:
        raise ConfigError(
            "In Telegram, message @BotFather, send /newbot, and put the token it gives you "
            "in .env as TELEGRAM_BOT_TOKEN. Then run this again."
        )
    telegram = Telegram(token)
    print(f"Open https://t.me/{telegram.call('getMe')['username']} and send it any message.")
    updates = telegram.call("getUpdates", timeout=50)
    chats = {u["message"]["chat"]["id"]: u["message"]["chat"] for u in updates if "message" in u}
    if not chats:
        raise ConfigError("No message arrived. Send your bot a message and run this again.")
    if len(chats) > 1:
        print("More than one chat messaged your bot. Pick the one with your name:")
    for chat_id, chat in chats.items():
        name = chat.get("first_name") or chat.get("title") or "unknown"
        print(f"  {name}: TELEGRAM_CHAT_ID={chat_id}")
    print("Copy the TELEGRAM_CHAT_ID=... line into .env. Then run: job-hunt bot")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="job-hunt")
    parser.add_argument("-v", "--verbose", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser
    p = add("demo", help="try it with sample jobs, no keys needed")
    p.add_argument("--yes", action="store_true", help="answer yes to every job")
    p.set_defaults(run=demo)
    add("check", help="show what is set up and test the model").set_defaults(run=check)
    p = add("scan", help="scan once and answer in this window")
    p.add_argument("--dry-run", action="store_true", help="only list the jobs")
    p.set_defaults(run=scan)
    add("bot", help="run the Telegram bot").set_defaults(run=bot)
    add("setup-telegram", help="find your Telegram chat id").set_defaults(run=setup_telegram)
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    try:
        args.run(args)
    except (ConfigError, TelegramError, TrackerBusy) as err:
        print(err, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

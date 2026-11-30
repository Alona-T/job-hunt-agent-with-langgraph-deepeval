"""Command line entry point: `job-hunt run`, `job-hunt bot`, `job-hunt saved`."""

from __future__ import annotations

import argparse
import logging
import sys

from . import config
from .analyst import ClaudeExtractor, RuleExtractor
from .collector import configured_sources
from .graph import Deps, run
from .notifiers import ConsoleNotifier, EmailNotifier, TelegramNotifier
from .store import Store


def build_deps(args: argparse.Namespace, settings: config.Settings) -> Deps:
    offline = args.offline
    use_llm = settings.has_llm and not offline and not args.rules
    notifiers = [ConsoleNotifier()]
    if not offline and not args.dry_run:
        if settings.telegram_bot_token and settings.telegram_chat_id:
            notifiers.append(
                TelegramNotifier(settings.telegram_bot_token, settings.telegram_chat_id)
            )
        if args.email and settings.smtp_host and settings.digest_to:
            notifiers.append(EmailNotifier(settings))
    return Deps(
        sources=configured_sources(settings, offline=offline),
        extractor=ClaudeExtractor() if use_llm else RuleExtractor(),
        notifiers=notifiers,
        resume=config.resume_path().read_text(),
        # Offline and dry runs leave the seen-jobs table alone.
        store=None if offline or args.dry_run else Store(settings.db_path),
        include_seen=args.include_seen,
    )


def cmd_run(args: argparse.Namespace) -> int:
    settings = config.Settings()
    deps = build_deps(args, settings)
    logging.info(
        "Sources: %s | analyst: %s | notifiers: %s",
        ", ".join(s.name for s in deps.sources),
        deps.extractor.name,
        ", ".join(n.name for n in deps.notifiers),
    )
    state = run(deps)
    analyzed = state.get("analyses", [])
    print(
        f"\nCollected {len(state.get('jobs', []))}, new {len(state.get('new_jobs', []))}, "
        f"analyzed {len(analyzed)}, shown {len(state.get('shown', []))}.",
        file=sys.stderr,
    )
    for err in state.get("errors", []):
        print(f"warning: {err}", file=sys.stderr)
    return 0


def cmd_bot(args: argparse.Namespace) -> int:
    from .bot import poll

    settings = config.Settings()
    if not (settings.telegram_bot_token and settings.telegram_chat_id):
        print("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env first.", file=sys.stderr)
        return 1
    tg = TelegramNotifier(settings.telegram_bot_token, settings.telegram_chat_id)
    print("Listening for button presses. Ctrl+C to stop.", file=sys.stderr)
    poll(Store(settings.db_path), tg)
    return 0


def cmd_saved(args: argparse.Namespace) -> int:
    for title, company, url in Store(config.Settings().db_path).saved():
        print(f"{title} at {company}\n  {url}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="job-hunt")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="collect, analyze and send one digest")
    p.add_argument("--offline", action="store_true", help="mock listings, rules, console only")
    p.add_argument("--rules", action="store_true", help="use the rule-based analyst, not Claude")
    p.add_argument("--dry-run", action="store_true", help="print the digest; send nothing")
    p.add_argument("--email", action="store_true", help="also send the email digest")
    p.add_argument("--include-seen", action="store_true", help="re-send jobs sent before")
    p.set_defaults(func=cmd_run)

    sub.add_parser("bot", help="record Save / Not interested presses").set_defaults(func=cmd_bot)
    sub.add_parser("saved", help="list jobs you saved").set_defaults(func=cmd_saved)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

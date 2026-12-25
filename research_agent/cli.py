"""Command-line operator interface for local checks and the Telegram bot."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from .ai import AIError, NIMClient
from .bot import AgentBot
from .config import ConfigError, Settings, load_dotenv
from .discovery import DiscoveryError, scan_sources
from .gmail import EMAIL_PATTERN, GmailError, GmailService
from .http import HttpError
from .store import StateError, Store, StoreError
from .telegram import TelegramError


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="research-agent", description="Approval-first research sourcing agent")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("bot", help="run Telegram long polling and the discovery scheduler")
    scan_parser = subparsers.add_parser("scan", help="discover public listings without sending email")
    scan_parser.add_argument("--limit", type=int, default=None, help="override maximum leads for this scan")
    leads_parser = subparsers.add_parser("leads", help="list saved leads")
    leads_parser.add_argument("--status", default=None, choices=["new", "draft_ready", "approved", "sent", "rejected"])
    for name in ("prepare", "draft", "sample", "terms", "approve", "reject", "send"):
        command_parser = subparsers.add_parser(name, help=f"{name} a lead")
        command_parser.add_argument("lead_id")
    set_email_parser = subparsers.add_parser("set-email", help="save an owner-verified recipient email")
    set_email_parser.add_argument("lead_id")
    set_email_parser.add_argument("email")
    gmail_auth = subparsers.add_parser("gmail-auth", help="authorize Gmail send access")
    gmail_auth.add_argument("--manual", action="store_true", help="use a paste-the-callback-URL flow on a headless VM")
    subparsers.add_parser("gmail-status", help="show non-secret Gmail token status")
    doctor = subparsers.add_parser("doctor", help="check configuration without exposing secrets")
    doctor.add_argument("--check-api", action="store_true", help="also query NVIDIA's available models")
    return parser


def _print_lead(lead: dict) -> None:
    print(f"ID: {lead['id']}")
    print(f"Status: {lead['status']}")
    print(f"Title: {lead['title']}")
    print(f"Source: {lead['source']} ({lead['source_url']})")
    print(f"Listing: {lead['url']}")
    print(f"Company: {lead['company'] or 'not supplied'}")
    print(f"Email: {lead['email'] or 'not supplied; add it manually before sending'}")
    if lead.get("draft_subject"):
        print(f"\nSubject: {lead['draft_subject']}\n\n{lead['draft_body']}")
    if lead.get("sample"):
        print(f"\nResearch sample (not client work):\n{lead['sample']}")
    if lead.get("terms"):
        try:
            terms = json.loads(lead["terms"])
        except json.JSONDecodeError:
            terms = []
        if terms:
            print("\nOptional terms (not commitments):")
            for index, term in enumerate(terms, 1):
                print(f"{index}. {term.get('label', 'Option')}: {term.get('offer', '')}")


def _doctor(settings: Settings, check_api: bool) -> int:
    info = settings.as_doctor_dict()
    checks = [
        ("NVIDIA API key", info["nvidia_configured"], "set NVIDIA_API_KEY in .env"),
        ("NVIDIA model", bool(info["nvidia_model"]), info["nvidia_model"]),
        ("Telegram bot token", info["telegram_configured"], "set TELEGRAM_BOT_TOKEN in .env"),
        ("Telegram owner ID", info["telegram_owner_configured"], "set TELEGRAM_ALLOWED_CHAT_IDS"),
        ("Gmail OAuth client", info["gmail_oauth_configured"], "set GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET"),
        ("Gmail token file", info["gmail_token_exists"], "run gmail-auth after configuring OAuth"),
        ("Owner profile", info["profile_exists"], "add real skills/experience to profile.txt"),
        ("Public sources", info["sources"] > 0, f"{info['sources']} configured"),
    ]
    print("Configuration doctor (values are not secrets):")
    for label, ok, detail in checks:
        print(f"  [{'ok' if ok else 'missing'}] {label}: {detail}")
    print(f"  Database: {info['database']}")
    print(f"  Automatic discovery: {'on' if info['auto_scan'] else 'off'} (sending is always manual)")
    if check_api and info["nvidia_configured"]:
        try:
            models = NIMClient(settings).models()
            print(f"  NVIDIA API: reachable; response keys: {', '.join(models.keys()) if isinstance(models, dict) else 'received'}")
        except (AIError, HttpError) as exc:
            print(f"  NVIDIA API: WARNING: {exc}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args_list = list(argv) if argv is not None else sys.argv[1:]
    if not args_list:
        args_list = ["bot"]
    try:
        load_dotenv()
        settings = Settings.from_env()
        parser = _parser()
        args = parser.parse_args(args_list)
        if args.command == "doctor":
            return _doctor(settings, args.check_api)
        if args.command == "gmail-auth":
            service = GmailService(settings)
            result = service.authenticate_manual() if args.manual else service.authenticate_interactive()
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "gmail-status":
            print(json.dumps(GmailService(settings).status(), indent=2))
            return 0

        store = Store(settings.database_path)
        if args.command == "bot":
            AgentBot(settings, store=store).run()
            return 0
        if args.command == "scan":
            if args.limit is not None:
                if not 1 <= args.limit <= 100:
                    raise ValueError("--limit must be between 1 and 100")
                settings.max_leads_per_scan = args.limit
            result = scan_sources(settings)
            new_count = 0
            for listing in result.listings:
                _, inserted = store.upsert_lead(listing)
                new_count += int(inserted)
            print(f"Found {len(result.listings)} matching listing(s); saved {new_count} new lead(s).")
            for error in result.errors:
                print(f"Warning: {error}", file=sys.stderr)
            return 0
        if args.command == "leads":
            for lead in store.list_leads(status=args.status, limit=100):
                _print_lead(lead)
                print("-" * 60)
            return 0
        if args.command in {"prepare", "draft", "sample", "terms", "approve", "reject", "send", "set-email"}:
            lead = store.require_lead(args.lead_id)
            if args.command == "set-email":
                if not EMAIL_PATTERN.fullmatch(args.email) or any(character in args.email for character in "\r\n"):
                    raise ValueError("Enter a valid email address")
                if lead["status"] in {"approved", "sent"}:
                    raise StateError("Cannot change the recipient after approval; prepare a new draft first")
                lead = store.update_lead(lead["id"], email=args.email)
                store.record_event(lead["id"], "email_verified_by_owner", args.email)
            elif args.command == "prepare":
                if lead["status"] == "sent":
                    raise StateError("This lead has already been sent")
                prepared = NIMClient(settings).prepare_lead(lead, settings.read_profile())
                lead = store.update_lead(
                    lead["id"],
                    draft_subject=prepared["subject"],
                    draft_body=prepared["body"],
                    sample=prepared["sample"],
                    terms=json.dumps(prepared["terms"], ensure_ascii=False),
                    status="draft_ready",
                    last_error="",
                )
                store.record_event(lead["id"], "draft_prepared", "CLI draft requires owner approval")
            elif args.command == "draft":
                if not lead["draft_subject"] or not lead["draft_body"]:
                    raise StateError("No draft yet; run prepare first")
            elif args.command == "sample":
                if not lead["sample"]:
                    raise StateError("No sample yet; run prepare first")
            elif args.command == "terms":
                try:
                    terms = json.loads(lead["terms"] or "[]")
                except json.JSONDecodeError:
                    terms = []
                if not terms:
                    terms = NIMClient(settings).generate_terms(lead, settings.read_profile())
                    lead = store.update_lead(lead["id"], terms=json.dumps(terms, ensure_ascii=False))
            elif args.command == "approve":
                lead = store.approve(lead["id"])
            elif args.command == "reject":
                lead = store.reject(lead["id"])
            elif args.command == "send":
                if lead["status"] != "approved":
                    raise StateError("Approve the draft before sending")
                message_id = GmailService(settings).send_lead(lead)
                lead = store.mark_sent(lead["id"], message_id)
                print(f"Sent through Gmail. Message ID: {message_id}")
                return 0
            _print_lead(lead)
            return 0
        parser.print_help()
        return 2
    except (ConfigError, StoreError, AIError, GmailError, TelegramError, DiscoveryError, HttpError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Cancelled", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.tl.types import Channel, Chat, MessageMediaPhoto, User


ROOT = Path(__file__).resolve().parent
STATE_DIR = ROOT / ".state"
MEDIA_DIR = ROOT / "media"
SESSION_NAME = ROOT / "telegram_session"
CHATS_PATH = ROOT / "chats.json"
DEFAULT_TIMEZONE = ZoneInfo(os.getenv("TELEGRAM_TIMEZONE", "Asia/Seoul"))


def get_required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def parse_api_id(value: str) -> int:
    normalized = value.strip().replace(".", "").replace(",", "")
    if not normalized.isdigit():
        raise RuntimeError("TELEGRAM_API_ID must be a numeric Telegram api_id.")
    return int(normalized)


def env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch recent Telegram messages for Codex automation summaries."
    )
    parser.add_argument(
        "--profile",
        default="",
        help="Chat profile name from chats.json.",
    )
    parser.add_argument(
        "--chat",
        default="",
        help="Telegram dialog title, username, invite link, or numeric chat id.",
    )
    parser.add_argument(
        "--hours",
        type=float,
        default=float(os.getenv("TELEGRAM_SUMMARY_WINDOW_HOURS", "2")),
        help="Lookback window in hours when no newer saved checkpoint exists.",
    )
    parser.add_argument(
        "--from",
        dest="from_time",
        default="",
        help="Start datetime for a manual time range, interpreted in TELEGRAM_TIMEZONE or Asia/Seoul.",
    )
    parser.add_argument(
        "--to",
        dest="to_time",
        default="",
        help="End datetime for a manual time range, interpreted in TELEGRAM_TIMEZONE or Asia/Seoul.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=int(os.getenv("TELEGRAM_MESSAGE_LIMIT", "500")),
        help="Maximum number of messages to fetch per run.",
    )
    parser.add_argument(
        "--state-key",
        default="",
        help="State namespace for tracking last processed message per configuration.",
    )
    parser.add_argument(
        "--no-state",
        action="store_true",
        help="Do not read or update checkpoint state.",
    )
    parser.add_argument(
        "--download-media",
        action="store_true",
        default=env_flag("TELEGRAM_DOWNLOAD_MEDIA", True),
        help="Download photos/images attached to fetched messages.",
    )
    parser.add_argument(
        "--list-dialogs",
        action="store_true",
        help="List available Telegram dialogs and ids, then exit.",
    )
    parser.add_argument(
        "--filter",
        default=os.getenv("TELEGRAM_DIALOG_FILTER", ""),
        help="Optional text filter for --list-dialogs.",
    )
    parser.add_argument(
        "--output",
        default=os.getenv("TELEGRAM_OUTPUT_JSON", ""),
        help="Optional path to write the fetched JSON output.",
    )
    parser.add_argument(
        "--archive",
        default="",
        help="Archive directory. Writes messages.json and media/ inside it, without reading or updating state.",
    )
    return parser.parse_args()


def load_chat_profiles() -> dict:
    if not CHATS_PATH.exists():
        return {}
    return json.loads(CHATS_PATH.read_text(encoding="utf-8"))


def apply_chat_profile(args: argparse.Namespace) -> argparse.Namespace:
    if args.list_dialogs:
        return args

    if not args.profile:
        raise RuntimeError(
            "Missing required chat profile. Use a profile-specific script such as "
            "`pnpm run fetch:semosy`, or pass `--profile <profile>` to "
            "`pnpm run fetch -- --profile <profile> --output <output.json>`."
        )

    profiles = load_chat_profiles()
    profile = profiles.get(args.profile)
    if not profile:
        available = ", ".join(sorted(profiles)) or "(none)"
        raise RuntimeError(
            f"Unknown chat profile `{args.profile}`. Add it to chats.json first. "
            f"Available profiles: {available}"
        )

    if not args.chat:
        args.chat = str(profile.get("chat") or "")
    if not args.chat:
        raise RuntimeError(
            f"No Telegram chat configured for `{args.profile}`. "
            "Set the profile's `chat` value in chats.json."
        )

    if not args.state_key:
        args.state_key = profile.get("state_key") or args.profile

    if not args.output:
        output = profile.get("output")
        if output:
            args.output = output

    return args


def parse_local_datetime(value: str, *, end_of_day: bool = False) -> datetime:
    normalized = value.strip().replace("T", " ")
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ]
    for fmt in formats:
        try:
            parsed = datetime.strptime(normalized, fmt)
            if fmt == "%Y-%m-%d":
                parsed = datetime.combine(
                    parsed.date(), time.max if end_of_day else time.min
                )
            return parsed.replace(tzinfo=DEFAULT_TIMEZONE).astimezone(timezone.utc)
        except ValueError:
            continue
    raise RuntimeError(
        f"Invalid datetime `{value}`. Use `YYYY-MM-DD HH:MM`, "
        "`YYYY-MM-DD HH:MM:SS`, or `YYYY-MM-DD`."
    )


def resolve_output_path(value: str) -> Path:
    return Path(value).expanduser()


def resolve_archive_dir(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    return path


def state_path(state_key: str) -> Path:
    safe_key = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in state_key)
    return STATE_DIR / f"{safe_key}.json"


def load_state(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(path: Path, state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def resolve_chat_identifier(chat: str):
    stripped = chat.strip()
    if stripped.lstrip("-").isdigit():
        return int(stripped)
    return stripped


def build_message_link(entity, message_id: int) -> Optional[str]:
    username = getattr(entity, "username", None)
    if username:
        return f"https://t.me/{username}/{message_id}"

    entity_id = getattr(entity, "id", None)
    if isinstance(entity, Channel) and entity_id:
        return f"https://t.me/c/{entity_id}/{message_id}"

    return None


def display_sender(sender) -> str:
    if not sender:
        return "unknown"
    if isinstance(sender, User):
        parts = [
            getattr(sender, "first_name", None),
            getattr(sender, "last_name", None),
        ]
        return " ".join(part for part in parts if part) or getattr(
            sender, "username", None
        ) or str(getattr(sender, "id", "unknown"))
    if isinstance(sender, (Channel, Chat)):
        return getattr(sender, "title", None) or str(getattr(sender, "id", "unknown"))
    return str(getattr(sender, "id", "unknown"))


async def main() -> None:
    load_dotenv(ROOT / ".env")
    args = apply_chat_profile(parse_args())

    api_id = parse_api_id(get_required_env("TELEGRAM_API_ID"))
    api_hash = get_required_env("TELEGRAM_API_HASH")
    phone = os.getenv("TELEGRAM_PHONE")

    checkpoint_path = state_path(args.state_key)
    has_time_range = bool(args.from_time or args.to_time)
    has_archive = bool(args.archive)
    archive_dir = resolve_archive_dir(args.archive) if has_archive else None
    output_path = (
        archive_dir / "messages.json"
        if archive_dir
        else resolve_output_path(args.output)
        if args.output
        else None
    )
    media_dir = archive_dir / "media" if archive_dir else MEDIA_DIR
    if archive_dir:
        media_dir.mkdir(parents=True, exist_ok=True)

    state = (
        {}
        if args.no_state or has_time_range or has_archive
        else load_state(checkpoint_path)
    )
    last_id = int(state.get("last_message_id", 0))
    since = (
        parse_local_datetime(args.from_time)
        if args.from_time
        else datetime.min.replace(tzinfo=timezone.utc)
        if has_time_range
        else datetime.now(timezone.utc) - timedelta(hours=args.hours)
    )
    until = parse_local_datetime(args.to_time, end_of_day=True) if args.to_time else None

    client = TelegramClient(str(SESSION_NAME), api_id, api_hash)
    await client.start(phone=phone)

    if args.list_dialogs:
        dialog_filter = args.filter.casefold()
        rows = []
        async for dialog in client.iter_dialogs():
            name = dialog.name or ""
            if dialog_filter and dialog_filter not in name.casefold():
                continue
            rows.append(
                {
                    "id": dialog.id,
                    "name": name,
                    "is_channel": dialog.is_channel,
                    "is_group": dialog.is_group,
                    "is_user": dialog.is_user,
                }
            )
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        await client.disconnect()
        return

    try:
        entity = await client.get_entity(resolve_chat_identifier(args.chat))
    except ValueError:
        print(
            "Cannot find the configured Telegram chat. Run "
            "`./.venv/bin/python telegram_digest.py --list-dialogs --filter <keyword>` "
            "and set the profile's `chat` value in chats.json to the matching numeric id.",
            file=sys.stderr,
        )
        raise
    messages = []
    max_id = last_id

    async for message in client.iter_messages(entity, limit=args.limit):
        has_photo = isinstance(message.media, MessageMediaPhoto)
        if not message.message and not has_photo:
            continue
        if until and message.date > until:
            continue
        if message.date < since:
            break
        if last_id and message.id <= last_id:
            break

        sender_name = display_sender(await message.get_sender())
        media_path = None
        if has_photo and args.download_media:
            media_dir.mkdir(parents=True, exist_ok=True)
            target = media_dir / f"{args.state_key}-{message.id}"
            downloaded = await message.download_media(file=str(target))
            if downloaded:
                media_path = str(Path(downloaded).resolve())

        messages.append(
            {
                "id": message.id,
                "date": message.date.astimezone(timezone.utc).isoformat(),
                "sender": sender_name,
                "link": build_message_link(entity, message.id),
                "text": (message.message or "").strip(),
                "has_photo": has_photo,
                "media_path": media_path,
            }
        )
        max_id = max(max_id, message.id)

    messages.reverse()

    output = {
        "profile": args.profile,
        "chat": args.chat,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "window_hours": args.hours,
        "from": parse_local_datetime(args.from_time).isoformat()
        if args.from_time
        else None,
        "to": until.isoformat() if until else None,
        "archive": str(archive_dir.resolve()) if archive_dir else None,
        "state_used": not args.no_state and not has_time_range and not has_archive,
        "previous_last_message_id": last_id or None,
        "new_last_message_id": max_id or None,
        "message_count": len(messages),
        "messages": messages,
    }
    output_json = json.dumps(output, ensure_ascii=False, indent=2)
    print(output_json)
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(output_json, encoding="utf-8")

    if not args.no_state and not has_time_range and not has_archive and max_id > last_id:
        save_state(
            checkpoint_path,
            {
                "chat": args.chat,
                "last_message_id": max_id,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )

    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())

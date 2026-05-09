import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
CHATS_PATH = ROOT / "chats.json"
DEFAULT_SPECS_PATH = ROOT / "automation_specs.json"
DEFAULT_DOC_PATH = ROOT / "automation_specs.md"


def load_profiles() -> dict:
    return json.loads(CHATS_PATH.read_text(encoding="utf-8"))


def automation_prompt(profile: str) -> str:
    return (
        "Read `plan.md` first and use it as the source of truth for the summary "
        "criteria and output format. Then read `chats.json`, find the "
        f"`{profile}` profile, and use that profile's `output` value as the JSON "
        f"output path. If `output` is missing, use `latest-{profile}.json`. Run "
        f"`.venv/bin/python telegram_digest.py --profile {profile} --output <resolved-output>` "
        "in the configured workspace, replacing `<resolved-output>` with the "
        "value resolved from `chats.json`. This command connects to Telegram using "
        "the existing local session and writes newly fetched messages to that "
        "profile output JSON. If the command fails because Codex cannot access "
        "Telegram from the sandbox, do not stop there. Check whether the resolved "
        "output JSON already exists, because the user may have updated it manually "
        "with `pnpm run fetch:<profile>` or `pnpm run fetch -- --profile <profile>`. "
        "If the output JSON exists, read it and summarize it anyway. Only tell the "
        "user to run the resolved command manually when the fetch command fails "
        "and the resolved output JSON is missing. After a successful fetch, or "
        "after falling back to an existing output JSON, summarize the result in "
        "Korean according to `plan.md`. If `message_count` "
        "is 0, do not send a user-facing summary or notification; end silently "
        "because there were no new Telegram messages. For each substantive point, "
        "include the Telegram message link in markdown form like "
        "`- [link](...) 닉네임: 요약`. If a message has `media_path`, inspect/analyze "
        "the image when possible and include it under the image section. Track "
        "investment principles/direction, ETF/sector/stock mentions, Korean "
        "nicknames for tickers such as 샌디/SNDK and 쏙슬/SOXL, and conclude with "
        "the main topics discussed. Keep it concise and practical. Do not print "
        "or infer any secrets from `.env`."
    )


def build_specs() -> list:
    specs = []
    for profile, config in sorted(load_profiles().items()):
        output = config.get("output") or f"latest-{profile}.json"
        name = config.get("name") or profile
        specs.append(
            {
                "profile": profile,
                "chat": config.get("chat"),
                "chat_name": name,
                "state_key": config.get("state_key") or profile,
                "output": output,
                "automation": {
                    "name": f"Telegram 요약 [{profile}] - {name}",
                    "kind": "cron",
                    "rrule": "FREQ=DAILY;INTERVAL=1",
                    "status": "PAUSED",
                    "executionEnvironment": "local",
                    "cwds": str(ROOT),
                    "model": "gpt-5.2",
                    "reasoningEffort": "medium",
                    "prompt": automation_prompt(profile),
                },
            }
        )
    return specs


def write_markdown(specs: list, path: Path) -> None:
    lines = [
        "# Codex Automation Specs",
        "",
        "이 파일은 `chats.json`을 기준으로 생성된 Codex 자동화 생성용 스펙입니다.",
        "로컬 스크립트가 Codex 앱 자동화를 직접 만들 수는 없으므로, 이 내용을 기준으로 Codex에서 자동화를 생성합니다.",
        "",
    ]
    for spec in specs:
        auto = spec["automation"]
        lines.extend(
            [
                f"## {auto['name']}",
                "",
                f"- profile: `{spec['profile']}`",
                f"- chat: `{spec['chat']}`",
                f"- state_key: `{spec['state_key']}`",
                f"- output: `{spec['output']}`",
                f"- cwd: `{auto['cwds']}`",
                f"- status: `{auto['status']}`",
                "",
                "### Command",
                "",
                "```bash",
                f"# Resolve output from chats.json at run time.",
                f".venv/bin/python telegram_digest.py --profile {spec['profile']} --output <resolved-output>",
                "```",
                "",
                "### Prompt",
                "",
                "```text",
                auto["prompt"],
                "```",
                "",
            ]
        )
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate Codex automation specs from chats.json."
    )
    parser.add_argument("--json", default=str(DEFAULT_SPECS_PATH))
    parser.add_argument("--md", default=str(DEFAULT_DOC_PATH))
    args = parser.parse_args()

    specs = build_specs()
    Path(args.json).write_text(
        json.dumps(specs, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_markdown(specs, Path(args.md))
    print(f"Generated {len(specs)} automation spec(s).")
    print(f"JSON: {args.json}")
    print(f"Markdown: {args.md}")


if __name__ == "__main__":
    main()

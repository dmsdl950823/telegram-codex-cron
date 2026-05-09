# Telegram Codex Digest

텔레그램 대화방의 새 메시지를 가져와 Codex 자동화가 요약할 수 있도록 `latest.json`을 만드는 도구입니다.

## 파일 역할

- `.env`: 텔레그램 API 값과 기본 실행 변수
- `chats.json`: 요약할 톡방 목록과 프로필
- `plan.md`: 요약 기준과 출력 형식
- `telegram_digest.py`: 텔레그램 메시지 수집 스크립트
- `latest.json`: Codex 자동화가 읽는 최신 수집 결과
- `.state/`: 톡방별 마지막 처리 메시지 ID
- `media/`: 이미지가 있는 메시지의 다운로드 위치

## 설정

비밀값은 `.env`에 둡니다.

```env
TELEGRAM_API_ID=12345678
TELEGRAM_API_HASH=your_api_hash
TELEGRAM_PHONE=+821012345678

TELEGRAM_SUMMARY_WINDOW_HOURS=2
TELEGRAM_MESSAGE_LIMIT=500
TELEGRAM_DOWNLOAD_MEDIA=true
```

요약 규칙은 `plan.md`에서 관리합니다.

톡방 목록은 `chats.json`에서 관리합니다. `chats.example.json`을 복사해서 만들고, 실제 방 ID와 프로필을 채웁니다. 각 톡방은 `state_key`를 따로 가져야 “마지막 요약 이후부터” 기준이 톡방별로 독립적으로 유지됩니다.

```json
{
  "talk": {
    "chat": "-1000000000000",
    "name": "Example Chat Name",
    "state_key": "example-talk",
    "output": "latest.json"
  }
}
```

## pnpm 스크립트

자주 쓰는 명령은 `package.json`의 `scripts`로 감싸두었습니다.

| 명령                               | 역할                                                                                          |
| ---------------------------------- | --------------------------------------------------------------------------------------------- |
| `pnpm run setup`                   | Python 가상환경 `.venv`를 만들고 `requirements.txt` 의존성을 설치합니다.                      |
| `pnpm run login`                   | 텔레그램 세션을 최초 1회 생성합니다. 인증 코드를 입력해야 할 수 있습니다.                     |
| `pnpm run dialogs -- --filter 검색어` | 텔레그램 대화방 목록에서 검색어가 포함된 방과 ID를 찾습니다.                               |
| `pnpm run fetch`                   | 프로필 없이 실행되므로 실패합니다. 반드시 `fetch:...` 또는 `--profile ...`을 사용해야 합니다. |
| `pnpm run fetch:talk`              | `talk` 프로필을 수집하고 `chats.json`의 `output`에 지정된 파일에 저장합니다.                  |
| `pnpm run fetch -- --profile room2` | 원하는 프로필을 직접 지정하고 `chats.json`의 `output` 파일에 저장합니다.                      |
| `pnpm run specs`                   | `chats.json`을 읽어 Codex 자동화 생성용 `automation_specs.*` 파일을 다시 만듭니다.            |
| `pnpm run check`                   | Python 문법과 JSON 파일 형식을 검사합니다.                                                    |

텔레그램 앱으로 인증 코드가 오면 터미널에 입력합니다. 성공하면 `telegram_session.session` 파일이 생성되고, 이후 실행부터는 이 세션을 재사용합니다.

# 사용 방법

## 최초 로그인 설정

예시 설정 파일을 복사합니다.

```bash
cp .env.example .env
cp chats.example.json chats.json
```

그 다음 `.env`와 `chats.json`을 실제 값으로 수정합니다.

의존성 설치:

```bash
pnpm run setup
```

텔레그램 세션 생성은 한 번만 하면 됩니다.

```bash
pnpm run login
```

## 유지 및 재사용 흐름

초기 로그인이 끝난 뒤 새 톡방을 추가하거나 기존 톡방을 다시 요약할 때는 아래 순서로 진행합니다.

### 텔레그램 데이터 가져오기

1. 채팅방 ID를 검색합니다.

```bash
pnpm run dialogs -- --filter 검색어
```

2. `chats.json`에 자동화할 프로필을 추가합니다.

```json
{
  "room2": {
    "chat": "-100xxxxxxxxxx",
    "name": "다른 톡방 이름",
    "state_key": "room2",
    "output": "latest-room2.json"
  }
}
```

3. 자주 쓸 프로필이면 `package.json`에 단축 스크립트를 추가합니다. 선택사항이지만 만들어두면 편합니다.

```json
{
  "scripts": {
    "fetch:room2": ".venv/bin/python telegram_digest.py --profile room2"
  }
}
```

4. 프로필별 수집 명령을 실행해서 `chats.json`의 `output`에 정의된 JSON 파일을 생성합니다.

```bash
pnpm run fetch:room2
# pnpm run fetch -- --profile room2 와 동일함

# pnpm run fetch => 에러 발생
```

5. 만약 output 파일이 없거나, .state/ 디렉터리에 최근 읽은 대화 id가 없다면 .env 파일의 `TELEGRAM_SUMMARY_WINDOW_HOURS` 환경변수를 통해 최근 N 시간동안의 데이터를 가져오도록 합니다. \
   강제로 최근 N 시간의 대화를 요약하고 싶다면 .state/ 내부의 파일과 output.json 을 모두 삭제하고 다시 fetch 합니다.

6. 밀린 대화를 특정 시간대로 나눠 처리하고 싶으면 `--from`, `--to`를 사용합니다. 입력 시간은 기본적으로 한국 시간(`Asia/Seoul`) 기준입니다.

```bash
pnpm run fetch -- --profile talk --from "2026-05-09 09:00" --to "2026-05-09 12:00"
```

위 명령은 `chats.json`의 `talk.output` 값에 정의된 파일로 저장합니다. 필요할 때만 `--output`을 붙여 별도 파일로 산출물을 만들 수 있습니다.

```bash
pnpm run fetch -- --profile talk --from "2026-05-09 09:00" --to "2026-05-09 12:00" --output talk-2026-05-09-morning.json
```

시간 구간 수집은 `.state/`의 마지막 메시지 위치를 읽거나 업데이트하지 않습니다. 즉, 밀린 대화를 임시로 나눠 요약해도 평소 “마지막 요약 이후부터” 기준은 건드리지 않습니다.

7. `chats.json`을 기준으로 Codex 자동화 생성용 스펙을 다시 만듭니다.

```bash
pnpm run specs
```

생성되는 파일:

- `automation_specs.json`
- `automation_specs.md`

### Codex 자동화 만들기

Codex에 아래처럼 요청합니다.

```text
automation_specs.md를 보고 자동화를 만들어줘.
이미 같은 profile의 자동화가 있으면 새로 만들지 말고 업데이트해줘.
자동화 이름은 `Telegram 요약 [profile] - 방이름` 형식으로 맞춰줘.
```

Codex는 `automation_specs.md`를 보고 프로필별 자동화를 생성하거나 기존 자동화를 업데이트합니다. 이후에는 원하는 톡방의 Codex 자동화에서 수동으로 [실행] 버튼을 눌러 요약을 받을 수 있습니다.

## 프로필 수집 테스트

프로필 없는 실행은 허용하지 않습니다.

```bash
pnpm run fetch
```

위 명령은 “프로필을 지정하라”는 에러를 내도록 되어 있습니다. 톡방별 스크립트나 `--profile`을 사용합니다.

`talk` 프로필 실행:

```bash
pnpm run fetch:talk
```

이 명령은 `chats.json`의 `talk.output` 값을 읽어 해당 파일에 저장합니다.

특정 톡방 프로필 실행:

```bash
pnpm run fetch -- --profile talk
```

## 밀린 대화 시간대별 처리

하루치 대화가 너무 많으면 시간 구간을 나눠 수집합니다.

```bash
pnpm run fetch -- --profile talk --from "2026-05-09 09:00" --to "2026-05-09 12:00"
pnpm run fetch -- --profile talk --from "2026-05-09 12:00" --to "2026-05-09 15:00"
pnpm run fetch -- --profile talk --from "2026-05-09 15:00" --to "2026-05-09 18:00"
```

기본적으로 각 명령은 `chats.json`의 `talk.output` 파일을 덮어씁니다. 한 구간씩 수집하고 바로 Codex 자동화 [실행] 버튼으로 요약할 때는 이 방식이 단순합니다.

필요할 때만 `--output`을 붙여 시간대별 파일을 따로 남깁니다.

```bash
pnpm run fetch -- --profile talk --from "2026-05-09 09:00" --to "2026-05-09 12:00" --output talk-2026-05-09-0900-1200.json
```

이 방식은 `.state/`를 건드리지 않으므로 테스트나 밀린 대화 처리에 안전합니다. 단, Codex 자동화가 기본으로 읽을 파일은 `chats.json`의 `output` 값입니다. 별도 `--output` 파일을 요약하려면 해당 프로필의 `output`을 임시로 바꾸거나, Codex에 그 파일을 직접 읽도록 요청해야 합니다.

## Archive 보존

나중에 원문과 이미지를 다시 확인할 가능성이 있으면 `--archive`를 사용합니다.

```bash
pnpm run fetch -- --profile talk --from "2026-05-09 00:00" --to "2026-05-09 23:59" --archive archive/talk-2026-05-09
```

위 명령은 아래 구조로 저장합니다.

```text
archive/talk-2026-05-09/
  messages.json
  media/
```

`messages.json` 안의 `media_path`도 해당 archive 폴더의 `media/`를 가리킵니다. `--archive`는 `.state/`를 읽거나 업데이트하지 않으므로 보존/심층 분석용으로 안전합니다.

Archive 파일을 요약하고 싶으면 Codex에 아래처럼 요청합니다.

```text
archive/talk-2026-05-09/messages.json을 읽고 plan.md 기준으로 경제/투자 내용만 자세히 요약해줘.
```

## Codex 버튼형 자동화

톡방별 Codex 자동화 버튼을 따로 만들고, 버튼을 누르면 해당 프로필의 수집 명령을 실행한 뒤 JSON을 요약합니다.

```bash
pnpm run specs
```

이 명령은 `chats.json`을 읽어서 아래 파일을 만듭니다.

- `automation_specs.json`
- `automation_specs.md`

로컬 스크립트가 Codex 앱 자동화를 직접 만들 수는 없으므로, 생성된 스펙을 기준으로 Codex에서 톡방별 자동화를 만듭니다. 이미 같은 `profile` 자동화가 있으면 새로 만들지 않고 업데이트하는 방식으로 관리합니다.

현재 운영 기준은 버튼형 자동화입니다. 1시간마다 자동으로 텔레그램을 수집하는 `launchd` 방식은 사용하지 않습니다.

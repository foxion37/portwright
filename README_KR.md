# Portwright

![Portwright 커버: LLM 에이전트가 도구 사용 경로를 기억하는 장면](./assets/portwright-cover.png)

> LLM 에이전트를 위한 도구 사용 기억 레이어입니다. Portwright는 에이전트가 외부 도구를 어떻게 연결했는지, 무엇 때문에 실패했는지, 어떤 단계만 사람에게 맡겨야 하는지 기억하게 합니다.

영문 사본: [README.md](README.md)

**한마디로:** AI 에이전트가 외부 서비스를 쓰다 겪은 실패와 해결법을 기억해, 같은 실수를 다시 하지 않게 해 주는 도구입니다.

에이전트가 Vercel, GitHub, Cloudflare 같은 서비스를 다루다 막히면, 그때 확인한 올바른 절차와 교훈을 노트로 남깁니다. 다음 작업에서는 그 노트를 먼저 보고 시작합니다. 원하면 검증된 교훈을 공용 Hub로 다른 사용자들과 나눌 수 있어서, 누군가 한 번 겪은 실패를 다른 사람의 에이전트는 겪지 않게 됩니다.

## 쉬운 소개

**Portwright는 에이전트가 어떤 도구를 건드리기 직전에, 그 도구에 대한 짧은 메모를 먼저 읽게 만듭니다.**

도구를 대신 실행해 주지는 않습니다. 실행은 에이전트가 원래대로 CLI, MCP 서버, API로 합니다. Portwright는 그 앞 단계입니다. 이 컴퓨터에서, 이 프로젝트에서, 이 도구에 대해 이미 알아낸 것을 꺼내 줍니다.

메모는 세 가지입니다.

| 메모 | 위치 | 담는 것 |
|---|---|---|
| **Procedure(절차)** | `services/<도구>.md` | 지금 맞는 절차, 사람만 할 수 있는 일(`human_steps`), 에이전트가 혼자 할 수 있는 일(`agent_can`), 사용자에게 시키면 안 되는 일 |
| **Lesson(교훈)** | `failures/<날짜>-<도구>-<증상>.md` | 무엇을 시도했는지, 확인된 진짜 원인, 다음에 맞는 방법 |
| **Profile(프로파일)** | `profiles/<프로젝트>.md` | 이 디렉터리가 어느 GitHub 계정, 어느 비밀 저장소, 어느 데이터베이스에 속하는지 |

공개 저장소를 새로 복제하면 한 번 호출해 다음을 확인할 수 있습니다(출력 일부이며 `PW`는 클론 디렉터리입니다).

```text
$ "$PW/bin/portwright" preflight github
READY: github
Profile: (none) no profiles defined
Procedure: services/github.md
Freshness: unknown -> verify-required (no evidence supplied (rule 3))
Tier: confirm
Active Lessons: 3
```

지금 어느 계정인지, 절차가 무엇인지, 이 메모를 믿어도 되는지, 사용자에게 먼저 물어야 하는지입니다.

정직함을 지키는 약속이 셋 있습니다.

1. **신선도는 좋게 봐주지 않습니다.** `fresh`는 근거가 있을 때만 나옵니다. 근거가 없으면 `unknown`과 "먼저 확인하라"이고, `unknown`을 `fresh`로 올려 주지 않습니다. `fresh`도 "버전이 같다"까지만 주장하며 모든 단계를 다시 증명했다는 뜻이 아닙니다.
2. **승인 등급은 조언이지 차단이 아닙니다.** `auto|confirm|forbid`를 알려 주고 거기서 멈춥니다. 실제 차단은 각 Client의 권한 프롬프트가 합니다. 규칙에 안 맞거나 모르면 `confirm`으로 떨어집니다. 모르면 물어보라는 뜻입니다.
3. **캐시는 스스로 찹니다.** 도구 500개 절차를 미리 적어 두지 않습니다. 메모가 없는 도구를 처음 쓸 때, 에이전트가 공식 문서에서 현재 절차를 도출해 캐시합니다. 필요해서 생긴 지식만 남는 것, 그게 이 제품의 전부입니다.

## 왜 만들었나

AI 에이전트는 외부 도구를 쓸 때 같은 문제를 자주 반복합니다.

- 커넥터, CLI, MCP 도구로 처리할 수 있는데도 사용자에게 토큰을 만들거나 붙여 넣으라고 합니다.
- 서비스 화면이 바뀌었는데도 예전 대시보드 경로를 그대로 안내합니다.
- 이전에 고친 SDK, API, 권한 오류를 기록하지 않아 같은 실패를 다시 만납니다.

Portwright는 이런 교훈을 작고 읽기 쉬운 저장소에 남깁니다. 에이전트는 행동하기 전에 그 노트를 먼저 봅니다. 노트가 없거나 낡았으면 추측하지 않고 최신 문서에서 다시 확인합니다.

## Portwright가 하는 일

Portwright의 일은 세 가지이고, 2.0.0부터 라우터가 하나 더 붙었습니다.

1. **한 번 연결하고 기억합니다.** 실제로 일을 처리할 수 있는 쪽을 씁니다. Composio, 네이티브 MCP, CLI, 직접 API 중 가능한 방법이면 됩니다.
2. **지시하기 전에 확인합니다.** 정말 사람이 해야 하는 단계라면, 에이전트가 현재 경로를 확인한 뒤 안내합니다.
3. **힘들게 얻은 교훈을 다시 씁니다.** 도구 호출이 실패했고 해결했다면, 다음 실행에서 같은 실패를 피하도록 고친 방법을 저장합니다.

**2.0.0**부터 Portwright는 **프로파일 라우터**이기도 합니다. `profiles/<id>.md`가 프로젝트 디렉터리를 GitHub 계정, env 소스, 데이터베이스에 묶어 `preflight`가 올바른 계정으로 답하게 합니다. 결정적 신선도 상태(`fresh|stale|unknown`; 버전 일치는 버전이 같다는 증거이지 절차 전체가 여전히 정확하다는 증명이 아닙니다)와 조언용 승인 tier(`auto|confirm|forbid`)도 보고하고, `portwright update`가 자체 가드된 `git pull --ff-only`로 새 노트를 배포하면서 낡은 노트를 로컬 계약에 대고 다시 검사합니다. 게이트웨이는 여전히 없습니다. tier는 Client 자체 권한 프롬프트가 강제하는 조언입니다.

## 아닌 것

Portwright v1은 일부러 작게 유지합니다.

- 게이트웨이가 아닙니다.
- 정책 엔진이 아닙니다.
- 백그라운드 서버가 아닙니다.
- 감사 파이프라인이 아닙니다.
- 인터넷의 모든 도구를 미리 채워 둔 등록소가 아닙니다.

이 저장소는 절차와 교훈을 보관합니다. 에이전트는 행동하기 전에 그것을 읽습니다.

외부 개발자, 회사 동료, 비개발자도 임의의 경로에 복제한 로컬 CLI를 에이전트와 함께 사용할 수 있습니다. 계정, 네트워크, 자격증명이 필요 없습니다. 공유 공개 Hub(M2)는 배포되어 있지만 초대제입니다. 운영자에게 초대 토큰을 받아야 하고, 최신 실서버 SECRETS/INJECTION 인수 실행은 아직 해결되지 않았으므로 선택 사항이며 검증이 끝나지 않은 기능으로 보세요. 별도 회사 Hub(M3)는 승인되지 않았고 사용할 수 없습니다. 사용자별 역할과 범위는 [역할과 범위](docs/roles-and-scope_KR.md)를 참고하세요.

## 누구를 위한 것인가

이 README는 초보자와 비개발자를 위해 썼습니다.

코드를 몰라도 흐름을 이해할 수 있습니다. 가끔 OAuth 승인 화면을 눌러 주고 짧은 명령어를 따라 할 수 있으면 충분합니다. 그 밖의 일은 가능하면 에이전트가 직접 해야 합니다.

## 작동 방식

```text
사용자가 에이전트에게 도구 사용을 요청
        |
        | 이 디렉터리의 Profile을 먼저 정함 (2.0.0)
        v
Profile: 계정 + env 소스 + 데이터베이스
        |
        | services/와 failures/를 먼저 읽음
        v
Portwright 절차 + 교훈 캐시
        |
        | 실제 실행 가능한 백엔드를 고름
        v
Composio / 네이티브 MCP / CLI / 직접 API
        |
        v
Vercel, Notion, Supabase, GitHub, ...

`portwright update`가 캐시를 최신으로 유지(가드된 `git pull --ff-only`를 직접 수행하므로 먼저 pull 하지 않음)
```

가장 중요한 폴더는 이렇습니다.

- `profiles/*.md`는 프로젝트 디렉터리를 GitHub 계정, env 소스, 데이터베이스, 기본 tier에 묶습니다 (2.0.0).
- `services/*.md`는 서비스별 현재 절차를 저장합니다. 에이전트가 할 수 있는 일과 사람만 할 수 있는 일을 나눠 둡니다.
- `failures/*.md`는 실제 실패에서 얻은 교훈을 저장합니다. 진짜 원인과 다음에 해야 할 올바른 행동을 적습니다.
- `services/_private/`와 `failures/_private/`는 `distributable: false` 노트를 둡니다. 개인용이고 gitignore되며 같은 카탈로그가 읽습니다 (2.0.0).
- `services/_private/_evidence/`는 `freshness_evidence.url`을 선언한 Procedure의 공식 문서를 `update`가 내려받아 캐시한 곳입니다. apply 때만 내려받고 dry-run은 다운로드하지 않습니다 (2.0.0).

## 예시

예전 방식은 이렇습니다.

> "대시보드에 들어가서 API 키를 만들고 여기에 붙여 넣어 주세요. 그다음 다시 시도하겠습니다."

Portwright를 쓰는 에이전트는 먼저 이렇게 확인해야 합니다.

1. 이미 작동하는 연결이나 CLI 로그인이 있는가?
2. `services/`에 캐시된 절차가 있는가?
3. 이전 실행이 같은 실패를 `failures/`에 기록했는가?
4. 사용자가 꼭 눌러야 하는 단계라면, 현재 공식 문서의 경로는 무엇인가?

사용자에게는 정말 사람만 할 수 있는 단계만 전달해야 합니다.

## 들어있는 것

- `install/`: 설치 노트, 어댑터, 스키마, 재사용 스니펫
- `bin/portwright`: preflight, 계약 검사, Memory, Client adapter를 다루는 하나의 명령
- `skills/portwright-tool-use/`: 행동 전 먼저 읽는 스킬
- `skills/portwright-tool-memory/`: 조심스럽게 기억을 남기는 스킬
- `services/`, `failures/`, `profiles/`: 사용하면서 자라는 캐시 폴더와 개인 노트용 `_private/` 루트

## 설치 방법

명령 한 줄로 설치합니다(macOS 또는 Linux, `git`과 `python3` 3.9 이상 필요).

```sh
curl -fsSL https://raw.githubusercontent.com/foxion37/portwright/main/install.sh | sh
```

`~/.local/share/portwright`에 clone하고(`PORTWRIGHT_DIR`로 바꿀 수 있습니다), `~/.local/bin/portwright` 링크를 만든 뒤 `portwright setup`을 실행합니다. `setup`은 이미 깔려 있는 에이전트(Claude Code, Codex, Gemini CLI, Grok Build, OpenCode, Oh My Pi, Hermes)를 찾아 연결하고, 공용 Hub의 검증된 교훈 찾기를 켭니다. 이때 보내는 것은 교훈을 찾을 때의 오류 한 줄뿐이며, 비밀값 검사를 먼저 거칩니다. 끄려면 `portwright setup --no-hub`로 설치합니다. 같은 줄을 다시 실행하면 업데이트됩니다.

DeepSeek: OpenCode나 Claude Code로 씁니다([install/adapters/deepseek.md](install/adapters/deepseek.md) 참고).

이미 직접 clone했다면 `"$PW/bin/portwright" setup`만 실행합니다.

### 직접 설치

먼저 [install/README.md](install/README.md)를 봅니다.

짧은 버전은 이렇습니다.

1. 이 저장소를 내 컴퓨터의 안정적인 위치에 clone합니다(설치 안내 참고): `PW="$HOME/tools/portwright"`. 아래 `$PW`는 clone한 디렉터리입니다. `--home`이나 `PORTWRIGHT_HOME`을 지정하지 않으면 노트도 이곳에 저장합니다.
2. 사용하는 Client에 맞는 adapter를 고릅니다.
   - [Claude Code](install/adapters/claude-code.md)
   - [Codex](install/adapters/codex.md)
   - [Hermes](install/adapters/hermes.md)
   - [Gemini CLI](install/adapters/gemini-cli.md)
   - [Cursor](install/adapters/cursor.md)
   - [OpenCode](install/adapters/opencode.md)
   - [Grok Build](install/adapters/grok.md)
   - [Oh My Pi](install/adapters/oh-my-pi.md)
   - [VS Code Copilot](install/adapters/vscode.md)
   - DeepSeek: [OpenCode 또는 Claude Code 경유](install/adapters/deepseek.md)
3. 맞는 설치 명령을 실행합니다. Codex라면 다음과 같습니다.

```sh
"$PW/bin/portwright" client install codex
```

4. Client를 다시 시작하고 Memory와 설치 상태를 확인합니다.

```sh
"$PW/bin/portwright" check
"$PW/bin/portwright" client doctor codex
```

## 사용 방법

평소처럼 에이전트에게 외부 도구를 쓰라고 요청하면 됩니다. Portwright는 에이전트가 답하거나 도구를 호출하기 전에 할 일을 바꿉니다.

1. `bin/portwright preflight <service-id>`를 실행합니다. 현재 디렉터리의 Profile을 먼저 정한 뒤 Procedure, active Lesson, 신선도 상태, 조언용 tier를 돌려줍니다.
2. 명령이 돌려준 Procedure와 active Lesson을 읽습니다.
3. 이미 연결된 백엔드가 있으면 그쪽으로 직접 처리합니다.
4. OAuth 승인처럼 사람만 할 수 있는 단계만 사용자에게 묻습니다.
5. 새 Failure의 root cause를 확인했다면 Lesson draft를 만듭니다. 검사를 통과한 draft만 정식 Memory로 옮깁니다.

아래 로컬 실습(콘텐츠 홈부터 스킬까지)은 네트워크와 자격증명이 필요 없습니다. 필요한 선택 기능은 마지막 표에 따로 정리했습니다. 연습용 가상 이름(`acme-demo`, `demo-app`, `example-org`)을 쓰므로 전체 순환을 연습할 수 있습니다. 예제 내용은 가상의 연습 데이터이며 실제 도구의 사용법이 아닙니다. 실제 도구의 노트는 그 도구의 최신 공식 문서를 보고 채우세요.

### 콘텐츠 홈 정하기

노트는 **콘텐츠 홈**, 곧 내가 소유한 아무 디렉터리에 저장됩니다. `--home`이나 `PORTWRIGHT_HOME`을 지정하지 않으면 clone 자체가 홈입니다. 홈을 따로 두면 노트가 코드 체크아웃과 섞이지 않으며, 빈 디렉터리면 충분합니다. 스키마와 번들 스킬은 계속 clone에서 가져옵니다. `--home`은 `PORTWRIGHT_HOME`보다 우선하며, 다른 홈에서는 이 홈의 비공개 노트가 보이지 않습니다.

`PW`는 [설치 안내](install/README.md)의 clone 디렉터리입니다(경로는 자유이며 공백이 있어도 항상 따옴표로 감싸면 됩니다).

```sh
PW="$HOME/tools/portwright"
export PORTWRIGHT_HOME="$HOME/portwright-notes"   # 또는 모든 명령에 --home "$HOME/portwright-notes"
mkdir -p "$PORTWRIGHT_HOME"
"$PW/bin/portwright" check                         # 빈 홈에서 "0 passed, 0 failed"는 정상
```

### Preflight: 캐시 미스에서 히트까지

```sh
"$PW/bin/portwright" preflight acme-demo
```

빈 홈에서는 처음 줄이 `DERIVE REQUIRED: acme-demo`, `Procedure: (cache miss)`, `Freshness: unknown -> derive-required`, `Tier: confirm`입니다. 오류가 아니라 예상된 첫 응답입니다(종료 코드 0). 미리 써 둔 절차가 없으므로 실제 도구라면 에이전트가 공식 문서에서 현재 절차를 도출해 캐시합니다. 먼저 draft를 만듭니다.

```sh
"$PW/bin/portwright" memory draft procedure acme-demo   # <TODO ...> 표시가 있는 services/_drafts/acme-demo.md 생성
```

실제 draft는 `<TODO ...>`를 공식 문서로 모두 채워야 합니다(템플릿 제목은 한국어이며 그대로 둡니다). 실제 도구 없이 연습하려면 draft를 아래 가상 Procedure로 덮어씁니다.

```sh
cat > "$PORTWRIGHT_HOME/services/_drafts/acme-demo.md" <<'EOF'
---
id: acme-demo
display_name: "Acme Demo (fictional)"
version_tag: "1.2"
last_verified: "2026-10-01"
endpoint:
  type: cli
  server: "acme-demo CLI (fictional)"
human_steps:
  - "없음"
agent_can:
  - "Run the fictional command: acme-demo status"
status: active
distributable: false
---

## 한 줄 요약
Practice note for a made-up tool. Not a real procedure.

## 정답 절차
1. Run `acme-demo status`.

## 하지 말 것
- Do not ask the user for a token.

## 관련 실패 기록
- 없음
EOF
```

그다음 검사하고 승격합니다.

```sh
"$PW/bin/portwright" memory review services/_drafts/acme-demo.md    # READY TO PROMOTE 또는 PROMOTION BLOCKED. 파일은 옮기지 않음
"$PW/bin/portwright" memory promote services/_drafts/acme-demo.md   # PROMOTED: services/_private/acme-demo.md
"$PW/bin/portwright" preflight acme-demo                            # 이제 READY, Procedure: services/_private/acme-demo.md
```

승격 가드가 확인하는 것(모두 통과해야 하며, 하나라도 실패하면 아무것도 옮기지 않습니다).

- draft가 홈 안의 `services/_drafts/` 또는 `failures/_drafts/` 바로 아래에 있고 심볼릭 링크가 아닙니다.
- 노트가 계약을 만족합니다(필드 오류는 `check`에 나옵니다). `<TODO`, `<replace`, `TODO:`, `[REDACT THIS` 표시가 남아 있지 않습니다.
- `install/secret-patterns.json`에 걸리는 비밀 의심 문자열이 없습니다. 패턴 검사이므로 모든 비밀을 찾아내지는 못합니다. 자격증명 값은 노트에 쓰지 마세요.
- Lesson의 `## 진짜 원인`(root cause)이 아직 `unconfirmed`가 아닙니다.
- 대상 파일이 이미 있으면 `--replace` 없이는 덮어쓰지 않으며, `--replace`를 쓰면 먼저 타임스탬프가 붙은 `.bak-` 사본을 남깁니다.

draft의 기본값은 `distributable: false`이므로 `services/_private/`나 `failures/_private/`로 승격됩니다(개인용, gitignore, 배포 제외). 일부러 `distributable: true`로 표시한 노트만 추적 대상 `services/`, `failures/`로 승격됩니다. 승격은 draft를 옮기므로 같은 경로를 다시 승격하면 `draft file does not exist`가 나옵니다. 같은 이름으로 `memory draft`를 다시 실행하면 `DRAFT EXISTS`를 출력하고 편집 내용은 그대로 둡니다.

### Lesson

```sh
TODAY="$(date +%F)"
"$PW/bin/portwright" memory draft lesson acme-demo timeout   # failures/_drafts/$TODAY-acme-demo-timeout.md
cat > "$PORTWRIGHT_HOME/failures/_drafts/$TODAY-acme-demo-timeout.md" <<EOF
---
date: "$TODAY"
service: acme-demo
service_version: "1.2"
status: active
distributable: false
---

## 증상
The fictional status call hangs for 30 seconds.

## 진짜 원인
A made-up proxy setting pointed at a closed port.

## 해결
Unset the proxy variable for this call.

## 다음에 할 일
Check the proxy variable first when the call hangs.
EOF
"$PW/bin/portwright" memory promote "failures/_drafts/$TODAY-acme-demo-timeout.md"
```

원인 섹션이 `unconfirmed` 대신 확인된 원인을 적을 때까지 승격은 막힙니다(생성된 draft는 `unconfirmed`이며 위 파일이 이를 대체합니다). 승격된 Lesson은 해당 Procedure의 관련 실패 기록에 링크되고, 다음 preflight의 `Active Lessons`에 나타납니다.

### 신선도 근거

`fresh`에는 근거가 필요합니다. 공식 문서에서 현재 버전이나 가져온 날짜를 확인해 넘깁니다.

```sh
"$PW/bin/portwright" preflight acme-demo --evidence-version 1.2            # 노트의 version_tag와 같음 -> fresh (버전이 같다는 뜻뿐)
"$PW/bin/portwright" preflight acme-demo --evidence-version 1.3            # 다름 -> stale, derive-required
"$PW/bin/portwright" preflight acme-demo --evidence-fetched-at 2026-09-30  # last_verified 이전·당일 -> fresh, 이후 -> unknown, verify-required
```

근거가 없으면 `unknown`과 `verify-required`입니다. `--evidence-file <텍스트 파일>`은 아래 JEV가 있을 때만 동작하는 선택적 모순 검사를 추가하며, 판정의 보조 근거일 뿐 결론이 아닙니다. Procedure가 `freshness_evidence.url`을 선언하고 `distributable: true`이면 `update`가 공식 문서 페이지를 내려받아 이후 preflight에 쓰도록 캐시합니다.

### 선택: Profile

Profile은 프로젝트 디렉터리를 알맞은 GitHub 계정, 비밀 저장소, 데이터베이스에 묶습니다. 값이 아니라 참조만 적습니다. 아래 완전한 예제로 `<content-home>/profiles/demo-app.md`를 만듭니다(`project_path`는 실제로 존재하는 디렉터리의 절대 경로이며 `injector: none`도 허용).

```sh
mkdir -p "$HOME/demo-project" "$PORTWRIGHT_HOME/profiles"
cat > "$PORTWRIGHT_HOME/profiles/demo-app.md" <<EOF
---
id: demo-app
display_name: Demo App
project_path: $HOME/demo-project
github_account: example-org
env_source:
  kind: none
  injector: none
databases:
  - sqlite:demo
services:
  - acme-demo
default_tier: confirm
host: any
status: active
---

## 한 줄 요약
Demo project profile (fictional).
EOF
"$PW/bin/portwright" check
cd "$HOME/demo-project" && "$PW/bin/portwright" preflight acme-demo
```

출력에 `Profile: demo-app (github example-org, env none, db sqlite:demo)` 줄이 나옵니다. `project_path`가 가장 길게 일치하는 Profile이 이기며, `--profile <id>`나 `--cwd <dir>`로 직접 지정할 수 있습니다. 후보가 여럿이라 모호하고 JEV도 없으면 추측하지 않고 Profile을 `(none)`으로 둡니다. Profile의 `default_tier`는 조언 등급을 올리기만 합니다. `auto`로 적어도 규칙과 JEV 판단이 없을 때의 `confirm`을 낮추지 않습니다.

### 노트 MCP와 스킬 MCP는 서로 다른 서버입니다

| 서버 | 명령 | 도구 | 쓰기 |
|---|---|---|---|
| **노트 MCP** (`portwright`) | `"$PW/bin/portwright" mcp --home "$PORTWRIGHT_HOME"` | `preflight`, `get_note`, `status` | 노트를 수정하지 않음. CLI와 같이 `preflight`는 `_local/` 아래(gitignore)에 로컬 사용 기록을 추가하며 `review`가 읽습니다. 지워도 문제없습니다 |
| **스킬 MCP** (`portwright-skills`) | `"$PW/bin/portwright" skills serve --home "$PORTWRIGHT_HOME"` | `search_skills`, `load_skill`, `read_skill_file`, `create_skill`, `update_skill` | `create_skill`, `update_skill`은 로컬 스킬 폴더에 씁니다 |

둘 다 네트워크 리스너가 없는 로컬 stdio 서버입니다. [설치 안내](install/README.md)의 공통 명령·인수와 사용하는 Client의 공식 MCP 문서를 보고 등록합니다. Claude Code, Oh My Pi, Codex, Gemini CLI, OpenCode, Grok Build는 `client install`/`portwright sync`가 두 서버를 직접 등록하고(`~/.claude.json`, `~/.omp/agent/mcp.json`, `~/.codex/config.toml`의 관리 영역, `~/.gemini/settings.json`, `~/.config/opencode/opencode.json`, `~/.grok/config.toml`의 관리 영역) `client doctor`가 `mcp=ok|missing|stale`을 보여 줍니다. Client 없이 노트 MCP가 응답하는지 보려면 다음을 실행합니다.

```sh
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"smoke","version":"0"}}}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}' | "$PW/bin/portwright" mcp --home "$PORTWRIGHT_HOME"
```

이것은 서버가 stdio로 응답한다는 것만 보여 주며, 특정 Client의 UI에 표시된다는 증거는 아닙니다.

스킬 소비 기본: `"$PW/bin/portwright" skills list`와 `"$PW/bin/portwright" skills get portwright-tool-use`는 번들 스킬 두 개를 출력합니다. 내 스킬 폴더를 스킬 MCP로 노출하려면 `<content-home>/_local/skills.json`에 절대 경로를 적습니다. 각 폴더에는 `<스킬-이름>/SKILL.md`가 있고, 머리말에 폴더 이름과 같은 `name`과 `description`이 있어야 합니다.

```json
{"local":{"mine":"/work/my-skills"}}
```

개인 Hub를 설정하지 않으면 스킬 MCP는 `remote_unavailable`을 알리고 로컬 폴더만 제공합니다. `skills status`와 `skills stage`는 비공개 작업 저장소가 필요하므로 외부 사용자용이 아닙니다(공개 clone에서는 종료 코드 2로 그렇게 알립니다).

### 네트워크, 키, 초대가 필요한 기능

| 기능 | 필요한 것 | 없으면 |
|---|---|---|
| `check`, `preflight`, `memory`, `review`, 두 MCP 서버 | Python 3와 clone | 부족한 것 없음 |
| JEV 판단(모호한 Profile, 위험 tier, 모순 검사) | 선택 사항인 유료 `TYPESAFE_API_KEY` 환경변수와 네트워크 | 결정적 대체 동작: Tier `confirm`, Freshness `unknown`, 모호한 Profile은 미결정. `status`에 `jev_mode: none` 표시 |
| `update` (새 공유 노트, 근거 문서 다운로드) | clone이 `origin` 원격(`main` 브랜치)이 있는 git 체크아웃이어야 하고 네트워크 필요. 콘텐츠 홈을 따로 두었다면 `--home`으로 clone을 가리킵니다: `"$PW/bin/portwright" update --dry-run --home "$PW"` 후 `--dry-run` 없이 실행. 노트만 있는 홈에는 `VERSION`과 git 기록이 없어 `update`가 종료 코드 2로 실패합니다 | 가진 노트를 그대로 사용 |
| 공유 공개 Hub (`hub sync`, 제출 도구) | 운영자가 발급한 초대 토큰. `_local/hub/config.json`에 적은 환경변수 이름으로 프로세스에 전달 | 로컬 노트만 사용. 설정이 없으면 `hub sync`는 종료 코드 2로 "Hub not configured"를 알림 |
| 회사 Hub | 승인되지 않았고 사용할 수 없음 | — |

자격증명 값을 명령, Client 설정, 노트, URL에 붙여 넣지 마세요. Hub 설정과 한계는 [역할과 범위](docs/roles-and-scope_KR.md)를 참고하세요.

기타 명령: `"$PW/bin/portwright" browser select --candidates candidates.json --goal "<text>"`(후보 목록 파일, JEV가 있으면 사용), `"$PW/bin/portwright" review --days 90 --no-write`(캐시가 말하는 다음 개선점, 추측이 아니라 카운팅).

예시는 이렇게 말할 수 있습니다.

- "이 preview를 배포하기 전에 Vercel 캐시 노트부터 확인해줘."
- "Notion OAuth 여는 법을 알려주기 전에 현재 경로를 먼저 확인해줘."
- "지난번 Supabase 교훈을 보고 같은 오류를 반복하지 않게 해줘."

## 참고 자료

Portwright v1의 구조는 이 저장소 안의 설계 문서를 기준으로 합니다.

- [ARCHITECTURE.md](ARCHITECTURE.md): 여섯 목적, 게이트웨이가 없는 이유, 2.0.0 프로파일 라우터
- [HANDOFF.md](HANDOFF.md): 승인된 v1과 2.0.0 작업 순서
- [CONTEXT.md](CONTEXT.md): Procedure, Lesson, Verify-before-instruct 같은 용어 설명
- [FUTURE.md](FUTURE.md): 나중으로 미룬 게이트웨이, 정책, 감사 아이디어

외부 참고 자료:

- [Model Context Protocol](https://modelcontextprotocol.io/): MCP 클라이언트와 서버가 도구를 연결하는 기본 패턴
- [OpenAI Terms of Use](https://openai.com/policies/row-terms-of-use/): ChatGPT 출력물의 소유권과 사용 조건

## 참고한 저장소와 선행 연구

Portwright가 작은 이유는, 부분 부분을 이미 남들이 풀어 놨기 때문입니다. 무엇을 어디서 가져왔는지 적습니다.

| 저장소 | 가져온 것 |
|---|---|
| [changeroa/gisul](https://github.com/changeroa/gisul) | 원격 제공 구조. Git main → CI 검증 → 커밋에 고정된 불변 릴리스 → 해시 검증 읽기 → 승격·롤백 포인터. 직접 만들지 않고 공개 노트 제공 백엔드로 그대로 재사용합니다. |
| [tsouth89/toolport](https://github.com/tsouth89/toolport) | 항상 노출되는 도구 표면을 작게 두고 참조부터 돌려주는 방식, 그리고 기계적 측정(스키마 토큰·지연)과 모델 품질 평가를 분리하는 습관. |
| [upstash/context7](https://github.com/upstash/context7) | 캐시 키에 도구 버전을 박아 두고, 버전이 다르면 믿지 말고 다시 도출한다는 원칙. |
| [os-tack/docfresh](https://github.com/os-tack/docfresh) | 검증 시점의 upstream 기준점을 기록하고 지금 기준점과 다르면 stale로 보는 방식. 신선도 판정표의 결정적 절반입니다. |
| [chopratejas/invalidate](https://github.com/chopratejas/invalidate) | TypeSafe Jev 패턴. 저장된 사실에 값싼 예·아니오 판정을 걸고, 질문이나 지시문은 근거로 치지 않는 규칙. |
| [mem0ai/mem0](https://github.com/mem0ai/mem0) | 모순이 생기면 지우지 말고 덮어쓰거나 순위를 낮추는 방식. Lesson의 `status: stale` 모델이 여기서 왔습니다. |
| [microsoft/playwright-mcp](https://github.com/microsoft/playwright-mcp), [browser-use/browser-use](https://github.com/browser-use/browser-use) | 화면 요소를 번호나 `[ref=eN]` 후보 목록으로 직렬화해 판단 모델이 참조로 하나를 고르게 하는 형식. |
| [browserbase/stagehand](https://github.com/browserbase/stagehand), [OSU-NLP-Group/Mind2Web](https://github.com/OSU-NLP-Group/Mind2Web) | "후보 모으기"와 "하나 고르기"를 분리하고, 값싼 모델이 먼저 추리게 하는 2단계 구조. |
| [calghar/gh-account-switcher](https://github.com/calghar/gh-account-switcher), [yinklylab/git-switch](https://github.com/yinklylab/git-switch) | 프로파일을 계정·identity·키의 묶음으로 보는 정의와 `doctor` 식 자체 점검. |
| [jdx/mise](https://github.com/jdx/mise), [Shopify/shadowenv](https://github.com/Shopify/shadowenv) | 디렉터리 기반 해상도와 명명된 오버레이, 그리고 설정을 자동 적용하기 전에 그 디렉터리를 신뢰하는지 먼저 따지는 모델. |
| [1mcp-app/agent](https://github.com/1mcp-app/agent) | 프로젝트 루트의 dotfile이 그 프로젝트의 에이전트 컨텍스트를 결정한다는 패턴. |
| [vercel-labs/skills](https://github.com/vercel-labs/skills), [numman-ali/openskills](https://github.com/numman-ali/openskills) | 설치 출처와 콘텐츠 해시를 기록하고, 출처가 불분명하면 갱신하지 않는 계약. 다만 "비우고 다시 복사"하는 갱신 방식은 로컬 노트를 지우기 때문에 일부러 가져오지 않았습니다. |
| [Composio](https://composio.dev/), [Model Context Protocol](https://modelcontextprotocol.io/) | 연결 백엔드. Portwright는 백엔드에 종속되지 않고, 실제로 실행할 수 있는 쪽을 씁니다. |
| Lunar MCPX, Lasso, ContextForge | 게이트웨이 엔진 후보로 검토한 뒤 일부러 채택하지 않았습니다. allow/block 모델에는 사람이 개입하는 단계가 없고, 그래서 Portwright의 등급은 조언으로 남았습니다. [FUTURE.md](FUTURE.md)와 `docs/adr/0003` 참고. |

이 조합 전체를 덮는 기존 프로젝트는 없습니다. 연결과 사용 절차를 프로파일에 묶고, 원인이 확인된 실패 캐시를 쌓고, 개인 노트는 절대 배포하지 않으며, Client에 종속되지 않고 전달한다는 조합입니다.

## 라이선스와 이미지 출처

MIT 라이선스입니다. 전문은 [LICENSE](LICENSE)에 있습니다. Copyright (c) 2026 foxion37. MIT는 코드와 `services/`·`failures/` 메모 모두에 적용되며, 아래 커버 이미지만 별도 출처 표기를 따릅니다.

커버 이미지: 저장소 소유자가 2026-06-23에 제공한 ChatGPT 생성 이미지입니다. Portwright의 GitHub 커버로 사용합니다. OpenAI 이용약관은 법이 허용하는 범위에서 Output에 대한 OpenAI의 권리, 소유권, 이익을 사용자에게 양도한다고 설명합니다. 다만 사용자는 해당 출력물을 쓰는 일이 법과 용도에 맞는지 직접 확인해야 합니다.

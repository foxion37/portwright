# Portwright

![Portwright 커버: LLM 에이전트가 도구 사용 경로를 기억하는 장면](./assets/portwright-cover.png)

> LLM 에이전트를 위한 도구 사용 기억 레이어입니다. Portwright는 에이전트가 외부 도구를 어떻게 연결했는지, 무엇 때문에 실패했는지, 어떤 단계만 사람에게 맡겨야 하는지 기억하게 합니다.

영문 사본: [README.md](README.md)

**한마디로:** AI 에이전트가 외부 서비스를 쓰다 겪은 실패와 해결법을 기억해, 같은 실수를 다시 하지 않게 해 주는 도구입니다.

에이전트가 Vercel, GitHub, Cloudflare 같은 서비스를 다루다 막히면, 그때 확인한 올바른 절차와 교훈을 노트로 남깁니다. 다음 작업에서는 그 노트를 먼저 보고 시작합니다. 원하면 검증된 교훈을 공용 Hub로 다른 사용자들과 나눌 수 있어서, 누군가 한 번 겪은 실패를 다른 사람의 에이전트는 겪지 않게 됩니다.

## 3분 만에 시작하기

코드를 몰라도 됩니다. 터미널에 한 줄을 붙여 넣을 수 있으면 충분하고, 비개발자도 그대로 따라 할 수 있습니다. macOS, Linux 또는 Windows, `git`, Python 3.9 이상, 그리고 이미 설치된 AI 에이전트가 하나 이상 필요합니다(Claude Code, Codex, Gemini CLI, Grok Build, OpenCode, Oh My Pi, Hermes 중 하나).

1. **설치합니다.** 터미널에 다음 한 줄을 붙여 넣습니다.

   ```sh
   curl -fsSL https://raw.githubusercontent.com/foxion37/portwright/main/install.sh | sh
   ```

   Windows에서는 PowerShell에 다음 한 줄을 붙여 넣습니다.

   ```powershell
   irm https://raw.githubusercontent.com/foxion37/portwright/main/install.ps1 | iex
   ```

   이미 깔려 있는 에이전트를 찾아 연결합니다. 연결된 에이전트마다 `[OK] claude-code: ... mcp=ok`처럼 `[OK]` 줄이 하나씩 나옵니다.
2. **에이전트를 다시 시작합니다.** 그래야 새 안내를 읽습니다.
3. **평소처럼 에이전트를 씁니다.** 배포, PR 만들기, 서비스 설정을 부탁하면 됩니다. 이제 에이전트는 도구를 건드리기 전에 그 도구에 대해 알아낸 것을 먼저 읽고, 정말 사람이 해야 하는 단계만 묻습니다.

지금까지 무엇을 배웠는지 보려면:

```sh
portwright report
```

`portwright: command not found`가 나오면 셸 설정 파일에 `export PATH="$HOME/.local/bin:$PATH"`를 추가하거나(필요할 때 설치 프로그램이 이 줄을 알려 줍니다) `~/.local/bin/portwright report`로 실행하세요. Windows에서는 설치 프로그램이 `%USERPROFILE%\.local\bin`을 사용자 PATH에 추가하니 새 터미널을 여세요. 업데이트는 같은 설치 줄을 다시 실행하면 됩니다.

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

## 설치 방법

위 한 줄은 Portwright를 `~/.local/share/portwright`에 clone하고(`PORTWRIGHT_DIR`로 바꿀 수 있습니다), `~/.local/bin/portwright` 링크를 만든 뒤 `portwright setup`을 실행합니다. `setup`은 찾은 에이전트를 연결하고 공용 Hub의 검증된 교훈 찾기를 켭니다. 이때 보내는 것은 교훈을 찾을 때의 오류 한 줄뿐이며, 비밀값 검사를 먼저 거칩니다. 끄려면 `portwright setup --no-hub`로 설치합니다.

DeepSeek: OpenCode나 Claude Code로 씁니다([install/adapters/deepseek.md](install/adapters/deepseek.md) 참고). Cursor와 VS Code Copilot은 직접 해야 하는 단계가 있고, 한 줄 스크립트 없이 설치할 때도 마찬가지입니다. [설치 안내](install/README_KR.md)부터 보세요.

## 사용 방법

평소처럼 에이전트에게 외부 도구를 쓰라고 요청하면 됩니다. Portwright는 에이전트가 답하거나 도구를 호출하기 전에 할 일을 바꿉니다.

1. `portwright preflight <service-id>`를 실행합니다. 현재 디렉터리의 Profile을 먼저 정한 뒤 Procedure, active Lesson, 신선도 상태, 조언용 tier를 돌려줍니다.
2. 명령이 돌려준 Procedure와 active Lesson을 읽습니다.
3. 이미 연결된 백엔드가 있으면 그쪽으로 직접 처리합니다.
4. OAuth 승인처럼 사람만 할 수 있는 단계만 사용자에게 묻습니다.
5. 새 Failure의 root cause를 확인했다면 Lesson draft를 만듭니다. 검사를 통과한 draft만 정식 Memory로 옮깁니다.

예시 요청:

- "이 프리뷰를 배포하기 전에 캐시된 Vercel 노트를 먼저 봐."
- "Notion OAuth 여는 방법을 알려 주기 전에 현재 경로를 확인해."
- "지난번 Supabase 교훈을 써서 같은 오류를 반복하지 마."

[안내서](docs/guide_KR.md)에서 가상의 연습 데이터로 전체 흐름을 처음부터 끝까지 따라 할 수 있습니다. 네트워크와 자격증명이 필요 없습니다. 별도 콘텐츠 홈, 캐시 미스와 히트, Lesson, 신선도 근거, Profile, 로컬 MCP 서버 두 개를 다룹니다.

## 아닌 것

게이트웨이, 정책 엔진, 백그라운드 서버, 감사 파이프라인이 아니고, 인터넷의 모든 도구를 미리 채워 둔 등록소도 아닙니다. 절차와 교훈을 보관하고, 에이전트는 행동하기 전에 그것을 읽습니다.

## 더 알아보기

- [안내서](docs/guide_KR.md): 왜 만들었는지, 작동 방식, 전체 실습, 네트워크나 키가 필요한 기능, 참고한 저장소
- [설치 안내](install/README_KR.md): 직접 설치와 에이전트별 adapter
- [역할과 범위](docs/roles-and-scope_KR.md): 사용자별로 할 수 있는 일과 공용 Hub
- [ARCHITECTURE_KR.md](ARCHITECTURE_KR.md), [CONTEXT.md](CONTEXT.md)(용어집), [CHANGELOG.md](CHANGELOG.md)
- [CONTRIBUTING.md](CONTRIBUTING.md): 기여 방법

## 라이선스와 이미지 출처

MIT 라이선스입니다. 전문은 [LICENSE](LICENSE)에 있습니다. Copyright (c) 2026 foxion37. MIT는 코드와 `services/`·`failures/` 메모 모두에 적용되며, 아래 커버 이미지만 별도 출처 표기를 따릅니다.

커버 이미지: 저장소 소유자가 2026-06-23에 제공한 ChatGPT 생성 이미지입니다. Portwright의 GitHub 커버로 사용합니다. OpenAI 이용약관은 법이 허용하는 범위에서 Output에 대한 OpenAI의 권리, 소유권, 이익을 사용자에게 양도한다고 설명합니다. 다만 사용자는 해당 출력물을 쓰는 일이 법과 용도에 맞는지 직접 확인해야 합니다.

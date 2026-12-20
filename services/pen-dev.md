---
id: pen-dev
display_name: pen.dev (formerly Pencil)
version_tag: "pen.dev docs (docs.pen.dev, 2026-11-30); @pen.dev/cli 0.3.19; desktop app Pen.app 1.2.27 (bundle checked on macOS)"
last_verified: "2026-11-30"
endpoint:
  type: mcp
  server: "pen.dev desktop app or IDE extension, local stdio MCP server registered as `pencil` (Claude Code tool prefix mcp__pencil__*); headless alternative: npm CLI `pen` (@pen.dev/cli)"
human_steps:
  - "Install the pen.dev desktop app (or IDE extension) and keep it running with the target .pen document open."
  - "Turn on the client once in Settings → MCP (for example Claude Code CLI or Codex CLI), then restart the external client."
  - "CLI only: sign in once with `pen login`, or create an organization CLI key (Developer Keys in the pen.dev web app) for CI."
agent_can:
  - "Check the live MCP tool list and call get_app_state() to confirm which document is open before editing."
  - "Launch the desktop app on macOS (open -a Pen) when the MCP client reports it cannot reach the app."
  - "Run headless edits and exports with the pen CLI (pen --in/--out/--prompt, pen interactive -o, pen --export) once authenticated."
status: active
distributable: true
freshness_evidence:
  url: https://docs.pen.dev/getting-started/ai-integration
---

## 한 줄 요약
Pencil 은 pen.dev 로 이름이 바뀌었다. 외부 AI 클라이언트는 실행 중인 데스크톱 앱(또는 IDE 확장)이 열고 있는 .pen 문서를 로컬 MCP 서버 `pencil` 로 다루고, GUI 없이 쓸 때는 npm CLI `pen` 을 쓴다.

## 정답 절차
1. **MCP 켜기(앱 경로)**: 공식 문서 흐름은 앱에서 .pen 문서를 연 뒤 Settings → MCP 에서 해당 클라이언트(Claude Code CLI, Codex CLI, Gemini CLI, OpenCode CLI, Kiro CLI, Claude Desktop 등, 설치 버전이 보여 주는 목록)를 켜고, 클라이언트를 재시작해 클라이언트의 MCP 목록에 `pencil` 이 보이는지 확인하는 것이다. pen.dev 가 시작할 때 지원 통합을 설정하고, 켜면 그 클라이언트의 MCP 설정 파일에 `pencil` 항목이 추가·갱신되며 끄면 지워진다. 이름 `pencil` 은 예약어라 직접 같은 이름으로 서버를 등록하지 않는다. 별도 npm MCP 패키지 설치는 절차에 없다(`@pen.dev/mcp-server` 는 npm 레지스트리에 없음, 2026-11-30 확인).
2. **앱이 떠 있어야 한다**: MCP 서버는 stdio 로 클라이언트와 말하고, 실행 중인 pen.dev 앱과는 로컬 Unix 소켓(macOS/Linux)으로 이어진다. 연결이 안 되면 앱이 실행 중이고 대상 .pen 문서가 열려 있는지 먼저 본다. macOS 에서는 `open -a Pen`(앱 이름은 Pen)으로 띄울 수 있다. 앱 번들 안에 MCP 바이너리가 있다: `/Applications/Pen.app/Contents/Resources/app.asar.unpacked/out/mcp-server-darwin-arm64`(Mach-O arm64, Pen.app 1.2.27 에서 확인). 직접 실행할 필요는 없고, `--help` 에 나온 플래그는 -app, -agent, -conversation_id, -disable_save_tool, -enable_open_canvas, -enable_spawn_agents, -enable_start_task 이다.
3. **도구 목록**: 공식 문서의 공개 MCP 도구는 `get_style`, `read_skill`, `get_app_state`, `execute`, `comments`, `save`(서버를 `--disable_save_tool` 로 띄우지 않았을 때), `browser`(서버가 데스크톱 앱을 대상으로 할 때), `spawn_agents`(`--enable_spawn_agents` 일 때)다. 사진·화면 캡처와 내보내기는 별도 도구가 아니라 `execute` 안의 `TakeScreenshot()` / `Export()` 로 한다. 문서가 직접 "클라이언트의 실제 도구 목록을 확인하라"고 하므로 설치 버전마다 다를 수 있다. 처음에는 `read_skill()` 로 스키마·execute 사용법을 읽고, 편집 전에 `get_app_state()` 로 활성 문서를 확인한다. 문서가 여러 개일 수 있으니 프롬프트에 .pen 파일 전체 경로를 적는다.
4. **.pen 파일**: 공식 문서는 JSON 기반 형식(`version` 필드로 스키마 식별, JSON 주석 허용)이라고 하며, 형식은 예고 없이 바뀔 수 있다고 한다. 읽어서 구조를 확인하는 것은 문서화돼 있지만, 수정은 JSON 직접 편집이 아니라 pen.dev·MCP 도구·CLI 로 하라고 한다(Git 충돌도 JSON 수동 병합 금지). 열기 전에 원본을 보존하고, 앱이 지원하지 않는 형식이라고 하면 앱을 업데이트한다. 데스크톱의 기존 파일은 File → Save(Cmd/Ctrl+S) 해야 원본이 바뀌고, 새 문서는 초안으로 자동 저장되며 프로젝트 폴더로 저장하려면 Save As 를 쓴다.
5. **헤드리스/CLI**: Node.js 22.19 이상에서 `npm install -g @pen.dev/cli`, 확인은 `pen version`(`pen --version` 아님). 인증이 필요하다: `pen login` 또는 환경변수 `PEN_CLI_KEY`(조직 범위 CLI 키, 저장된 세션보다 우선). `pen --out out.pen --prompt "..."`(수정은 `--in`), 내보내기는 `pen --in d.pen --export d.png`(JPEG/WEBP/PDF/SVG 는 `--export-type` 명시, 확장자로 판별되지 않으며 실패해도 종료코드가 0일 수 있으니 파일 생성 확인). MCP 도구를 직접 부르려면 `pen interactive -o out.pen`(GUI 없는 헤드리스, `save()` 로 기록 후 `exit()`) 또는 `pen interactive -a desktop -i x.pen`(실행 중인 앱에 연결). 전체 도구 설명은 `pen interactive --help`. CI 에서 Claude 에이전트를 쓰면 `ANTHROPIC_API_KEY` 도 필요하다.
5a. **Orca 봇 등록(2026-12-05 확인)**: 앱 Settings 목록에 Orca가 없으니 번들 바이너리를 직접 등록한다: `orca bot tools add "/Applications/Pen.app/Contents/Resources/app.asar.unpacked/out/mcp-server-darwin-arm64 -app desktop -agent <봇이름>" --name pen`(이름 `pencil` 금지). 앱이 꺼져 있으면 `transport not connected to app: desktop` 오류가 나니 `open -a Pen` 후 재시도. stdio 핸드셰이크와 `get_app_state` 응답 확인(Pen.app 2.0.1).
5b. 다른 맥의 Pen.app에 붙일 때(2026-12-05 확인, 한 맥의 봇에서 다른 맥의 앱으로): `orca bot tools add "ssh -o BatchMode=yes <원격-호스트> <위 바이너리 경로> -app desktop -agent <봇이름>" --name pen-remote`(`<원격-호스트>`는 키 인증이 되는 SSH 호스트 별칭). 앱 쪽 허용 창은 없다. 등록 직후 수동 stdio 시험은 응답이 늦었지만, 다음 대화에서 로드된 `get_app_state` 로 열린 문서 목록을 확인했다.
6. 실패하면 먼저 `failures/` 폴더에서 같은 서비스 기록을 확인한다.

## 하지 말 것
- 옛 도구 이름(`batch_design`, `batch_get`, `get_editor_state`, `snapshot_layout` 등)을 부르지 않는다. 현재 공식 도구 표와 설치된 앱의 번들 스킬에 없다. 편집·조회·스크린샷은 `execute` 로 한다.
- .pen JSON 을 손으로 고치거나 Git 충돌을 JSON 편집으로 풀지 않는다. 읽기는 가능하지만 쓰기는 앱·MCP·CLI 로만 한다.
- macOS 접근성/화면 기록 권한이나 UI 자동화(Cmd+N 등)를 요구하지 않는다. MCP·CLI 경로에는 필요 없다는 것이 공식 문서의 전제다(문서가 권한을 명시적으로 말하지는 않음, 아래 검증 범위 참고).
- `pencil` 이라는 이름으로 직접 MCP 서버 항목을 만들거나, MCP 설정 파일의 `pencil` 항목을 손으로 고치지 않는다. Settings → MCP 토글로 관리한다.
- CLI 의 `PEN_CLI_KEY`, `~/.pencil/session-cli.json`, 에이전트 API 키를 노트·로그·커밋에 남기지 않는다.
- 폰트는 Google Fonts 안에서 고른다. 번들 스킬이 "All Google fonts are available"이라고 하므로 Google Fonts 에 없는 Pretendard 를 .pen 안에 쓰지 않고 `Noto Sans KR` 등을 쓴다(코드 구현에서는 따로 Pretendard 를 써도 된다). 아이콘 라이브러리는 스키마상 `lucide`, `feather`, `Material Symbols Outlined/Rounded/Sharp`, `phosphor` 만 유효하다. 없는 아이콘 이름은 `execute` 결과의 경고로 돌아오니 다음 호출에서 고친다.
- `execute` 가 반환한 경고, 특히 순환 크기("fit_content 부모 안의 모든 자식이 fill_container") 경고는 무시하지 않는다. 번들 스킬이 같은 함정을 설명한다. 부모에 고정 크기를 주거나 자식 중 하나를 고정 크기로 둔다.

## 검증 범위
- 확인함(2026-11-30): docs.pen.dev 의 Installation, AI Integration, .pen Files, The .pen Format, pen.dev CLI, Troubleshooting 페이지. `@pen.dev/cli` 0.3.19 의 npm 메타데이터와 README. macOS 에 설치된 Pen.app 1.2.27 의 번들 구조, 번들 MCP 바이너리의 존재와 `--help`, 번들 스킬 문서(`out/skills/pen-dev`). 현재 번들 스킬과 공식 도구 표에는 옛 도구 이름이 없다.
- 확인 못 함: 실제 MCP 핸드셰이크로 얻은 라이브 도구 목록(앱을 실행하지 않았음). 공식 표 밖에서 번들 바이너리 플래그에만 보이는 `open_canvas`, `start_task` 도구의 존재와 동작은 문서에 없다. 로컬에 저장된 .pen 파일이 실제로 평문 JSON 인지는 직접 열어 보지 않았고, 옛 노트의 "암호화돼 있다"는 주장은 공식 문서(JSON 기반, 구조를 읽는 방법을 안내)와 맞지 않아 삭제했다. 옛 노트의 `batch_design` + 절대 `filePath` 로 파일을 바로 만든다는 방법은 현재 도구 표에서 확인되지 않아 절차에서 뺐다(현재 `execute`/`save` 에 파일 경로 인자가 있는지는 문서에 없음). 접근성/화면 기록 권한 불필요 여부, 앱 미실행 시 정확한 오류 문구(`transport not connected to app: desktop`)는 2026-07 관찰이고 현재 문서에는 없다. 개별 아이콘 이름의 존재 여부는 확인하지 않았다.
- 소스끼리 어긋남: `@pen.dev/cli` README 는 `--workspace, -w <path>`(폴더 경로)와 export 형식 png/jpeg/webp/pdf 라고 하고, 공식 CLI 문서는 `--workspace <slug>`(클라우드 워크스페이스), 폴더는 `--repo, -C`, export 에 svg 포함이라고 한다. 더 새로운 쪽인 공식 문서를 기준으로 쓰되 실제 플래그는 설치된 `pen --help` 로 확인한다. CLI 문서의 `--tasks` 는 첫 성공 작업 뒤 종료하므로 작업마다 `pen` 을 따로 실행한다. 다른 OS 앱과 IDE 확장(VS Code/Cursor)은 문서만 읽었고 직접 확인하지 않았다.

## 출처
- https://docs.pen.dev/getting-started/ai-integration (MCP 연결, 공개 도구 표; 문서 사이트 내부 링크는 아직 docs.pencil.dev 호스트를 쓴다)
- https://docs.pen.dev/getting-started/installation (설치, Settings → MCP, CLI 설치)
- https://docs.pen.dev/core-concepts/pen-files (.pen 파일 저장·Git)
- https://docs.pen.dev/for-developers/the-pen-format (JSON 형식, 스키마)
- https://docs.pen.dev/for-developers/pen-cli (CLI 옵션, interactive/headless, 인증, 환경변수)
- https://docs.pen.dev/troubleshooting (MCP·CLI 문제 해결)
- https://www.npmjs.com/package/@pen.dev/cli (README, 0.3.19)

## 관련 실패 기록
- 없음 (failures/ 에 pen.dev 관련 기록 없음)

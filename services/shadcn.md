---
id: shadcn
display_name: shadcn/ui MCP
version_tag: "shadcn CLI latest (npx shadcn@latest mcp), checked 2026-12-05"
last_verified: "2026-12-05"
endpoint:
  type: mcp
  server: "shadcn CLI built-in stdio MCP (npx -y shadcn@latest mcp)"
human_steps:
  - "없음"
agent_can:
  - "Register with orca bot tools add \"npx -y shadcn@latest mcp\" --name shadcn"
  - "Search, view and get add commands for registry items (needs components.json in the project)"
status: active
distributable: true
freshness_evidence:
  url: https://ui.shadcn.com/docs/mcp
---

## 한 줄 요약
shadcn CLI에 내장된 stdio MCP로 레지스트리 컴포넌트를 찾고 add 명령을 얻는다. 계정·키 불필요.

## 정답 절차
1. Orca 봇: `orca bot tools add "npx -y shadcn@latest mcp" --name shadcn`. 도구는 다음 대화부터 mcp__shadcn_* 로 로드된다.
2. Claude Code 등: `npx shadcn@latest mcp init --client claude`.
3. 검색·목록 도구는 프로젝트에 components.json이 있어야 한다. 없으면 오류.
4. MCP는 읽기 전용이고 파일 쓰기는 `npx shadcn@latest add`로 한다.

## 하지 말 것
- 사람에게 API 키나 로그인을 요청하지 않는다(필요 없음).

## 관련 실패 기록
- 없음

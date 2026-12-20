---
id: figma
display_name: Figma MCP server
version_tag: "remote MCP https://mcp.figma.com/mcp, checked 2026-12-05"
last_verified: "2026-12-05"
endpoint:
  type: mcp
  server: "Remote MCP https://mcp.figma.com/mcp (OAuth, allowlisted clients only) or desktop MCP http://127.0.0.1:3845/mcp"
human_steps:
  - "허용 클라이언트(Claude Code 등)에서 Figma OAuth 로그인 1회"
  - "데스크톱 방식: Figma 앱 Dev Mode에서 Enable desktop MCP server (Dev/Full 유료 시트)"
agent_can:
  - "Register the remote MCP in an allowlisted client (claude mcp add figma --transport http https://mcp.figma.com/mcp)"
  - "Register the local desktop MCP URL once the app server is on"
status: active
distributable: true
freshness_evidence:
  url: https://help.figma.com/hc/en-us/articles/39889246888855-Gemini-CLI-and-Figma-Set-up-the-MCP-server
---

## 한 줄 요약
Figma 공식 MCP. 원격은 허용 목록 클라이언트만 OAuth가 되고, Orca 봇은 데스크톱 MCP(127.0.0.1:3845)로 붙여야 한다.

## 정답 절차
1. Claude Code: `claude mcp add figma --transport http https://mcp.figma.com/mcp` 후 OAuth.
2. Orca 봇: `orca bot tools add https://mcp.figma.com/mcp` 는 되지만 `orca bot tools connect figma` 가 "This app isn't supported yet" (2026-12-05). 동적 등록 api.figma.com/v1/oauth/mcp/register 가 비허용 클라이언트에 403.
3. 대안(큐 결정 2026-12-05): Figma 데스크톱 앱 `brew install --cask figma`(Developer ID Figma, Inc. T8RA8NE3B7, 공증 확인) → 로그인 → 디자인 파일 열고 Dev Mode(Shift+D) → inspect 패널 MCP 서버 → 데스크톱 MCP 서버 켜기(Enable desktop MCP server. 한글판 화면에서는 'Figma 플러그인 자동 설치'와 클라이언트 스위치가 함께 보였고 이 상태에서 3845가 열려 있었다) → `lsof -iTCP:3845 -sTCP:LISTEN` 확인 → `orca bot tools add http://127.0.0.1:3845/mcp --name figma-desktop`. 데스크톱 앱 로그인은 기본 브라우저로 넘어가 Google 로그인을 하므로 사람 손이 필요하다.
3a. 다른 맥의 Figma에 붙일 때(2026-12-05 확인, 한 맥의 봇에서 다른 맥의 Figma로): 3845는 127.0.0.1에만 열리므로 `orca bot tools add "ssh -o BatchMode=yes <원격-호스트> PATH=/opt/homebrew/bin:\$PATH npx -y mcp-remote http://127.0.0.1:3845/mcp --transport http-only" --name figma-desktop`(`<원격-호스트>`는 키 인증이 되는 SSH 호스트 별칭). 도구 10개, `get_metadata` 로 페이지 목록 읽기 확인. 원격 맥이 켜져 있고 Figma 앱에 파일이 열려 있어야 한다.
4. 무료·View 시트는 월 호출 한도가 작다(약 6~20회).

## 하지 말 것
- Orca에서 막힌 상태로 비밀번호 로그인을 시도하지 않는다(OAuth 클라이언트 등록 단계에서 막힘).

## 관련 실패 기록
- 없음

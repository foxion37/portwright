---
id: adobe-creativity
display_name: Adobe for Creativity MCP
version_tag: "remote MCP https://adobe-creativity.adobe.io/mcp, protocol 2025-06-18, checked 2026-12-05"
last_verified: "2026-12-05"
endpoint:
  type: mcp
  server: "Remote Streamable HTTP MCP https://adobe-creativity.adobe.io/mcp, OAuth via ims-na1.adobelogin.com"
human_steps:
  - "Adobe 계정으로 OAuth 동의(허용된 클라이언트에서)"
agent_can:
  - "Check protected-resource metadata at /.well-known/oauth-protected-resource/mcp"
status: active
distributable: true
freshness_evidence:
  url: https://adobe-creativity.adobe.io/.well-known/oauth-protected-resource/mcp
---

## 한 줄 요약
Photoshop·Illustrator·Firefly 등을 묶은 Adobe 공식 원격 MCP. Orca bot tools로는 등록되지 않으니 허용된 클라이언트(Claude.ai·Claude Desktop 커넥터)로 붙인다.

## 정답 절차
1. Claude.ai 또는 Claude Desktop: 설정 → 커넥터에서 Adobe for Creativity 추가, Adobe 계정으로 로그인.
2. Orca 봇: `orca bot tools add https://adobe-creativity.adobe.io/mcp` 는 2026-12-05 "Can't reach this app" 으로 실패(무인증 요청 403). 지원될 때까지 쓰지 않는다.
3. 애드온 개발이 목적이면 Express 개발자 MCP `npx @adobe/express-developer-mcp`.

## 하지 말 것
- Orca 등록 실패를 계정 문제로 보고 사람에게 재로그인을 시키지 않는다.

## 관련 실패 기록
- 없음

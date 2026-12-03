---
id: deepseek-api
display_name: "DeepSeek API"
version_tag: "DeepSeek API docs / V4.1 (2026-11-30)"
last_verified: "2026-11-30"
endpoint:
  type: api
  server: "https://api.deepseek.com"
human_steps:
  - "최초 DeepSeek Platform 계정·결제 승인, 필요한 경우 API 키 1회 생성"
agent_can:
  - "기존 보안 저장소에서 DEEPSEEK_API_KEY를 런타임에 불러오기"
  - "OpenAI 호환 SDK나 REST API로 현재 지원 모델 호출하기"
  - "401·402·429·5xx 오류를 구분해 안전하게 복구하기"
status: active
distributable: true
---

## 한 줄 요약
DeepSeek API는 OpenAI·Anthropic 호환 경로를 제공한다. 현재 모델(`deepseek-flash`, `deepseek-v4-pro`)과 기준 주소를 공식 문서에서 확인한 뒤 호출한다.

## 사용 결정 (큐, 2026-12-04)
- DeepSeek 직접 API는 쓰지 않는다. 새 연결·키 발급을 시도하지 않는다(상태는 스키마상 `active|stale`만 있어 `active`로 두되 직접 호출 용도는 비활성).
- Magpie 폴백 체인의 DeepSeek 항목(`deepseek-fallback-chain`, `deploy/deepseek`)은 그대로 둔다. DeepSeek이 필요하면 Magpie 경로를 쓴다.

## 정답 절차
1. 기존 `DEEPSEEK_API_KEY`나 1Password 항목이 있는지 먼저 확인한다. 있으면 새 키를 만들지 않는다.
2. 키가 없을 때만 사용자가 DeepSeek Platform에서 계정과 결제를 확인하고 키를 만든다. 키는 보안 저장소에만 넣는다.
3. 에이전트는 키를 런타임에 주입하고 기준 주소를 `https://api.deepseek.com`으로 설정한다.
4. 현재 API 문서나 모델 목록을 확인한 뒤 모델 id를 정한다. 현재 모델 id는 `deepseek-flash`(DeepSeek-V4.1-Flash-1017)와 `deepseek-v4-pro`다. 레거시 `deepseek-chat`·`deepseek-reasoner`는 2026-07-24에 종료됐고, `deepseek-v4-flash`·`deepseek-v4-flash-vision-exp`도 퇴역했으므로 새 설정에 쓰지 않는다.
5. OpenAI 호환 `/chat/completions` 형식을 사용하되(필요하면 Anthropic 호환 `https://api.deepseek.com/anthropic`이나 Responses API도 지원), DeepSeek 전용 필드와 현재 지원 범위는 공식 API 스키마를 따른다.
6. `401`은 인증, `402`는 잔액, `429`는 사용량 제한, `500`과 `503`은 서버 문제로 나눠 처리한다. 서버 오류만 제한적으로 재시도한다.

## 하지 말 것
- API 키를 채팅, 코드, 저장소, 로그에 남기지 않는다.
- 과거 모델 별칭과 파라미터가 계속 유효하다고 가정하지 않는다.
- 인증 실패나 잔액 부족을 서버 오류처럼 반복 재시도하지 않는다.

## 검증 범위
- 2026-11-30 공식 문서에서 기준 주소, OpenAI·Anthropic 호환 Chat Completions, V4.1 모델 전환(`deepseek-flash`/`deepseek-v4-pro`), 오류 코드를 확인했다.
- 실제 DeepSeek 계정 연결과 유료 API 호출은 하지 않았다.

## 출처
- https://api-docs.deepseek.com/api/deepseek-api
- https://api-docs.deepseek.com/api/create-chat-completion
- https://api-docs.deepseek.com/updates
- https://api-docs.deepseek.com/quick_start/error_codes/

## 관련 실패 기록
- 없음

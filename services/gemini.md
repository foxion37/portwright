---
id: gemini
display_name: "Google Gemini API (이미지 생성, Nano Banana)"
version_tag: "Gemini API image-generation docs, Interactions API (2026-10-14)"
last_verified: "2026-10-14"
endpoint:
  type: api
  server: "https://generativelanguage.googleapis.com/v1beta/interactions"
human_steps:
  - "최초 Google AI Studio 계정·결제 확인과 API 키 1회 생성"
agent_can:
  - "보안 저장소(1Password 등)에서 키를 환경변수로만 주입해 REST 호출하기"
  - "베이스 이미지 생성과 참조 이미지 1장 이상을 붙인 스타일 맞춤 생성"
  - "응답의 이미지 블록(base64)을 PNG로 저장하고 usage 토큰 수로 비용 추정하기"
status: active
distributable: true
---

## 한 줄 요약
Gemini API 이미지 모델(Nano Banana 계열)을 `POST /v1beta/interactions`로 호출해 이미지를 만든다. 키는 헤더 `x-goog-api-key`에 런타임 주입만 한다.

## 정답 절차
1. 공식 문서(https://ai.google.dev/gemini-api/docs/image-generation)에서 현재 권장 모델을 확인한다. 2026-10-14 기준 `gemini-nano-banana-2.1`(주력), `gemini-3.1-flash-lite-image`(최저가·참조 이미지 약함), `gemini-3-pro-image`(최상급).
2. 키는 보안 저장소에만 두고 환경변수 `GEMINI_API_KEY`로 런타임 주입한다. 서비스 계정으로 1Password를 읽을 때는 `--vault`를 꼭 지정한다. 빠뜨리면 "a vault query must be provided" 오류가 나고 `opsvc`가 이를 "network"로 오분류해 보고할 수 있다.
3. 요청: `{"model":..., "input":[{"type":"image","mime_type":"image/png","data":"<base64>"}, {"type":"text","text":"..."}], "response_format":{"type":"image","aspect_ratio":"2:3","image_size":"1K"}}`. `image_size`는 대문자 K(`1K`,`2K`,`4K`). 2:3 @1K = 848×1264.
4. 응답에서 `type:"image"` 블록의 `data`(base64)를 찾아 디코드한다. `usage.output_tokens_by_modality`에 이미지 토큰(1K = 1120)이 나온다.
5. 스타일을 맞춰야 하는 여러 장은 첫 승인본을 `input`의 이미지로 붙이고 "스타일 참조, 새 캐릭터는 아래"라고 쓴다(참조 입력은 장당 약 1.1k 토큰).
6. 지연: 1K 한 장 18~37초. 호출은 순차로 충분하다.

## 하지 말 것
- 키를 채팅·로그·파일·git에 남기지 않는다. 오류 출력에서 키 문자열을 치환하고 출력한다.
- 실존 인물·공식 사진을 올리지 않는다(약관·초상권).
- 문서의 예전 `generateContent` 경로를 외워서 쓰지 않는다. 현재 문서는 `interactions`다.
- `opsvc`의 "network" 메시지를 곧바로 네트워크 장애로 단정하지 않는다. 먼저 `--vault`를 확인한다.

## 검증 범위
- 2026-10-14 실제 호출 7회(`gemini-nano-banana-2.1`, 2:3, 1K, 참조 0~1장)로 요청·응답 형태, 지연, usage를 확인했다.
- 가격은 공식 가격표 기준 추정이며 실제 청구액은 확인하지 않았다.

## 출처
- https://ai.google.dev/gemini-api/docs/image-generation

## 관련 실패 기록
- 2026-10-14: `opsvc item get <id> --format json`이 `--vault` 없이 실패하고 "network"로 표시됨(서비스 계정 제약).

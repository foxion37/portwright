---
date: 2026-10-27
service: kiro
summary: "프롬프트 전에 availableModels에 모델 ID가 있는지 확인해요"
summary_en: "Kiro ACP: check model ID in availableModels first"
service_version: "kiro-cli 2.34.1 / 2.34.2 (ACP v2 서버)"
status: active
distributable: true
---

## 무엇을 시도했나
허용 목록 밖 모델 ID(`claude-sonnet-4.5`)로 `kiro-cli acp --model <id>` 세션을 열었다. 세션의 `currentModelId` 가 요청한 ID 와 같은지 확인한 뒤 프롬프트를 보냈다. 의도는 "차단 모델이 거부되는지 1회 확인"이었다.

## 어떤 에러가 났나
- 세션 생성은 성공했고 `currentModelId` 는 요청한 ID 그대로였다. `session/new` 가 돌려준 `availableModels` 에는 그 ID 가 없었다.
- 프롬프트를 보내자 JSON-RPC `-32603` 으로 거부됐다: "The model '<id>' is not available. Please use '/model' to select a different model and try again."
- 서버 원문(CLI 로그): HTTP 400 `ValidationException`, reason `INVALID_MODEL_ID`, "Your current model is made unavailable by the admins in your organization." 응답에는 `meteringUsage` 가 없었다.

## 진짜 원인
`--model` 과 `session/set_model` 은 모델 ID 를 허용 목록과 대조하지 않고 그대로 "현재 모델"로 받는다. 조직 허용 목록 검증은 서버가 프롬프트 요청 시점에만 한다. 그래서 `currentModelId == 요청값` 은 허용 여부의 증거가 아니고, "요청한 모델이 활성인지"를 그 값으로 확인하는 가드는 아무것도 막지 못한다. (허용 목록 자체는 서버에서 강제된다. 두 호스트의 로그에서 같은 거부를 확인했다.)

## 고친 방법 (다음엔 이대로)
1. 프롬프트 전에 `session/new` 의 `models.availableModels` (또는 `kiro-cli chat --list-models`)에 ID 가 있는지 먼저 확인한다. 없으면 프롬프트를 보내지 않는다.
2. 차단 모델 거부 확인이 목적이면 의도적으로 1회만 보낸다. `-32603` / `INVALID_MODEL_ID` 가 정상 결과다.
3. 새 세션의 기본 모델은 `auto` 이므로 항상 모델을 명시하고, 명시한 ID 가 카탈로그에 있는지 위 1번으로 검증한다.

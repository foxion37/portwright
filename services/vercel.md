---
id: vercel
display_name: Vercel
version_tag: "docs managing-environment-variables last_updated 2026-09-11"
last_verified: 2026-09-24
endpoint:
  type: api
  server: "Vercel dashboard / REST API https://api.vercel.com (PATCH /v9/projects/{idOrName}/env/{id})"
human_steps:
  - "Manual value update (only when the owner chose manual sync): Project → Settings → Environment Variables → search the name → ⋯ → Edit → paste value → keep the same environments checked → Save, then redeploy."
agent_can:
  - "With an approved Vercel token: list env var names/targets, edit a value via REST API (value via process memory only), trigger a redeploy"
status: active
distributable: true
freshness_evidence:
  url: https://vercel.com/docs/environment-variables/managing-environment-variables
---

## 한 줄 요약
Vercel 환경변수는 프로젝트의 **Settings → Environment Variables**에서 관리한다. 값을 바꿔도 **이미 나간 배포에는 반영되지 않으므로** 반드시 새로 배포(Redeploy)해야 한다.

## 정답 절차
1. 대시보드에서 팀과 프로젝트를 고른 뒤, 사이드바의 **Environment Variables**를 연다.
2. 검색창에 변수 이름을 넣어 찾는다. 필요하면 Environment로 거른다.
3. 이름 오른쪽의 **⋯**을 누르고 **Edit**를 고른다. 값을 붙여 넣고, 적용 환경(Production/Preview/Development)은 기존 그대로 둔 채 **Save**를 누른다.
4. 같은 이름이 환경별로 따로 등록돼 있으면(예: Production 행과 Preview 행이 각각 있음) 행마다 따로 고친다.
5. **Deployments**에서 최신 Production 배포의 **⋯**을 누르고 **Redeploy**를 고른다. 새 배포가 Ready가 되고 해당 기능이 동작하는지 확인한다.
6. 실패하면 먼저 `failures/` 폴더에서 vercel 기록을 확인한다.

## 하지 말 것
- 값을 채팅이나 문서, 커밋에 붙여 넣지 않는다.
- 저장만 하고 재배포를 빠뜨리지 않는다. 값 변경은 새 배포에만 적용된다.
- Sensitive로 저장된 변수는 다시 볼 수 없다. 값 비교가 필요하면 원본 저장소에서 한다.

## 관련 실패 기록
- 없음

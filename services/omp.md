---
id: omp
display_name: "Oh My Pi"
version_tag: "OMP 19.4.1"
last_verified: "2026-12-03"
endpoint:
  type: cli
  server: "omp"
human_steps:
  - "없음 (플러그인 설치와 검증을 에이전트가 수행한다)"
agent_can:
  - "npm 플러그인 사전 검토(npm view), 설치, 목록 확인, 상태 검사, 제거"
status: active
distributable: true
---

## 한 줄 요약
OMP 플러그인은 `omp install`로 사용자 영역에 설치하고 새 OMP 세션에서 실제 활성화를 확인한다.

## 정답 절차
1. 설치 대상 도구의 Portwright Procedure와 active Lesson을 먼저 확인한다.
2. 설치 전에 `npm view <npm-spec> version license scripts dist.attestations --json`으로 버전, 라이선스, `preinstall`·`install`·`postinstall`·`prepare` 스크립트 유무, npm provenance를 확인한다. `omp install <npm-spec> --dry-run --json`은 패키지를 내려받아 확인하지 않고 `0.0.0-dryrun` 자리표시만 돌려주므로(OMP 19.4.1) 패키지 검토 근거로 쓰지 않는다.
3. `omp install <npm-spec> --json`으로 설치한다. 기본값은 사용자 범위(`~/.omp/plugins`)다. `omp install --help`는 `--scope=project`를 마켓플레이스 설치 전용으로 설명하므로 npm 패키지에는 쓰지 않는다. 프로젝트 설치를 명시적으로 요구받으면 먼저 `omp install --help`로 확인한다.
4. `omp plugin list --json`은 `{"npm": [...], "marketplace": [...]}` 구조다. npm 항목에서 `version`, `manifest`의 `extensions`와 `skills`, `enabled: true`를 확인한다.
5. `omp plugin doctor --json`은 `name`, `status`, `message`를 가진 점검 항목 배열이다. 설치 뒤에는 `plugin:<패키지명>` 항목이 `ok`여야 한다. 플러그인이 하나도 없는 홈에서는 `plugins_directory`, `package_manifest`, `node_modules`가 "Not created yet"·"Missing" 경고로 나오는데 정상이다.
6. 새 OMP 세션을 PTY로 시작해 플러그인의 시작 메시지, 상태 표시, 등록 명령을 실제로 실행한다.
7. 제거는 `omp plugin uninstall <package-name> --json`을 사용한다(응답은 `{"uninstalled": "<package-name>"}`). `omp plugin list --json`에서 항목이 사라졌는지 확인한다.
8. 절차만 시험할 때는 홈을 바꿔(`HOME=<임시 폴더> omp ...`) 실행하면 실제 `~/.omp/plugins`를 건드리지 않는다. 설치 위치는 `<임시 폴더>/.omp/plugins`가 된다. 이 홈에는 모델 인증이 없어 `omp -p`처럼 모델이 필요한 명령은 실패한다.

## 하지 말 것
- `~/.pi/agent` 설치 결과를 OMP 설치로 간주하지 않는다.
- 현재 세션의 정적 스킬 목록만 보고 새 플러그인의 활성화를 주장하지 않는다.

## 검증 기록
- 2026-12-03, OMP 19.4.1: 임시 `HOME`에서 Ponytail 4.9.0으로 2~5단계와 7단계를 확인했다. 6단계(새 세션에서 실제 활성화)는 PTY와 모델 인증이 없어 직접 확인하지 못했다.

## 관련 실패 기록
- 공개 실패 기록은 없다. 비공개 기록은 `portwright preflight omp`가 active Lesson으로 보여 준다.

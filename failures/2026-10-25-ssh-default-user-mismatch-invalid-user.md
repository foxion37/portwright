---
date: 2026-10-25
service: ssh
summary: "접속 전에 ssh -G로 실제 사용자명을 확인하고 user@host로 접속해요"
summary_en: "ssh: check user with ssh -G, use user@host"
service_version: "OpenSSH 10.3p1 (macOS), observed 2026-10-25"
status: active
distributable: true
---

## 무엇을 시도했나
호스트명만으로(`ssh <host>`, `User` 지정 없음) 다른 기기의 OpenSSH 서버에 키 인증으로 접속했다. 서버 쪽 계정 이름은 클라이언트의 로컬 계정 이름과 달랐다.

## 어떤 에러가 났나
클라이언트에는 `Permission denied (publickey,password,keyboard-interactive)` 만 나왔다. 키는 정상 제시됐고 서버 호스트 키도 일치했다. 그래서 `authorized_keys` 누락·권한·sshd 정책을 의심하게 된다.

## 진짜 원인
`User`가 없으면 ssh는 클라이언트의 로컬 사용자명으로 접속한다. 서버에 그 계정이 없으면 공개키가 맞아도 거부되고, 클라이언트에는 계정 부재가 드러나지 않는 같은 오류만 보인다. 서버 로그에는 `Invalid user <이름> from <IP>` 가 남는다. 같은 키로 올바른 계정을 지정하면 즉시 `Accepted publickey` 로 로그인된다.

## 고친 방법 (다음엔 이대로)
1. 접속 전에 `ssh -G <host> | grep -i '^user '` 로 실제 사용될 사용자명을 확인한다.
2. 거부되면 `authorized_keys`·권한·sshd 설정을 만지기 전에 서버 로그에서 `Invalid user` 인지 먼저 본다. macOS 서버는 info 레벨이라 `--info` 가 필요하다: `log show --info --last 5m --style compact --predicate '(process == "sshd") OR (process == "sshd-session") OR (process == "sshd-auth")'`
3. `user@host` 로 접속하거나, 올바른 `User` 가 지정된 기존 호스트 별칭을 쓴다. 서버 쪽 설정 변경은 이 단계에서 필요 없다.

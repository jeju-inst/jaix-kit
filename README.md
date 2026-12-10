# jaix-kit — 제주연구원 JAIX 원내 AI 도구 배포 허브

연구원 PC에 원내 AI 도구(hwp-agent, 업무일지, 그룹웨어 등)를 **한 번에 깔고, 검증된 버전으로 함께 올리는** 저장소.
도구 코드는 각자의 저장소에 있다. 여기는 "어느 도구의 어느 버전을 같이 쓰는가"만 정한다.

## 무엇이 들어 있나
| 파일 | 역할 |
|---|---|
| `.claude-plugin/marketplace.json` | **잠금 목록(lockfile)**. 도구마다 저장소 + 태그 + 40자 커밋으로 고정. Claude 마켓플레이스 형식 그대로 |
| `src/jaix/` | `jaix` CLI(setup · doctor · update). 아래 절 참고 |
| `scripts/jaixlock.py` | `check`(고정 상태 점검) · `bump NAME REF`(수동 고정) · `update`(새 날짜 태그·커밋으로 전부 올리기) |
| `.github/workflows/ci.yml` | Windows·Linux 새 머신에서 전 플러그인 설치 시험 + 매일 태그 감시 |
| `.github/workflows/calver-tag.yml` | 재사용 워크플로. 도구 저장소가 main 머지마다 불러 날짜 태그를 단다 |
| `.github/workflows/lock-update.yml` | 갱신 봇. 매일 새 버전을 찾아 beta 갱신 PR과 beta → main 승격 PR을 연다 |
| `.github/workflows/bundle-tag.yml` | main 잠금·설치본이 바뀔 때마다 묶음 날짜 태그 → `jaix-setup.yml` 빌드 호출 |
| `.github/workflows/jaix-setup.yml` | `jaix\`(onedir, `installer/jaix.spec`)·`jaix-setup.exe` 빌드, 무인 설치·doctor·제거 시험, 태그 릴리스 |

## 채널

Hermes 기능별 구현·검증 상태, 공통 설정 원본과 jaix 편입/rollback 인수조건:
[Hermes bot 공통 기능 편입 handoff](docs/hermes-capability-handoff.md) (확인 2026-11-04).
기존 [무인 설치 설계](docs/design-hermes-unattended.md)는 당시 결정 기록으로 유지한다.
- `main` = **stable** (전원). 관리자 콘솔이 이 브랜치를 자동 업데이트로 배포한다.
- `beta` = AI센터 파일럿. 새 버전은 beta에서 먼저 굴린 뒤 main으로 PR.

## 사용 채널 3개 (모두 같은 잠금 목록을 따른다)
1. **데스크톱 앱** — Claude Desktop(Cowork·Code 탭), Codex/ChatGPT 데스크톱
2. **CLI** — Claude Code, Codex CLI
3. **Hermes Agent + 슬랙** — CLI를 못 쓰는 사용자용 개인 봇

## 버전: 전부 날짜 버전, 사람은 번호를 매기지 않는다
- 도구도 묶음도 `vYYYY.MM.DD.N`(KST, 같은 날 N번째). 숫자는 "언제 나온 것인가"만 뜻한다.
- 도구 간 호환은 번호로 약속하지 않는다. **잠금 목록 + CI 조합 시험**이 보장한다.
- 도구 `plugin.json` 에는 `version` 을 두지 않는다. 잠금 entry 의 `version` 이 유일한 표기다
  (Claude 는 plugin.json version 을 먼저 봐서, 거기 고정값이 남아 있으면 업데이트를 못 알아챈다).
- 아직 날짜 태그가 없는 도구는 브랜치 head 커밋으로 고정하고 version 을 비운다(Claude 가 sha 로 판단).

## 새 버전이 퍼지는 길 (사람은 PR 두 개 승인만)
1. 도구 저장소 main 에 머지 → `calver-tag` 가 태그를 단다. 도구 저장소에 넣을 것:
   ```yaml
   # .github/workflows/calver.yml
   on: { push: { branches: [main] } }
   concurrency: calver-tag
   jobs:
     tag:
       uses: jeju-inst/jaix-kit/.github/workflows/calver-tag.yml@<jaix-kit 커밋 40자 SHA>
       permissions: { contents: write }
   ```
   - `@main` 이 아니라 **커밋 SHA로 고정**한다. 다른 저장소 코드가 그 저장소의 태그 권한을 쥐기 때문이다. 올릴 때는 PR로.
2. 매일 06:30 KST 갱신 봇이 새 태그를 찾아 **beta 갱신 PR**(`bot/lock-update` → `beta`)을 열고 CI를 돌린다.
   → AI센터가 머지하면 파일럿 반영.
3. beta 잠금이 main 과 다르면 봇이 **승격 PR**(`beta` → `main`)을 연다. 파일럿에서 문제없으면 머지
   → 전원 자동 반영(다음 앱 시작 때) + 묶음 태그.
- 급할 때: Actions 탭에서 `lock-update` 를 수동 실행하거나, `python scripts/jaixlock.py bump <plugin> <tag>` 로 PR.
- 되돌리기: 승격 PR 을 revert 하면 이전 잠금으로 돌아간다(도구 태그는 지우지 않는다).

## `jaix` CLI — 설치·점검·갱신 (`src/jaix/`)
연구원 PC에서는 설치 프로그램 **`jaix-setup.exe`**(https://github.com/jeju-inst/jaix-kit/releases/latest/download/jaix-setup.exe, 관리자 권한 불필요)가 이것을 부른다.
### 처음 실행할 때 "Windows의 PC 보호" 창이 뜨면
설치 파일에 코드 서명을 하지 않는다(비용 대비 효과가 낮아 하지 않기로 함). 그래서 SmartScreen이 막을 수 있다. 창에서 **추가 정보** → **실행**을 누른다. Windows 보안(Defender) 알림이 뜨면 허용하지 말고 AI센터로 연락한다.
연구원용 단계별 안내(그림 자리 포함)는 [`docs/install-guide.md`](docs/install-guide.md).

<!-- 스크린샷 자리: jaix-win 실기(namun-ji) 때 ① 첫 경고 창 ② "추가 정보"를 누른 뒤 "실행" 버튼이 보이는 창 두 장을 docs/img/ 에 넣고 여기 링크한다 -->
_(화면 예시는 실기 시험 뒤 추가)_

설치본은 채널 체크박스(Claude · Codex · 슬랙[다음 버전])만 받아 `jaix setup --channels …` 에 넘기는 껍데기다(`installer/jaix-setup.iss`).
묶음 태그가 새로 달리면 `jaix-setup.yml` 이 Windows 러너에서 빌드 → 무인 설치 → `jaix doctor` → 제거까지 시험하고 그 태그의 릴리스로 올린다. 개발자는 `uv tool install git+https://github.com/jeju-inst/jaix-kit` 로 같은 명령을 쓴다.

| 명령 | 하는 일 |
|---|---|
| `jaix setup [--channels claude,codex,hermes] [--runtimes …\|all\|none]` | 런타임(uv·Git·JRE 21·hwp2pdf-cli, himalaya·age 는 mail 플러그인이 잠금에 있을 때 필수·없으면 선택)을 사용자 범위로 설치(이미 있으면 그대로. Git·uv·age·himalaya 는 GitHub 고정 판을 sha256 확인해 직접 — himalaya 는 mailskill 이 2.2.1 이상 2.3.0 미만만 받아 v2.2.1, 그 밖의 판이 있으면 다시 깖, 그 밖은 winget → 포터블 `%LOCALAPPDATA%\Programs\jaix`) · Claude 사용자 설정에 마켓플레이스+`autoUpdate`+플러그인 **병합**(쓰기 전 백업) · Codex 마켓플레이스 등록·설치 |
| `jaix doctor [--json]` | 런타임 버전·사용자 PATH·마켓플레이스 등록·플러그인 버전이 잠금과 맞는지. 어긋나면 고치는 방법 한 줄. 실패가 있으면 종료 코드 1 |
| `jaix selftest [--json] [--agent]` | 도구를 실제로 한 번씩 돌려 본다: 시험용 HWP 를 한글·띄어쓰기 경로에서 HWPX 로 변환·추출, (한컴 PC면) PDF 변환, 플러그인 MCP 서버 주고받기, 그룹웨어 접속(원내망일 때, 로그인 없이). 사용자가 직접 할 첫 설정(gw 로그인·회사메일 앱 비밀번호·Hermes 구독 로그인 등)은 `[설정 필요]` 로 따로 센다(자격 증명은 있음/없음만 봄). `--agent` 는 `claude -p` 로 두 번 요청해 본다(본인 사용량을 씀). 실패가 있으면 종료 코드 1. 시작 메뉴 'JAIX 자가시험' |
| `jaix report` | 원격으로 원인을 파악하기 위한 문제 보고. 판(jaix·OS·Hermes·플러그인 잠금), `jaix doctor --json` 원문, Hermes 실패 원인 기록(실패한 설정 키·명령·종료 코드·출력 끝 줄), 연결 상태, 최근 `setup.log`·`update.log` 의 실패 주변 줄을 모아 `%LOCALAPPDATA%\jaix\report-<시각>.txt` 로 저장하고 화면에 낸다. 토큰(`xox?-`·`sk-` 등)·사용자 폴더 이름(`%USERPROFILE%`)·슬랙 ID·메일 앞부분은 가린다. 요약하지 말고 출력을 그대로 붙여 보낸다(서버로 보내지는 않음) |
| `jaix update` | 런타임 갱신 + Claude·Codex 플러그인과 Hermes 스킬 폴더를 잠금에 맞춤 |
| `jaix connect [gw\|mail\|works\|hermes]` | 본인 비밀이 필요한 첫 설정을 연다. 항목 없이 부르면 항목별 상태(됨/연결 필요/지금은 못 함)를 보이고, 명령창이면 안 된 것을 하나씩 물어 연결한다(시작 메뉴 'JAIX 계정 연결'). gw 는 원내망일 때 `gw login` 입력 창, mail 은 앱 비밀번호 발급 안내를 브라우저로 연 뒤 `mailskill setup`(숨김 입력), works 는 `jaix works login`, hermes 는 `jaix hermes login`(설치 때 고른 구독). 에이전트가 부르면(표준 입력이 콘솔이 아님) mail·hermes 는 **새 창**을 열어 끝날 때까지 기다리고 결과를 한 줄로 알린다. 비밀번호는 인자로 넘기지도 읽지도 않는다. `jaix selftest` 의 `[설정 필요]` 줄이 이것을 가리킨다 |
| `jaix helper` | JAIX 도우미(시작 메뉴 'JAIX 도우미'): 명령창에서 `claude` 를 도우미 스킬과 함께 열고 "jaix 점검해줘"로 시작한다. 스킬은 깔린 `jaix-help` 플러그인 사본, 없으면 설치본에 묶은 사본(`--append-system-prompt-file`). Code 탭에서는 플러그인 `jaix-help`(`/jaix-help`)로 같은 일을 한다 |
| `jaix works login` | 웍스(NAVER WORKS) 브라우저 로그인, 처음 한 번. 잠금에 jaix-works 가 있으면 `jaix setup` 이 Node.js·nworks(버전·무결성 고정)를 깔고 기관 앱 정보를 원내 위치에서 받아 둔다(`docs/works.md`). PATH 에 이미 쓸 만한 nworks(같은 major, 요구 버전 이상)가 있으면 npm 으로 한 벌 더 깔지 않고 그것을 쓴다. npm 이 실패하면 `npm error` 줄을 기록에 남긴다 |
| `jaix setup --channels hermes --hermes-code-file <f> [--hermes-model chatgpt\|claude]` | (Windows) Hermes 무인 설치 + 슬랙 연결. 아래 "Hermes" |
| `jaix hermes handoff <아이디> --user U…` | 관리자(studio): 사람별 슬랙 토큰을 1회용 연결 코드로 내보냄 |
| `jaix update --quiet` | 같은 일을 화면 없이. `jaix setup` 이 등록한 **로그온 자동 갱신**이 부르고, 결과는 `update.log`·`update-status.json` 에 남아 `jaix doctor` 가 보여 준다. Windows 에선 창 없는 `jaixw.exe` 로 돌아 콘솔 창이 뜨지 않는다 |

- 잠금은 GitHub `main`(stable) 또는 `--channel beta` 에서 읽고, 못 받으면 실행파일에 묶은 사본을 쓴다. jaix 는 잠금을 고치지 않는다.
- **gw(그룹웨어)** 는 라이선스상 공개 저장소에 넣지 않고 원내 위치에서 받는다(ji-gw-ai#108 Q2, 배포 형식 #122). `jaix setup`·`update` 가 `https://jaix.namun.net/gw/latest.json`(IP 게이트)을 읽어 wheel 을 받고 sha256 을 확인한 뒤 `uv tool install <wheel>` 한다. 설치된 버전이 배포 버전과 다르면(새 버전·롤백) 다시 깐다. 원내망이 아니면 gw만 건너뛰고 doctor가 안내하며, doctor는 설치된 `gw --version` 과 배포 버전을 비교한다. 주소는 `--gw-source <URL>`(설치본 `/GWSOURCE=`)로 바꾸고 `none` 이면 끈다. **jaix가 깔지 않은 gw**(개발용 `uv tool install -e` 한 ji-gw-ai, PATH 의 다른 gw)가 있으면 설치·갱신을 건너뛰고 "개발용 gw가 있어 건너뜀"으로 남긴다(status `foreign`, doctor 는 [생략]). 같은 패키지 이름이라 `uv tool install` 이 개발용 설치를 바꿔치기하기 때문이다. 덮어쓰기·`--force` 는 쓰지 않는다. jaix 것인지는 uv-receipt 의 요구 항목이 jaix가 받은 wheel(`<데이터 폴더>\gw\*.whl`)인지로 가린다.
- **이미 깔린 것과 겹침**(doctor, 읽기만): 있는 것을 쓸 수 있으면 그대로 쓰고, 같은 도구가 두 벌이면 알리기만 하고 지우지 않는다. ① jaix 플러그인이 깔린 호스트에 같은 도구가 또 있으면 [주의] — 다른 마켓플레이스의 같은 이름 플러그인, `~/.claude/skills`·`~/.codex/skills` 의 같은 이름 스킬(심링크 포함), `~/.claude.json`·Codex `config.toml` 에서 jaix가 쓰지 않은 같은 이름 MCP 서버. 같은 도구가 두 번 실려 토큰이 두 배로 든다. 이름은 대소문자·`_`·`-mcp` 꼬리를 맞춰 비교한다. ② PATH 에서 잡히는 `hwp-agent` 실행파일(단독 Inno 설치본 등)의 버전이 잠금과 다르면 [주의] — 스킬이 셸 명령으로 부를 때 그것이 잡힌다. ③ Claude·Codex 에 켜진 MCP 서버·스킬 수로 상시 분량을 어림해(MCP 하나 3k = TS-TOKEN-1 상한, 스킬 하나 150) 30k 를 넘으면 사용량 한도 위험을 한 줄로 알린다.
- **uv 관리 Python 미리 설치**: Claude Desktop(Windows MSIX)이 띄운 `uvx` 가 Python을 처음 받으면 `%APPDATA%\uv\python` 쓰기가 MSIX 가상화로 앱 안에만 생기고 uv 정션이 깨져 플러그인 MCP(hwp-agent 등)가 오류 없이 안 뜬다(#14). 그래서 `jaix setup`·`update` 가 앱 밖에서 `uv python install` 을 해 둔다 — 버전은 잠금 플러그인 `.mcp.json` 의 `--python` 고정 + 기본 3.12. doctor가 있는지와 가상화 흔적(`Packages\Claude_*\LocalCache\Roaming\uv`)을 점검한다.
- **Hermes(슬랙으로도 쓰기)** — 설계 `docs/design-hermes-unattended.md`(사용자 승인 2026-10-30).
  - 설치: Hermes가 없으면 공식 `install.ps1 -NonInteractive -SkipBrowser -SkipComputerUse`를 돌린다. 이어서 `hermes config set`으로 모델(ChatGPT 또는 Claude 구독, Nous Portal 안 씀)을 정하고, `hermes tools disable browser computer_use`(cli·slack)로 두 도구를 끈다. MCP는 jaix가 Codex에 쓴 항목만 넣고, 잠금 스킬은 Hermes 스킬 폴더에 복사한다. `config.yaml`은 바꾸기 전에 백업하고, 사용자가 만든 같은 이름 항목은 건드리지 않는다.
  - 슬랙 토큰은 관리자가 놓는다. 관리자가 studio에서 `jaix hermes handoff`로 사람별 묶음을 배포처(`jaix.namun.net`, ji-gw-ai `POST /hermes/handoff`)에 둔다. 묶음은 0600 권한이고 72시간 유효하며, 원내 IP에서만 한 번 받을 수 있다. 연구원은 연결 코드 하나를 설치기에 붙여 넣는다. jaix는 그 코드를 파일로 받아 읽자마자 지우고, 배포처에서 토큰을 받는다(서버는 받으면 즉시 지운다). 받은 토큰은 hermes-slackbot `setup_pc.py --secrets-file`에 넘긴다. setup_pc가 `.env` 기록과 백업, gateway의 무UAC 시작프로그램 등록, `slack connected` 확인을 한다. 코드와 토큰은 명령줄·URL·기록 어디에도 싣지 않는다.
  - 소음 정리(jaix-win 2차 관찰): 첫 대화의 영어 "500K" 안내를 끄고(`compression.codex_gpt55_autoraise_notice false`), 슬래시 명령을 제한한다(`slack.allow_admin_from`에 아무도 아닌 ID + `slack.user_allowed_commands`). `/login`·`/topup`(쓰지 않는 Nous 계정·결제)과 `/yolo`(위험 명령 승인 건너뛰기)를 막고, 도움말에도 보이지 않는다. Hermes 기본 스킬은 끄고(`skills.disabled`) jaix 스킬만 남긴다. 사용자가 이미 정한 `allow_admin_from`·`skills.disabled`는 덮지 않는다. `jaix update`가 다시 적용한다(Hermes 업데이트로 새 기본 스킬이 들어오는 경우).
  - Hermes 단계가 실패하면 setup이 실패로 끝나고(설치기 종료 코드 10) doctor가 "Hermes 슬랙" [실패]로 보인다.
  - 모델 로그인(브라우저 승인)은 설치기 마지막 화면의 "Hermes AI 로그인 창 열기"로 한다.
- **로그온 자동 갱신** — **설치본(jaix-setup.exe)은 두지 않는다**(2026-11 #46: 서명 없는 jaix 의 자동 시작이 Defender 오탐을 불렀다). doctor 는 [안내]로 "가끔 시작 메뉴 'JAIX 업데이트'"를 보인다. **새 판 알림**(2026-11-25, hwp2pdf 식 — 쓸 때 확인하고 알리기만 함): jaix-help 플러그인의 SessionStart 훅이 `jaix notice --for claude` 로 Claude 세션 시작 때 한 줄(같은 판은 하루 한 번), Hermes 를 연결한 PC 는 jaix 가 깐 게이트웨이 훅(`~/.hermes/hooks/jaix-notice`)이 `jaix notice --for hermes --send` 로 소유자 DM 에 한 줄(같은 판은 사흘 한 번). 릴리스 본문에 `jaix-priority: critical` 이 있으면 한 시간 간격. 받기·설치는 하지 않는다(#46). 'JAIX 업데이트' 는 새 판이 있으면 설치기를 받아 `[Y/n]`(Enter = 예)으로 묻고, 지난 판 설치기가 잠겨 있어도(완료 창이 열린 채) 건너뛰고 받는다. 아래는 설치본이 아닌 개발 설치(`uv tool`)의 동작이다: Claude는 마켓플레이스 `autoUpdate` 로 저절로 갱신되지만 Codex·Hermes는 그런 장치가 없다. 그래서 `jaix setup` 이 로그온마다 `jaix update --quiet` 를 도는 사용자 범위 예약 작업을 둔다 — Windows 작업 스케줄러 `jaix-update`(이 사용자 로그온 트리거, 일반 권한, 2분 지연), macOS LaunchAgent `kr.re.ji.jaix.update`. 작업은 반드시 **사용자가 로그온할 때만 실행**(대화형 세션)이다 — 세션 0(무인)에서는 한컴 COM이 뜨지 않는다(hwp-render 실측). doctor가 이 실행 모드도 점검한다. 실패하면 다음 로그온에 다시 하고 doctor가 [주의]로 보인다. 설치본을 제거하면(`jaix cleanup`) 함께 지운다. 끄려면 `jaix setup --no-autoupdate`.
- **Claude 데스크톱·Cowork 는 관리자 배포 대상이다**(#19 실측): 데스크톱 앱(Cowork)은 `settings.json` 의 `extraKnownMarketplaces` 를 읽지 않고 계정 단위 조직 플러그인에서 도구를 받는다. jaix 는 Code 탭·Claude Code 쪽만 등록·설치하고, Code 탭 실행파일은 `%LOCALAPPDATA%\Claude-Data\claude_*\claude-code\<버전>\…\claude.exe`(가장 높은 버전)에서 찾는다. doctor 는 잠금 대비 빠진 플러그인이 있으면 [실패]로 보인다.
- **HWP 변환기 jar 미리 받기**: hwp-agent 가 `hwp-agent setup` 으로 받는 `hwp2hwpx.jar` 를 같은 자리(`%LOCALAPPDATA%\hwp-agent`, 맥 `~/.local/share/hwp-agent`)에 미리 받는다. 주소·sha256 은 잠금이 고정한 hwp-agent 커밋의 `fetch_jar.py` 에서 읽는다.
- **HWP 미리보기 엔진(rhwp) 미리 받기**: 한글이 열려 있으면 hwp-agent 의 첫 렌더 엔진(hwp2pdf-cli)이 건너뛰므로, 서버 없는 PC의 미리보기는 rhwp([edwardkim/rhwp](https://github.com/edwardkim/rhwp), MIT)가 맡는다. `hwp-agent setup` 이 받는 자리(`%LOCALAPPDATA%\hwp-agent\rhwp`)에 바이너리와 LICENSE 를 미리 받는다. 버전·sha256 은 잠금이 고정한 hwp-agent 커밋의 `render/fetch_rhwp.py` 에서 읽고, 그 파일이 없는 옛 커밋이면 건너뛴다. 실패는 doctor 주의(미리보기 폴백이라 실패 아님).
- **한컴 첫 실행 동의 창 미리 답하기**: 한컴오피스 2022는 계정에서 한글을 처음 띄울 때 "사용성 데이터 수집 동의" 창을 띄우는데, hwp2pdf-cli 가 보이지 않게 띄운 한글은 거기서 멈춘다(약 2분 뒤 rhwp 근사 렌더). 한컴이 깔린 PC에서 `%APPDATA%\Hnc\User\Common\120\optionInfo.xml` 이 **없을 때만** "동의 안 함"(두 값 0) 최소 파일을 쓴다. 있으면 손대지 않는다. doctor 가 상태를 한 줄로 보인다.
- **폴더**: 프로그램은 `%LOCALAPPDATA%\Programs\jaix` — 실행파일(`jaix.exe`·`jaixw.exe`·`_internal`, PyInstaller onedir)은 그 아래 `jaix\`, 포터블 런타임은 `bin`·`git`·`jre`. 예전 onefile 설치본(실행파일이 바로 아래)을 덮어 설치하면 옛 실행파일과 그 PATH 항목을 정리한다(#46). 기록·상태(`setup.log`·`update.log`·`update-status.json`·소유 기록·gw wheel)는 `%LOCALAPPDATA%\jaix`(맥은 둘 다 `~/.local/share/jaix`). 설치본을 제거하면 프로그램 폴더만 지우고 기록 폴더는 남긴다 — Claude·Codex 설정에 넣은 항목을 남기므로 재설치 때 jaix가 쓴 항목을 알아보게. 예전 설치본이 프로그램 폴더에 둔 기록은 jaix가 처음 돌 때 옮긴다.
- 관리자 콘솔(managed settings)이 jaix 마켓플레이스를 이미 내려주면 사용자 설정 등록은 건너뛴다.
- 관리자 권한·시스템 PATH·재부팅을 쓰지 않는다. 시험은 `CLAUDE_CONFIG_DIR`·`CODEX_HOME`·`JAIX_HOME`·`JAIX_DATA`·`HERMES_HOME` 으로 격리한다.

## 수동 설치 (관리자 콘솔 배포 전·개발자용)
```
claude plugin marketplace add jeju-inst/jaix-kit
claude plugin install calendar-worklog-ji@jaix
```

## 새 도구를 넣을 때
도구 편입 표준은 [`docs/tool-standard.md`](docs/tool-standard.md)다. 형식·버전·잠금·MCP·Windows·토큰 예산 같은 규칙에 ID(`TS-…`)가 붙어 있고, 잠금 CI가 같은 ID로 검사한다. 편입 PR 본문 끝에 이 문서의 체크리스트를 붙인다.

설계 근거: `docs/design.md`. 상위 표준이던 `ji-deploy-standards`(v1)는 `docs/tool-standard.md`에 흡수했다.

## 라이선스
[MIT](LICENSE). 이 저장소(jaix CLI·설치본·잠금 목록)에 한한다. 잠금 목록이 가리키는 각 도구는 그 저장소의 라이선스를 따른다.

## Code signing policy
Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org). *(신청 중 — 승인되면 그 판부터 서명된 `jaix-setup.exe` 를 낸다.)*

- **What is signed**: `jaix-setup.exe` and the `jaix.exe` / `jaixw.exe` it installs, built from this repository by `.github/workflows/jaix-setup.yml` (PyInstaller bootloader built from source).
- **Team roles**
  - Committers and reviewers: [jeju-inst/jaix-kit maintainers](https://github.com/jeju-inst/jaix-kit/graphs/contributors) — every change goes through a pull request with an automated review and CI.
  - Approvers (signing requests): [@z0nam](https://github.com/z0nam)
- **Privacy policy**: This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it. It downloads its own updates and the tools it installs from GitHub releases. The tools it installs (Claude, Codex, Hermes and their plug-ins) talk to the AI services the user signs in to, under those services' own policies.
- **Uninstall**: Windows *Settings → Apps → JAIX 원내 AI 도구* (or `unins000.exe` in `%LOCALAPPDATA%\Programs\jaix`).

# 표면별 연결 시험 (표면 × 플러그인)

> 2026-12-16 시작. "jaix 를 깔면 다 된다"를 표면마다 실제로 확인하는 시험이다.
> 계기: Desktop 앱에서 `ji-calendar` 가 동작하지 않았다. 터미널 Claude Code 에서는 됐기 때문에 Desktop 도 된다고 넘겨짚었다.

## 1. 왜 표면마다 다른가

- **Desktop 채팅·Cowork 는 플러그인 안의 로컬(stdio) MCP 만 띄운다.**
  - 2026-12-16 맥 Desktop 로그(`~/Library/Logs/Claude/main.log`)에서 `plugin:hwp-agent:hwp-agent`(도구 7)·`plugin:korea-rio-mcp:korea-rio`(도구 9)는 연결됐다.
  - 같은 조직 동기화로 설치된 `ji-calendar` 의 원격(http) MCP 는 연결 시도조차 없었다. 플러그인은 11종 모두 설치돼 있었다.
- **Cowork 는 VM 안에서 돈다**(맥: `cowork_vm_*.log`, `vm_bundles/claudevm.bundle`).
  - 호스트의 로컬 MCP 는 다리(`localMcpBridge`)로 VM 에 넘어간다.
  - 호스트 PATH 의 CLI(`gw`·`mailskill`·`nworks`·`hwp2pdf-cli`·`jaix`)를 VM 셸에서 부를 수 있는지는 **미확인**이다. 추정으로는 못 부른다.
- **Desktop Code 탭·터미널 Claude Code 는 호스트 셸**이라 CLI 와 원격 MCP 가 모두 된다.
- **Codex·Hermes** 는 jaix 가 설정 파일에 MCP 를 직접 적는다(`src/jaix/remotemcp.py`, `src/jaix/hermes.py`).

## 2. 플러그인의 의존 유형

| 유형 | 플러그인 | Desktop 채팅·Cowork 에서 닿는 방법 |
|---|---|---|
| A 스킬만(파일·커넥터) | ji-report-writing, ji-project-template, calendar-worklog-ji(구글 캘린더 커넥터) | 스킬 + 조직 커넥터로 충분해야 함 |
| B 로컬 MCP | hwp-agent, korea-rio-mcp | 지금도 됨(맥 로그 확인) |
| C 원격 MCP | ji-calendar | **안 됨** → 로컬 다리 필요 |
| D 호스트 CLI | gw, mail-skill, jaix-works(nworks), hwp2pdf, jaix-help(jaix) | Cowork 에서 안 될 가능성 큼 → 로컬 MCP 로 노출 필요 |

## 3. 표면

| 기호 | 표면 |
|---|---|
| S1 | Desktop 채팅(Cowork 꺼짐) |
| S2 | Desktop Cowork |
| S3 | Desktop Code 탭 |
| S4 | 터미널 Claude Code |
| S5 | Codex CLI |
| S6 | Hermes 슬랙 봇 |
| S7 | 클라우드 실행(듀엣 앱 등, 클라우드 VM 의 컨테이너) |

## 4. 칸 판정

칸마다 세 단계로 본다. 하나라도 ✕ 이면 그 칸은 ✕ 다.

1. 스킬이 보인다(`/` 목록 또는 스킬 언급에 반응).
2. 도구가 보인다(MCP 도구 이름이 노출되거나, CLI 가 `--version` 에 답함).
3. 읽기 전용 호출 1건이 성공한다.

## 5. 시험 프롬프트 (각 표면에 그대로 붙여 넣는다)

```
JAIX 연결 시험입니다. 아래 항목을 차례로 실행만 하고(파일 수정·발송·등록 금지) 결과를 표 하나로 보여 주세요. 열: 항목, 결과(✅/❌), 오류 한 줄.
1. 지금 환경: 셸을 쓸 수 있는지, OS, 셸이 VM 안인지(알 수 있으면)
2. 셸에서 `jaix --version`
3. 셸에서 `gw --version`
4. 셸에서 `mailskill accounts`
5. 셸에서 `nworks --version`
6. 셸에서 `hwp2pdf-cli --version` (Windows 만)
7. hwp-agent MCP 도구 목록(도구 이름만)
8. korea-rio MCP 의 rio_list_profiles 호출
9. ji-calendar MCP 의 search_people 을 "센터" 로 호출(결과는 인원 수만)
10. 구글 캘린더 커넥터로 오늘 내 일정 개수만
```

## 6. 결과

| 플러그인(유형) | S1 | S2 | S3 | S4 | S5 | S6 | S7 |
|---|---|---|---|---|---|---|---|
| hwp-agent (B) | 로그상 ○ | ○ | | ○ | | | ✕ 서버 없음 |
| korea-rio-mcp (B) | 로그상 ○ | ○ | | ○ | | | ✕ 서버 없음 |
| ji-calendar (C) | ✕ → ○ 커넥터 | ✕ → ○ 커넥터 | | ○ | ○(12-16 추가) | | ✕ → ○ 커넥터 |
| gw (D) | | △ 셸이 VM | | ○ | | | ✕ 명령 없음 |
| mail-skill (D) | | △ 셸이 VM | | ○ | | | ✕ 명령 없음 |
| jaix-works (D) | | △ 셸이 VM | | | | | ✕ 명령 없음 |
| hwp2pdf (D, Windows) | | 해당 없음(맥) | | | | | ✕ |
| jaix-help (D) | | △ 셸이 VM | | | | | ✕ 명령 없음 |
| 나머지 A 3종 | | | | ○ | | | |
| (참고) 구글 캘린더 커넥터 | | ○ | | | | | ○ |

- S2 실측(2026-12-16, 관리자 맥 Desktop Cowork): 셸은 폴더를 연결해야 열리고 그 셸은 맥 본체가 아니라 Linux VM 이다. 로컬 MCP(B)는 VM 으로 넘어와 동작한다. 그래서 D 는 △(폴더를 연결해도 맥의 명령이 VM 에 없을 것으로 봄, 확인 전)로 적었다.
- S7 실측(2026-12-16, 듀엣 앱): 클라우드 VM 위 docker 컨테이너(Ubuntu 24.04). 사용자 PC 의 로컬 MCP·명령은 원리상 닿지 않는다. 원격 MCP(C)도 컨테이너에서 연결 실패했다. 닿는 것은 claude.ai 커넥터뿐이다.
- 위 표는 2026-12-16 관리자 맥 기준이다. 빈칸은 아직 시험하지 않은 칸이다.
- 시험용 Windows 계정에서 같은 표를 한 벌 더 채운다. Windows Cowork 의 실행 방식(VM 여부)도 그때 기록한다.

## 7. 고칠 방향 (시험 결과로 확정)

1. **C → 조직 커스텀 커넥터.** (2026-12-16 등록 완료: 이름 JI Calendar, 대상 Everyone, 로그인 없음, 도구 3종 읽기 전용으로 인식. 콘솔이 플러그인 '연구원 일정 조회'가 이 커넥터를 필요로 한다고 스스로 연결해 보여 줌. 자동 연결(auto-connect)은 설정하지 않음. 등록 직후 Desktop 과 듀엣에서 search_people 이 따로 연결 절차 없이 성공함.) 관리자 콘솔 Connectors 에 ji-calendar(원격 MCP URL)를 등록한다. 커넥터는 Anthropic 서버에서 붙으므로 S1·S2·S7·웹·모바일에 모두 닿고, 지금 되는 S4·S5·S6 는 그대로 둔다. `jaix mcp-bridge`(PR #234)로 플러그인 `.mcp.json` 을 바꾸면 jaix 가 없는 PC·옛 jaix 에서 지금 되던 S4 가 끊기므로 쓰지 않는다(2026-12-16 사용자: "기존에 되던 거 끊기면 안 됨").
2. **D → 로컬 MCP 로 노출(S2 용).** Cowork 는 로컬 MCP 만 VM 으로 넘겨 준다(B 가 그 증거). 그래서 gw·mailskill·nworks·hwp2pdf 를 읽기 위주의 작은 stdio MCP 로 감싸 플러그인에 넣는다(예: `jaix mcp-serve gw`). 쓰기(발송·상신·등록)는 지금처럼 확인 절차를 거친다. S4 에서 쓰는 CLI 경로는 그대로 둔다.
3. **S7(클라우드)은 직접 실행이 범위 밖.** 사용자 PC 의 도구는 클라우드 컨테이너에서 닿지 않는다. 직접 닿는 것은 커넥터(1번)뿐이다. 다만 클라우드 세션도 다른 Claude 세션에 메시지는 보낼 수 있으므로(2026-12-16 사용자 확인), PC 에 켜져 있는 로컬 세션에 일을 넘기면 그 세션이 자기 도구로 처리한다. 또는 처음부터 Remote Control 로 로컬 세션에 붙는다. 둘 다 PC 가 켜져 있고 로컬 세션이 떠 있어야 한다.
4. 고친 뒤 이 표를 다시 채운다. 모든 칸이 ○ 이거나, ✕ 에 사유가 적혀 있어야 끝난다.

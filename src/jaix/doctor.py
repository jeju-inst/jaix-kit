"""jaix doctor: 런타임·PATH·마켓플레이스 등록·플러그인 버전이 잠금과 맞는지. 어긋나면 고치는 방법 한 줄(인수 시험 0-3).

판정: ok 통과 · warn 주의(동작은 함, 손볼 것 있음) · fail 실패(종료 코드 1) · skip 해당 없음.
"""
import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

from jaix import claude, clis, codex, gw, hancom, hermes, hermesbot, hwpjar, hwprhwp, overlap, paths, plugbin, pluginmcp, proc, remotemcp, runtimes, schedule, selfupdate, uvpython, winenv, winsac, works
from jaix.lock import MARKETPLACE, same_commit
from jaix.paths import IS_WIN

MARK = {"ok": "[통과]", "warn": "[주의]", "fail": "[실패]", "skip": "[생략]", "info": "[안내]"}
DETAIL_TAIL = 3  # 실패 원인의 출력 끝 줄은 doctor 에선 이만큼(전부는 jaix report)
FIX_SETUP = "jaix setup" if IS_WIN else "jaix setup (맥은 안내된 설치 명령)"


@dataclass
class Check:
    status: str
    area: str
    message: str
    fix: str = ""
    detail: list = field(default_factory=list)  # 실패 원인 줄(어느 키·명령·코드·출력 끝). 실패·주의 아래에 보인다


FIX_STALE = ("명령창은 새로 열어 다시 실행 · Claude 앱은 알림 영역(^)의 Claude 아이콘 오른쪽 클릭 → Exit 뒤 다시 열기")


def check_runtimes(lock=None):
    out = []
    for rt in runtimes.RUNTIMES:
        if not rt.applies:
            if rt.key == "hwp2pdf":
                out.append(Check("skip", rt.label, "Windows 전용(한컴오피스) — 이 OS에서는 rhwp 근사 렌더를 씀"))
            continue
        found = runtimes.find(rt)
        if runtimes.ok(rt, found) and runtimes.outdated(rt, found):
            out.append(Check("warn", rt.label, f"{found.version} — 업데이트 필요: {rt.min_version} 이상({rt.min_reason})",
                             "jaix update (직접 설치했으면 새 설치기로)"))
        elif runtimes.ok(rt, found) and found.stale:
            out.append(Check("warn", rt.label, f"{found.version or '있음'} ({found.path}) — 새 창에서는 보이지만 "
                                                "이 창(설치 전에 연 창·앱)에는 없음", FIX_STALE))
        elif runtimes.ok(rt, found):
            out.append(Check("ok", rt.label, f"{found.version or '있음'} ({found.path})"))
        elif not runtimes.required(rt, lock):
            what = f"{found.version} — {runtimes.need(rt, found)}" if found.path else \
                ("없음 — 깔았던 기록은 있는데 파일이 사라짐, " + runtimes.AV_HINT if runtimes.vanished(rt) else "없음")
            out.append(Check("skip", rt.label, f"{what} — 선택 도구({rt.purpose})", f"jaix setup --runtimes {rt.key}"))
        elif found.path:
            out.append(Check("fail", rt.label, f"{found.version} — {runtimes.need(rt, found)} ({rt.purpose})",
                             FIX_SETUP if IS_WIN else rt.hint))
        else:
            gone = runtimes.vanished(rt)
            out.append(Check("fail", rt.label, f"없음 ({rt.purpose})" + (" — 깔았던 기록은 있는데 파일이 사라짐" if gone else ""),
                             f"{runtimes.AV_HINT} · 그 뒤 {FIX_SETUP}" if gone else (FIX_SETUP if IS_WIN else rt.hint)))
        if rt.key == "hwp2pdf" and found.path and not runtimes.hancom_installed():
            out.append(Check("warn", "한컴오피스", "없음 → HWP 렌더는 rhwp 근사 렌더로 대체 (hwp2pdf는 설치돼 있음)",
                             "정확한 렌더가 필요하면 한컴오피스 설치"))
    return out


def check_runtime_copies():
    """jaix 사본을 따로 두는 런타임(own_copy)이 두 벌 이상이면 알린다 — 지우지 않는다. 어느 것이 PATH 에서 먼저
    잡히는지, 도구가 쓰는 환경변수가 jaix 사본을 가리키는지 함께 보인다."""
    if not IS_WIN:
        return []
    out = []
    for rt in runtimes.RUNTIMES:
        if not rt.own_copy:
            continue
        found = runtimes.copies(rt)
        mine = next((f for f in found if f.managed), None)
        if mine and rt.env_var:
            have = winenv.get_user_env(rt.env_var)
            if not have or os.path.normcase(have) != os.path.normcase(mine.path):
                out.append(Check("warn", f"{rt.label} 경로({rt.env_var})",
                                 f"{have or '없음'} — jaix 사본({mine.path})을 가리키지 않음, 도구가 PATH 의 다른 사본을 쓸 수 있음",
                                 "jaix setup"))
        if len(found) < 2:
            continue
        def desc(i, f):
            tags = ["PATH에서 먼저 잡힘"] if i == 0 else []
            if f.managed:
                tags.append("jaix 사본")
            return f"{f.path} ({f.version or '판 모름'}{', ' + ', '.join(tags) if tags else ''})"
        listing = "; ".join(desc(i, f) for i, f in enumerate(found))
        how = (f"jaix·hwp-agent 는 {rt.env_var} 로 jaix 사본을 씀. " if rt.env_var else "")
        out.append(Check("warn", f"{rt.label} 두 벌", listing,
                         how + "다른 사본은 jaix 가 지우지 않음 — 안 쓰면 설정 → 앱에서 제거(관리자 설치면 관리자에게)"))
    return out


MAIL_PLUGIN = "mail-skill"  # 잠금 entry 이름(plugin.json name)
MAIL_PYTHON = uvpython.DEFAULT  # mail 스크립트는 PATH 의 python3 대신 uv 관리 Python 3.12 로 돈다(mail-skill-dev 설계)


def check_mail_python(lock):
    """mail 플러그인이 잠금에 있으면 그 스크립트가 쓸 uv 관리 Python 이 있는지. PATH 의 python3 는 세지 않는다."""
    if not any(p.name == MAIL_PLUGIN for p in lock.plugins):
        return []
    area = "mail Python"
    if not runtimes.find(runtimes.BY_KEY["uv"]).path:
        return [Check("fail", area, "uv 없음 — mail 스크립트를 띄울 수 없음", FIX_SETUP if IS_WIN else "brew install uv")]
    found = uvpython.find(MAIL_PYTHON)
    if not found:
        # 맥·리눅스는 uv run --python 이 처음 실행 때 받아도 되므로 주의로만(check_uv_python 과 같은 기준)
        return [Check("fail" if IS_WIN else "warn", area, f"uv 관리 Python {MAIL_PYTHON} 없음 — mail 스크립트가 돌지 않음",
                      "jaix setup (다시 실행)" if IS_WIN else f"uv python install {MAIL_PYTHON}")]
    return [Check("ok", area, f"uv 관리 Python {MAIL_PYTHON} ({found})")]


def check_uv_python():
    """플러그인 MCP(uvx)가 쓸 uv 관리 Python. Windows에서 없으면 Claude 앱이 받다가 가상화로 깨져
    MCP가 오류 없이 안 뜬다(jaix-kit#14). 맥·리눅스는 uvx가 처음 실행 때 받아도 되므로 주의로만."""
    area = "uv 관리 Python"
    if not runtimes.find(runtimes.BY_KEY["uv"]).path:
        return [Check("skip", area, "uv 없음 (위 uv 항목 참고)")]
    out = []
    missing = [v for v in uvpython.recorded() if not uvpython.find(v)]
    if missing:
        out.append(Check("fail" if IS_WIN else "warn", area,
                         f"{', '.join(missing)} 없음 — Claude 앱에서 HWP 등 플러그인 도구가 조용히 안 뜸",
                         "jaix setup (다시 실행)" if IS_WIN else f"uv python install {' '.join(missing)}"))
    else:
        out.append(Check("ok", area, ", ".join(uvpython.recorded())))
    for d in uvpython.virtualized_dirs():
        out.append(Check("warn", "uv 가상화 흔적", f"Claude 앱 안에서 받은 uv 파일: {d}",
                         "위 항목이 통과면 무해. 도구가 계속 안 보이면 이 폴더를 지우고 Claude 재시작"))
    return out


def check_hwp_jar(lock):
    """hwp-agent 변환기 jar. 없으면 처음 hwp를 변환할 때 에이전트가 setup 안내를 보고 우회한다(jaix-kit#19)."""
    if not hwpjar.plugin(lock):
        return []
    if hwpjar.dest().is_file():
        return [Check("ok", "HWP 변환기(jar)", str(hwpjar.dest()))]
    return [Check("fail", "HWP 변환기(jar)", f"없음 — hwp → hwpx 변환이 안 됨 ({hwpjar.dest()})", "jaix setup")]


def check_rhwp(lock):
    """hwp-agent 폴백 렌더 엔진. 없으면 한글이 열린 PC에서 미리보기(pdf·verify)가 결과 없이 끝난다."""
    if not hwpjar.plugin(lock):
        return []
    if hwprhwp.exe().is_file():
        return [Check("ok", "HWP 미리보기 엔진(rhwp)", f"{hwprhwp.installed_version() or '버전 미상'} · {hwprhwp.exe()}")]
    return [Check("warn", "HWP 미리보기 엔진(rhwp)",
                  "없음 — 한글이 열려 있으면 미리보기 렌더가 안 됨(한글을 닫으면 한컴으로 렌더)", "jaix setup")]


def check_hancom_consent():
    """한컴 PC에서만 한 줄. 답이 없으면 첫 변환이 보이지 않는 동의 창에서 멈춘다(약 2분 뒤 rhwp 근사 렌더)."""
    path = hancom.option_info()
    if not hancom.present() or path is None:
        return []
    if not hancom.applies():
        ver = hancom.installed_version() or "버전 미상"
        return [Check("skip", hancom.AREA, f"한컴 {ver} — 미리 답하기는 확인된 2022({hancom.VERSION})만 "
                                          "(첫 변환이 멈추면 한글을 한 번 열어 답하세요)")]
    if not path.exists():
        return [Check("warn", hancom.AREA, "답 없음 — 첫 변환이 보이지 않는 동의 창에서 멈출 수 있음", "jaix setup")]
    got = hancom.answers(path)
    if all(got.get(k) == "0" for k in hancom.KEYS):
        return [Check("ok", hancom.AREA, "'동의 안 함'으로 답해 둠")]
    if all(got.get(k) in ("0", "1") for k in hancom.KEYS):
        return [Check("ok", hancom.AREA, "답해 둠")]
    return [Check("warn", hancom.AREA, "답 없음(한글 설정 파일은 있음) — 첫 변환이 동의 창에서 멈출 수 있음",
                  "한글을 한 번 직접 열어 동의 창에 답하세요")]


def _same(a, b):
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def check_path():
    if not IS_WIN:
        return []
    out = []
    state, n = winenv.path_length_state()
    if state == "long":
        out.append(Check("fail", "PATH", f"사용자 PATH 가 너무 김({n}자) — 새 창에 jaix·claude 가 안 잡힘",
                         "jaix update (원래 값을 남기고 중복·없는 폴더를 빼 줄임)"))
    # jaix가 깐 폴더와 winget 바로가기 폴더는 사용자 PATH에 있어야 새 창·다시 연 앱이 찾는다
    dirs = {paths.bin_dir()}
    # 설치본(Inno 가 {app}\\jaix 에 깔고 PATH 에 넣음)만: 새 명령창이 jaix 를 찾으려면 그 폴더가 있어야 한다.
    # 풀어서 쓰는 jaix-windows.zip 은 PATH 에 넣지 않으므로 묻지 않는다
    if paths.exe_dir() and _same(paths.exe_dir(), paths.jaix_home() / "jaix"):
        dirs.add(paths.exe_dir())
    for rt in runtimes.RUNTIMES:
        found = runtimes.find(rt)
        if found.managed:
            dirs.add(rt.path_dir())
        elif found.path and Path(found.path).parent == paths.winget_links():
            dirs.add(paths.winget_links())
    for d in sorted(dirs, key=str):
        if not d.is_dir():
            continue
        if winenv.in_user_path(d):
            out.append(Check("ok", "PATH", f"{d}"))
        else:
            out.append(Check("fail", "PATH", f"{d} 가 사용자 PATH에 없음", "jaix setup 다시 실행 후 새 창 열기"))
    return out


def check_gw():
    area = "gw(그룹웨어)"
    if not gw.source():
        return [Check("skip", area, "끔 (--gw-source none)")]
    other = gw.foreign()
    if other:  # 개발용 gw를 지키려고 jaix가 일부러 건너뛴 것 — 실패가 아니다
        return [Check("skip", area, f"개발용 gw가 있어 jaix가 설치·갱신하지 않음: {'; '.join(other)}")]
    have, info = gw.installed_version(), gw.latest()
    if not info:
        if have:
            return [Check("ok", area, f"{have} 설치됨 (원내 위치에 닿지 않아 최신인지는 확인 못 함)"), *_gw_base_url()]
        if gw.unpublished():
            return [Check("skip", area, "아직 배포 전 — 배포가 시작되면 jaix update가 설치")]
        return [Check("warn", area, "원내 위치에 닿지 않아 설치 안 됨 (원내망 필요)", "원내망(사무실·VPN)에서 jaix setup")]
    if not have:
        return [Check("fail", area, f"원내 위치에 닿는데 설치 안 됨 (배포 {info['version']})", "jaix setup")]
    if not gw.same(have, info["version"]):
        return [Check("warn", area, f"{have} 설치됨 — 배포 버전은 {info['version']}", "jaix update"), *_gw_base_url()]
    return [Check("ok", area, f"{have} (배포 버전과 같음)"), *_gw_base_url()]


def check_works(lock):
    area = "웍스(nworks)"
    if not works.plugin(lock):
        return []
    want = works.spec(lock)["nworks"]
    have, integrity = works.installed()
    other = None if (have == want["version"] and integrity == want["integrity"]) else works.existing(want["version"])
    if other:
        out = [Check("ok", area, f"이미 설치된 {other[1]} 를 씀 ({other[0]})")]
    elif not have:
        return [Check("fail", area, "설치 안 됨", "jaix setup")]
    elif have != want["version"] or integrity != want["integrity"]:
        return [Check("warn", area, f"{have} 설치됨 — 잠금은 {want['version']}", "jaix update")]
    else:
        out = [Check("ok", area, f"{have} (잠금과 같음, {works.home()})")]
    if not other and IS_WIN and not winenv.in_user_path(works.bin_dir()):
        out.append(Check("warn", area, "실행 폴더가 사용자 PATH에 없음", "jaix setup"))
    elif not other and not IS_WIN and not works.on_path():
        out.append(Check("warn", area, "PATH에서 jaix 가 깐 nworks 가 안 보임 — 스킬이 부르지 못함",
                         f"{works.link_dir()} 를 PATH에 추가하고 jaix setup"))
    if not works.saved_client():
        out.append(Check("warn", "웍스 기관 앱 정보", "없음 — 처음 한 번은 원내망에서 받아야 함(그 뒤로는 원외에서도 됨)", "원내망(사무실·VPN)에서 jaix setup 한 번"))
    elif not works.logged_in():
        out.append(Check("warn", "웍스 로그인", "아직 안 함 — 처음 쓸 때 한 번", "jaix connect works"))
    else:
        out.append(Check("ok", "웍스 로그인", "됨"))
    return out


def check_plugin_bin(lock):
    """플러그인 cli/(예전 bin/) 명령(예: mailskill)이 PATH 에 잡히는가. jaix 가 올린 것만 보인다(TS-RUNTIME-4) —
    Claude Code 가 PATH 에 붙여 주던 것은 bin/ 뿐이라 cli/ 로 옮긴 뒤로는 맥·리눅스도 jaix 링크에 기댄다."""
    rec = plugbin.recorded()
    out = []
    for p in lock.plugins:
        r = rec.get(p.name)
        if r is None:
            # 기록이 없으면 bin 이 있는지 모른다 — 아무 기록도 없을 때만 한 번 알린다(아래)
            continue
        cmds = r.get("commands") or []
        if not cmds:
            continue
        area = f"플러그인 명령({p.name})"
        if r.get("sha") != p.sha:
            out.append(Check("warn", area, f"잠금과 다른 커밋의 명령 ({str(r.get('sha'))[:7]})", "jaix update"))
            continue
        missing = [Path(c).name for c in cmds if not Path(c).exists()]
        if missing:
            out.append(Check("fail", area, f"없음: {', '.join(missing)}", "jaix setup"))
            continue
        names = [Path(c).stem if IS_WIN else Path(c).name for c in cmds]
        hidden = [n for n in names if not (shutil.which(n) and Path(shutil.which(n)).parent == plugbin.link_dir())]
        if hidden and not IS_WIN:
            out.append(Check("warn", area, f"PATH에서 jaix 것이 안 잡힘: {', '.join(hidden)} — 스킬이 다른 것을 부르거나 못 찾음",
                             f"{plugbin.link_dir()} 를 PATH 앞쪽에 두기"))
        elif hidden and IS_WIN and not winenv.in_user_path(plugbin.link_dir()):
            out.append(Check("fail", area, f"{plugbin.link_dir()} 가 사용자 PATH에 없음", "jaix setup 다시 실행 후 새 창 열기"))
        else:
            out.append(Check("ok", area, f"{', '.join(sorted(set(names)))} ({plugbin.link_dir()})"))
    if not rec and lock.plugins:
        out.append(Check("warn", "플러그인 명령", "아직 확인 안 함 — 스킬이 부르는 명령(mailskill 등)이 PATH에 없을 수 있음", "jaix update"))
    return out


def _gw_base_url():
    """설치된 gw 가 그룹웨어 주소를 아는가(share.toml [gw].base_url 또는 GW_BASE_URL)."""
    if gw.base_url():
        return [Check("ok", "gw 그룹웨어 주소", "설정됨")]
    return [Check("warn", "gw 그룹웨어 주소", f"없음 — gw 가 그룹웨어에 접속하지 못함 ({gw.share_toml()})",
                  "원내망(사무실·VPN)에서 jaix setup")]


# 플러그인 도구 중 셸 명령으로도 부르는 것: {플러그인 이름: 실행파일 이름}. 스킬이 PATH에서 찾으므로
# 따로 깐 옛 실행파일(단독 Inno 설치본 등)이 먼저 잡히면 잠금과 다른 판이 돈다
PATH_TOOLS = {"hwp-agent": "hwp-agent"}


def _tool_version(exe):
    try:
        code, out = proc.run(exe, ["--version"], timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"\d+(?:\.\d+)+(?:\+\S+)?", out) if code == 0 else None
    return m.group(0) if m else None


def check_path_tools(lock):
    out = []
    for p in lock.plugins:
        name = PATH_TOOLS.get(p.name)
        exe = paths.which(name) if name and p.version else None
        if not exe:
            continue
        have = _tool_version(exe)
        area = f"PATH의 {name}"
        if have and gw.same(have, p.version) and "+" not in have:
            out.append(Check("ok", area, f"{have} (잠금과 같음 · {exe})"))
            continue
        what = "버전을 읽지 못함" if not have else f"개발판 {have}" if "+" in have or have.startswith("0.") else have
        out.append(Check("warn", area, f"{what} ≠ 잠금 {p.version} — 스킬이 셸 명령으로 부르면 이것이 잡힘 ({exe})",
                         "따로 깐 것이면 지우거나(설정 → 앱) 잠금 버전으로 올리기. 개발용이면 그대로 둬도 됨"))
    return out


def check_overlaps(lock):
    """같은 도구가 한 호스트에 두 벌 — 알리기만 한다. 지울 것은 사용자가 고른다."""
    out = []
    for host, found in (("Claude", overlap.claude_overlaps(lock)), ("Codex", overlap.codex_overlaps(lock))):
        for name, hits in found.items():
            out.append(Check("warn", f"{host} 중복 {name}",
                             f"jaix 것 말고도 있음: {'; '.join(hits)} — 같은 도구가 두 번 실려 토큰이 두 배로 듦",
                             "하나만 남기세요(jaix는 지우지 않음). jaix 것을 쓰려면 위 플러그인을 끄거나 스킬 링크·MCP 항목을 지우기"))
    return out


def check_load():
    """켜진 MCP 서버·스킬이 많으면 매 요청에 실리는 분량이 커져 사용량 한도에 빨리 닿는다(TS-TOKEN)."""
    out = []
    for host, (mcp, skills) in (("Claude", overlap.claude_load()), ("Codex", overlap.codex_load())):
        if not mcp and not skills:
            continue
        est = overlap.estimate(mcp, skills)
        msg = f"MCP 서버 {mcp}개 · 스킬 {skills}개 (상시 약 {est // 1000}k 토큰 어림)"
        if est > overlap.BUDGET:
            out.append(Check("warn", f"{host} 도구 수", msg + f" — {overlap.BUDGET // 1000}k를 넘어 사용량 한도에 빨리 닿을 수 있음",
                             "안 쓰는 MCP 서버·플러그인을 끄기"))
        else:
            out.append(Check("ok", f"{host} 도구 수", msg))
    return out


def check_claude(lock):
    out = []
    if claude.desktop_started_before_setup():
        out.append(Check("warn", "Claude 앱", "jaix setup 전에 켜진 채로 떠 있음 — 새 도구·Git 위치를 몰라 Code 탭 `/`에 "
                                             "jaix 도구가 안 보일 수 있음", FIX_STALE))
    managed = claude.managed_declaration()
    if managed:
        out.append(Check("ok", "Claude 등록", f"관리자 배포가 jaix 마켓플레이스를 내려줌 ({managed})"))
    else:
        try:
            settings = claude.read_json(claude.settings_path())
        except ValueError as e:
            return [Check("fail", "Claude 설정", f"{claude.settings_path()} 를 읽을 수 없음: {e}",
                          "파일의 JSON 문법을 고친 뒤 jaix setup")]
        entry = (settings.get("extraKnownMarketplaces") or {}).get(MARKETPLACE)
        if not entry:
            out.append(Check("fail", "Claude 등록", "사용자 설정에 jaix 마켓플레이스 없음", "jaix setup"))
        elif not claude.is_jaix_source(entry):
            out.append(Check("warn", "Claude 등록", f"'jaix'가 다른 소스를 가리킴: {entry.get('source')}",
                             "개발용 설정이면 그대로 두고, 아니면 그 항목을 지운 뒤 jaix setup"))
        elif entry.get("autoUpdate") is not True:
            out.append(Check("fail", "Claude 자동 업데이트", "autoUpdate가 꺼져 있음 — 새 버전이 저절로 오지 않음",
                             "jaix setup (autoUpdate를 다시 켬)"))
        else:
            out.append(Check("ok", "Claude 등록", "jaix 마켓플레이스 · autoUpdate 켜짐"))
        enabled = settings.get("enabledPlugins") or {}
        off = [p.id for p in lock.plugins if enabled.get(p.id) is not True]
        if off:
            out.append(Check("fail", "Claude 플러그인 켜기", f"꺼져 있음: {', '.join(off)}", "jaix setup"))
    have = claude.installed()
    cli = claude.find_cli()
    missing = []
    for p in lock.plugins:
        rec = have.get(p.id)
        if claude.matches(p, rec):
            out.append(Check("ok", f"Claude {p.name}", p.label))
        elif rec:
            now = rec.get("version") or (rec.get("gitCommitSha") or "")[:7]
            out.append(Check("fail", f"Claude {p.name}", f"설치 {now} ≠ 잠금 {p.label}",
                             "Claude 앱을 완전히 종료했다가 다시 열기 (또는 jaix update)"))
        else:
            missing.append(p)
    if missing:
        # 잠금 대비 누락은 늘 실패(jaix-kit#19: 0개인데 '정상'으로 나왔다). Desktop 재시작만으로는 깔리지 않는다
        names = ", ".join(p.name for p in missing)
        out.append(Check("fail", "Claude 플러그인", f"{len(missing)}/{len(lock.plugins)}개 설치 안 됨: {names}",
                         "jaix setup" if cli else
                         "Claude 앱에서 Code 탭을 열었다 닫고 한 번 더 열기(첫 번째에 등록, 두 번째에 설치)"))
    if paths.desktop_installed():
        if managed:
            out.append(Check("skip", "Claude 데스크톱·Cowork",
                             "관리자 배포 대상(조직 플러그인) — jaix는 Code 탭·Claude Code에만 등록함"))
        else:  # 관리자 배포가 없는 PC(개인 구독 계정) — 설치 완료 안내(#119)와 같은 말
            out.append(Check("info", "Claude 데스크톱·Cowork",
                             "Cowork(채팅)는 직접 추가: Customize → Plugins → Add → Add marketplace → Add from a repository → jeju-inst/jaix-kit → Sync "
                             "(GitHub 앱 접근 허용 필요, 메일 제외) — jaix 는 Cowork 설치 여부를 확인하지 못함"))
    return out


def _what(spec):
    return spec.get("url") if codex.is_remote(spec) else spec.get("command")


def check_codex(lock):
    if not codex.find_cli():
        return [Check("skip", "Codex", "설치 안 됨")]
    if not codex.marketplace_configured():
        return [Check("fail", "Codex 등록", "jaix 마켓플레이스 없음", "jaix setup --channels codex")]
    out = [Check("ok", "Codex 등록", "jaix 마켓플레이스")]
    snap = codex.snapshot_lock()
    snap_sha = {p["name"]: p["source"].get("sha") for p in (snap or {}).get("plugins", [])}
    enabled, rec = codex.enabled_plugins(), codex.recorded()
    for p in lock.plugins:
        if p.id not in enabled:
            out.append(Check("fail", f"Codex {p.name}", "설치 안 됨", "jaix setup --channels codex"))
        # 기록이 낡아도 깔린 사본이 잠금과 같으면 통과(#48: marketplace upgrade 가 사본만 새로 받는 일이 있다)
        elif (same_commit(rec.get(p.id), p.sha) or same_commit(codex.cache_head(p.name), p.sha)
              or (p.id not in rec and same_commit(snap_sha.get(p.name), p.sha))):
            out.append(Check("ok", f"Codex {p.name}", p.label))
        else:
            out.append(Check("fail", f"Codex {p.name}", f"잠금 {p.label}보다 옛 버전", "jaix update"))
    # Codex는 플러그인 MCP의 ${CLAUDE_PLUGIN_ROOT}를 치환하지 않는다(#23) → jaix가 쓴 절대경로 항목이 있어야 뜬다
    want = codex.mcp_servers(lock)
    owned = codex.owned_mcp()
    # 사용자가 같은 이름을 직접 정의한 것(jaix가 맡지 않은 것)은 그대로 둔다
    stale = [n for n, spec in want.items()
             if codex._current(n) != spec and (codex._current(n) is None or n in owned)]
    # jaix가 쓴 항목을 다른 실행파일(예: hwp-agent 단독 설치본 exe)이 덮어쓴 것과, 항목이 없거나 옛 경로인 것을 가른다
    taken = {n: _what(codex._current(n)) for n in stale
             if codex._current(n) and codex.ident(codex._current(n)) != codex.ident(want[n])}
    fix_taken = "단독 설치본의 MCP 등록을 끈 뒤 jaix update 로 되돌리기"
    for n, cmd in taken.items():
        out.append(Check("fail", "Codex MCP", f"다른 설치본({cmd})이 {n} MCP 항목을 차지함", fix_taken))
    # jaix update 가 한 번 돈 뒤에는 그 항목을 사용자 것으로 보고 손을 뗀다(owned 에서 빠짐) → jaix가 썼던 항목만
    # 주의로 계속 알린다. 처음부터 사용자가 정의한 항목(released 에 없음)은 예전처럼 조용히 둔다
    released = codex.released_mcp()
    for n, spec in want.items():
        cur = codex._current(n)
        if n in released and n not in taken and cur and codex.ident(cur) != codex.ident(spec):
            out.append(Check("warn", "Codex MCP", f"jaix가 쓴 {n} MCP 항목을 다른 실행파일({_what(cur)})이 바꿔 씀",
                             f"단독 설치본이면 {fix_taken} · 직접 바꾼 것이면 무시해도 됨"))
    rest = [n for n in stale if n not in taken]
    if rest:
        out.append(Check("fail", "Codex MCP", f"플러그인 MCP 경로가 config.toml에 없음/옛것: {', '.join(rest)}",
                         "jaix update"))
    elif want and not taken and not any(c.status == "warn" and c.area == "Codex MCP" for c in out):
        out.append(Check("ok", "Codex MCP", ", ".join(want)))
    return out


def _installed_root(plugin):
    """Claude 가 깐 플러그인 폴더, 없으면 Codex 사본."""
    rec = claude.installed().get(plugin.id) or {}
    p = rec.get("installPath")
    if p and Path(p).is_dir():
        return Path(p), "Claude"
    root = codex.plugin_root(plugin.name)
    return (root, "Codex") if root else (None, None)


def remote_mcp_state(lock):
    """잠금의 원격(HTTP) MCP 서버별 등록 상태 {이름: {"url", "plugin", "registered": [채널], "missing": [채널]}}.
    Claude 는 플러그인이 깔려 있으면 등록된 것(플러그인 .mcp.json 을 그대로 띄움). Codex 는 config.toml, Hermes 는
    config.yaml 에 같은 이름이 있어야 한다(jaix 가 적는다 — jaix-kit#170)."""
    servers, in_claude = {}, set()
    for p in lock.plugins:
        root, who = _installed_root(p)
        if not root:
            continue
        cfg = pluginmcp.local(root)
        for name, spec in remotemcp.servers_in(cfg).items():
            servers[name] = {**spec, "plugin": p.name}
            if who == "Claude":
                in_claude.add(name)
    for name, spec in remotemcp.recorded().items():  # Hermes 만 고른 PC: 잠금에서 읽어 둔 목록
        if spec.get("plugin") in {p.name for p in lock.plugins}:
            servers.setdefault(name, spec)
    if not servers:
        return {}
    by_name = {p.name: p for p in lock.plugins}
    have_claude = claude.installed()
    codex_on = bool(codex.find_cli() and codex.marketplace_configured())
    hermes_on = bool(hermes.installed() and hermesbot.find_hermes())
    try:
        hermes_text = hermesbot.config_path().read_text(encoding="utf-8") if hermes_on else ""
    except OSError:
        hermes_text = ""
    out = {}
    for name, spec in servers.items():
        reg, miss = [], []
        plugin = by_name.get(spec.get("plugin"))
        if name in in_claude:
            reg.append("Claude")
        elif claude.find_cli() and plugin and plugin.id not in have_claude:
            miss.append("Claude")
        if codex_on:
            cur = codex._current(name)
            if cur and cur.get("url") == spec["url"]:
                reg.append("Codex")
            else:
                miss.append("Codex(다른 항목이 같은 이름을 씀)" if cur else "Codex")
        if hermes_on:  # 같은 이름이 있어도 다른 주소(옛 것·사용자 정의)면 등록으로 보지 않는다(Codex P2)
            if hermesbot._yaml_mcp_url(hermes_text, name) == spec["url"]:
                reg.append("Hermes")
            else:
                has = hermesbot._yaml_has_key(hermes_text, "mcp_servers", name)
                miss.append("Hermes(다른 항목이 같은 이름을 씀)" if has else "Hermes")
        out[name] = {"url": spec["url"], "plugin": spec.get("plugin"), "registered": reg, "missing": miss}
    return out


def check_remote_mcp(lock, probe=None):
    """원격 MCP: '등록 안 됨'(jaix update 로 고침)과 '접속 실패'(인터넷·서버 쪽)를 따로 알린다."""
    probe = probe or remotemcp.probe
    out = []
    for name, st in sorted(remote_mcp_state(lock).items()):
        area = f"원격 MCP {name}"
        if st["missing"]:
            out.append(Check("fail", f"{area} 등록", f"등록 안 됨: {', '.join(st['missing'])}"
                             + (f" (등록됨: {', '.join(st['registered'])})" if st["registered"] else ""),
                             "jaix update" if not any("다른 항목" in m for m in st["missing"]) else
                             "같은 이름의 옛·직접 넣은 항목을 지운 뒤 jaix update (일부러 바꾼 것이면 그대로 둬도 됨)"))
        elif not st["registered"]:
            out.append(Check("fail", f"{area} 등록", "등록 안 됨(Claude·Codex·Hermes 어디에도)", "jaix update"))
        else:
            out.append(Check("ok", f"{area} 등록", ", ".join(st["registered"])))
        tools, why = probe(st["url"])
        if why:
            out.append(Check("warn", f"{area} 접속", f"접속 실패: {why}",
                             "인터넷 연결 확인 — 다른 사이트는 되는데 계속 실패하면 AI센터에(서버 쪽 문제)"))
        else:
            out.append(Check("ok", f"{area} 접속", f"접속됨(도구 {len(tools)}개)"))
    return out


def check_hermes_bot():
    """jaix가 깐 Hermes 슬랙 봇. jaix가 손댄 적이 없으면 보지 않는다."""
    rec = hermesbot.recorded()
    if not rec.get("status"):
        return []
    area = "Hermes 슬랙"
    if rec["status"] == "failed":
        return [Check("fail", area, rec.get("error") or "설치 실패", "jaix setup --channels hermes (AI센터 연결 코드 필요)",
                      hermesbot.detail_lines(rec.get("error_detail"), tail=DETAIL_TAIL))]
    if rec["status"] == "foreign":  # 직접 만든 봇을 지키느라 연결 코드를 안 쓴 것 — 실패가 아니다(#211)
        return [Check("warn", area, f"이 PC 의 Hermes 는 직접 연결한 슬랙 봇({rec.get('foreign_bot') or '이름 확인 못 함'})으로 "
                                    "돌고 있어 JAIX 봇은 연결하지 않음(연결 코드는 그대로 유효)",
                      "지금 봇을 계속 쓰면 그대로 두세요 · JAIX 봇으로 바꾸려면 jaix hermes remove → jaix connect slack "
                      "(직접 만든 봇의 설정은 따로 보관됨)")]
    if not hermesbot.find_hermes():
        return [Check("fail", area, "hermes 실행 파일이 없음", "jaix setup --channels hermes")]
    if rec["status"] == "no-code" and not hermesbot.linked_id(rec):  # 연결 기록·토큰이 있으면 연결된 것(아래 점검)
        return [Check("warn", area, "Hermes는 있으나 슬랙 연결 안 됨(연결 코드 없음)", "AI센터에서 연결 코드를 받아 jaix-setup 다시")]
    out = []
    if not (hermesbot.env_has("SLACK_BOT_TOKEN") and hermesbot.env_has("SLACK_APP_TOKEN")):
        out.append(Check("fail", area, "Hermes .env 에 슬랙 토큰이 없음", "AI센터에 새 연결 코드 요청"))
    elif IS_WIN and not hermesbot.startup_entries():
        out.append(Check("fail", area, "gateway 시작프로그램 항목이 없음 — 로그온 때 봇이 뜨지 않음",
                         "hermes gateway install"))
    else:
        slack = rec.get("slack") or {}
        renamed = f" (Hermes-{slack['renamed_from']} 에서 이름 바꿈)" if slack.get("renamed_from") else ""
        out.append(Check("ok", area, f"Hermes-{slack.get('id')} 연결 기록 {slack.get('connected')}{renamed}"))
        slash, want = hermesbot.env_value("HERMES_SLACK_SLASH"), hermesbot.slash_command(slack.get("id"))
        if slash and slash != want:
            out.append(Check("warn", area, f"슬래시 명령 /{slash} 가 연결 기록(Hermes-{slack.get('id')})과 다름 — "
                                           f"/{want} 가 '앱이 반응하지 않음'으로 실패함", f"jaix hermes rename {slack.get('id')}"))
    state, missing = hermesbot.user_scope_gap()  # 내 Slack 권한(slack-access)을 받은 PC 만. 오프라인이면 조용히 넘김
    if hermesbot.scope_notice(state, missing):
        what = ("Slack 이 내 Slack 권한(사용자 토큰)을 받지 않음" if state == "invalid"
                else f"내 Slack 권한에 새 도구 범위 {len(missing)}개 없음({', '.join(missing)}) — 다시 허용해야 새 도구가 동작함")
        out.append(Check("warn", area, what, "jaix hermes slack-access 를 다시 하세요(시작 메뉴 'JAIX 슬랙 권한 갱신')"))
    if hermesbot.approval_mode() == "off":
        out.append(Check("warn", area, "위험 명령 승인이 꺼져 있음(approvals.mode: off) — 에이전트가 묻지 않고 실행함",
                         "AI센터가 켠 것이 아니면 jaix hermes approvals smart"))
    dup = hermesbot.duplicate_credentials()
    if dup:
        provider, n, model = dup
        out.append(Check("warn", "Hermes 자격", f"{provider} 자격 {n}개(같은 구독 중복) — 같은 계정이면 예전 것은 이미 "
                                               "폐기돼, Hermes 가 그것을 고르면 슬랙 봇이 실패할 수 있음",
                         f"jaix hermes login --model {model} --force (새로 로그인하면 예전 자격을 정리)"))
    if rec.get("last_error"):
        out.append(Check("warn", area, f"마지막 다시 설치에서 실패(기존 연결은 그대로): {rec['last_error']}",
                         "같은 코드를 다시 쓴 것이면 무시해도 됨 · 직접 쓰지 않은 코드가 '이미 사용됨'이면 AI센터에 알림",
                         hermesbot.detail_lines(rec.get("last_error_detail"), tail=DETAIL_TAIL)))
    return out


def check_hermes(lock):
    have = hermes.installed()
    if not have:
        return [*check_hermes_bot()] or [Check("skip", "Hermes", "고르지 않음(설치기의 '슬랙으로도 쓰기')")]
    sha = {p.name: p.sha for p in lock.plugins}
    stale = sorted(n for n, m in have.items() if m.get("plugin") in sha and m.get("sha") != sha[m["plugin"]])
    if stale:
        return [Check("fail", "Hermes 스킬", f"잠금과 다름: {', '.join(stale)}", "jaix update")]
    return [*check_hermes_bot(), Check("ok", "Hermes 스킬", f"{len(have)}개 잠금과 같음")]


def check_autoupdate():
    """로그온 자동 갱신(jaix update --quiet). 실패는 다음 로그온에 다시 하므로 주의로만 보인다."""
    area = "로그온 자동 갱신"
    if not schedule.supported():
        return [Check("skip", area, "이 OS는 지원 안 함 — 가끔 jaix update")]
    if schedule.installer_managed():
        if schedule.startup_link().is_file():
            return [Check("warn", area, f"예전 시작프로그램 바로가기({schedule.STARTUP_LINK})가 남음 — Defender 가 jaix 를 "
                                        "격리하는 원인", "jaix update (지움)")]
        return [Check("info", area, "두지 않음(서명 없는 jaix 의 자동 시작이 Defender 오탐을 부름) — Claude 플러그인은 "
                                    "Claude 가 저절로 갱신", "Codex·Hermes 도구·jaix 새 판: 가끔 시작 메뉴 'JAIX 업데이트'")]
    if not schedule.registered():
        return [Check("warn", area, "등록 안 됨 — Codex·Hermes 도구가 저절로 갱신되지 않음", "jaix setup")]
    bad = schedule.run_mode()
    if bad:
        return [Check("warn", area, f"실행 모드 문제: {bad}", "jaix setup (다시 등록)")]
    ran = schedule.last_run()
    # 0x41303 = 아직 안 돎(마지막 실행 칸에 1999-11-30 같은 자리값이 찍힌다)
    task = (" · 작업은 아직 안 돎" if ran[1] == 0x41303 else f" · 작업 마지막 실행 {ran[0]}") if ran else ""
    if ran and schedule.run_failed(ran[1]):
        return [Check("warn", area, f"작업이 실패로 끝남({ran[0]}, 결과 0x{ran[1]:X}) — 기록: {schedule.log_file()}",
                      "jaix setup (다시 등록) 뒤 다시 로그온해 보고, 그래도 같으면 이 줄을 AI센터에 보내 주세요")]
    last = schedule.last_status()
    if not last:
        return [Check("ok", area, f"등록됨 (아직 돈 적 없음){task}")]
    if last.get("ok"):
        by = " (jaix setup)" if last.get("by") == "setup" else ""
        return [Check("ok", area, f"마지막 갱신 {last.get('time')}{by}{task}")]
    why = last.get("error") or "; ".join(last.get("problems") or [])
    return [Check("warn", area, f"{last.get('time')} 실패: {why} (기록: {schedule.log_file()}){task}", "jaix update")]


def check_clis():
    """명령창의 claude·codex — 새 창에서 잡히나(고른 채널만)."""
    channels, _ = selfupdate.setup_choice()
    return [Check(st, area, msg, fix) for st, area, msg, fix in clis.doctor_rows(channels)]


def check_sac():
    """스마트 앱 컨트롤 — 켜져 있으면 서명 없는 jaix 설치기·도구가 막힌다(WinError 4551)."""
    return [Check(*row) for row in winsac.doctor_rows()]


def check_self():
    """jaix 본체(설치본) 새 판. 받는 법은 시작 메뉴 'JAIX 업데이트' 또는 jaix update --self."""
    res = selfupdate.doctor_status()
    return [Check(res[0], "jaix 본체", res[1], res[2])] if res else []


def run(lock):
    return [*check_sac(), *check_runtimes(lock), *check_runtime_copies(), *check_uv_python(), *check_mail_python(lock), *check_hwp_jar(lock), *check_rhwp(lock), *check_hancom_consent(), *check_gw(), *check_works(lock), *check_plugin_bin(lock), *check_path(), *check_claude(lock), *check_codex(lock),
            *check_hermes(lock), *check_remote_mcp(lock), *check_autoupdate(), *check_self(), *check_clis(), *check_path_tools(lock), *check_overlaps(lock), *check_load()]


def render(checks):
    lines = []
    for c in checks:
        line = f"{MARK[c.status]} {c.area}: {c.message}"
        if c.detail and c.status in ("warn", "fail"):
            line += "".join(f"\n        · {d}" for d in c.detail)
        if c.fix and c.status in ("warn", "fail"):
            line += f"\n        → {c.fix}"
        lines.append(line)
    return "\n".join(lines)


def as_dicts(checks):
    return [asdict(c) for c in checks]

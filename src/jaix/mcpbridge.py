"""stdio ↔ 원격 streamable-HTTP MCP 중계 (`jaix mcp-bridge <URL>`).

Claude 데스크톱 채팅·Cowork 는 플러그인 .mcp.json 의 로컬(stdio) 서버만 띄우고 `{"type": "http"}` 항목은 연결하지
않는다(2026-12-16 데스크톱 기록 실측). 그래서 원격 서버를 쓰는 플러그인은 `{"command": "jaix", "args":
["mcp-bridge", URL]}` 로 적고, 이 명령이 표준 입력의 JSON-RPC 한 줄을 그대로 POST 해 답을 표준 출력에 한 줄씩 쓴다.
- 답은 application/json 이든 text/event-stream(SSE)이든 받는다. SSE 는 이벤트마다 한 줄로 내보낸다.
- Mcp-Session-Id·MCP-Protocol-Version 헤더를 이어 붙인다. 알림(id 없음)은 202·빈 본문이면 쓸 것이 없다.
- 오류는 요청이면 JSON-RPC error 로 답하고, 진단은 표준 오류에만 쓴다(표준 출력은 프로토콜 전용).
- 요청마다 스레드로 보낸다 — 오래 걸리는 tools/call 하나가 뒤 요청(ping·취소 알림)을 막지 않게.
stdlib 만 쓴다(PyInstaller 로 묶는 jaix.exe).
"""
import json
import sys
import threading
import urllib.error
import urllib.request

from jaix import __version__

TIMEOUT = 300  # 도구 호출 한 번의 상한(초). 연결이 끊긴 채로 영원히 매달리지 않게
CLOSE_TIMEOUT = 5

PARSE_ERROR, INTERNAL_ERROR, SERVER_ERROR = -32700, -32603, -32000


def _err(msg_id, code, message):
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def sse_events(lines):
    """SSE 줄(bytes 이터러블) → 이벤트 data 문자열들. 빈 줄이 이벤트 끝, data 여러 줄은 \\n 으로 잇는다."""
    data = []
    for raw in lines:
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        if not line:
            if data:
                yield "\n".join(data)
            data = []
        elif line.startswith("data:"):
            data.append(line[5:][1:] if line[5:6] == " " else line[5:])
    if data:
        yield "\n".join(data)


class Bridge:
    def __init__(self, url, out=None, err=None, opener=None, timeout=TIMEOUT):
        self.url = url
        self.out = out or sys.stdout.buffer
        self.err = err or sys.stderr
        self.open = opener or urllib.request.urlopen
        self.timeout = timeout
        self.session = None
        self.protocol = None
        self.lock = threading.Lock()
        self.threads = []

    # --- 출력 ----------------------------------------------------------------------------------------------
    def emit(self, msg):
        line = json.dumps(msg, separators=(",", ":")) + "\n"  # ASCII 이스케이프 — 콘솔 코드페이지와 무관
        with self.lock:
            self.out.write(line.encode("utf-8"))
            self.out.flush()

    def diag(self, text):
        try:
            self.err.write(f"jaix mcp-bridge: {text}\n")
            self.err.flush()
        except (OSError, ValueError):
            pass

    # --- 중계 ----------------------------------------------------------------------------------------------
    def _headers(self):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "User-Agent": f"jaix/{__version__} mcp-bridge"}
        if self.session:
            h["Mcp-Session-Id"] = self.session
        if self.protocol:
            h["MCP-Protocol-Version"] = self.protocol
        return h

    def _ids(self, msg):
        """답을 기다리는 요청 id 들(배치면 여럿). 알림·답(result/error)은 빼고."""
        items = msg if isinstance(msg, list) else [msg]
        return [m.get("id") for m in items if isinstance(m, dict) and "method" in m and m.get("id") is not None]

    def _note(self, msg):
        """initialize 답에서 협상된 프로토콜 판을 기억한다(이후 요청의 MCP-Protocol-Version)."""
        for m in msg if isinstance(msg, list) else [msg]:
            if isinstance(m, dict) and isinstance(m.get("result"), dict):
                ver = m["result"].get("protocolVersion")
                if isinstance(ver, str) and "serverInfo" in m["result"]:
                    self.protocol = ver

    def _relay(self, text):
        """서버 본문의 JSON 한 덩이를 표준 출력으로. 깨진 것은 버리고 진단만."""
        if not text.strip():
            return False
        try:
            msg = json.loads(text)
        except ValueError:
            self.diag(f"서버 답을 JSON 으로 읽지 못함: {text[:120]!r}")
            return False
        self._note(msg)
        self.emit(msg)
        return True

    def send(self, msg):
        ids = self._ids(msg)
        body = json.dumps(msg, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.url, data=body, headers=self._headers(), method="POST")
        got = False
        try:
            with self.open(req, timeout=self.timeout) as r:
                sid = r.headers.get("Mcp-Session-Id")
                if sid:
                    self.session = sid
                ctype = (r.headers.get("Content-Type") or "").lower()
                if "text/event-stream" in ctype:
                    for data in sse_events(r):
                        got = self._relay(data) or got
                else:
                    got = self._relay(r.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            text = ""
            try:
                text = e.read().decode("utf-8", errors="replace")
            except (OSError, ValueError):
                pass
            if e.code == 404 and self.session:
                self.diag("서버가 세션을 잊음(HTTP 404) — 클라이언트가 다시 initialize 해야 함")
                self.session = None
            try:  # JSON-RPC 오류 본문을 실어 보낸 서버면 그대로 넘긴다
                parsed = json.loads(text)
                if isinstance(parsed, (dict, list)) and ids:
                    self._note(parsed)
                    self.emit(parsed)
                    return
            except ValueError:
                pass
            self._fail(ids, f"원격 MCP HTTP {e.code}")
            return
        except urllib.error.URLError as e:
            self._fail(ids, f"원격 MCP 접속 못 함({getattr(e, 'reason', e)})")
            return
        except (OSError, ValueError) as e:
            self._fail(ids, f"원격 MCP 통신 오류({type(e).__name__}: {e})")
            return
        if ids and not got:
            self._fail(ids, "원격 MCP 가 빈 답을 보냄")

    def _fail(self, ids, message):
        self.diag(message)
        for i in ids:  # 알림이면 ids 가 비어 진단만 남는다
            self.emit(_err(i, SERVER_ERROR, message))

    def _safe_send(self, msg):
        try:
            self.send(msg)
        except Exception as e:  # noqa: BLE001 — 스레드에서 죽으면 클라이언트가 답을 영영 못 받는다
            self._fail(self._ids(msg), f"중계 오류({type(e).__name__}: {e})")

    def handle_line(self, line):
        text = line.decode("utf-8", errors="replace").strip() if isinstance(line, bytes) else line.strip()
        if not text:
            return None
        try:
            msg = json.loads(text)
        except ValueError:
            self.diag(f"표준 입력 줄을 JSON 으로 읽지 못함: {text[:120]!r}")
            self.emit(_err(None, PARSE_ERROR, "Parse error"))
            return None
        initialize = isinstance(msg, dict) and msg.get("method") == "initialize"
        if initialize or not self._ids(msg):
            # initialize 는 세션 id 를 받아야 다음 요청이 붙으므로 기다린다. 알림·답도 순서를 지키게 바로 보낸다
            self._safe_send(msg)
            return None
        t = threading.Thread(target=self._safe_send, args=(msg,), daemon=True)
        t.start()
        self.threads.append(t)
        return t

    def close(self):
        """입력이 닫히면 남은 요청을 기다리고, 세션이 있으면 DELETE 로 끝낸다(실패해도 그만)."""
        for t in self.threads:
            t.join(self.timeout)
        if not self.session:
            return
        req = urllib.request.Request(self.url, headers=self._headers(), method="DELETE")
        try:
            with self.open(req, timeout=CLOSE_TIMEOUT):
                pass
        except (urllib.error.URLError, OSError, ValueError):
            pass

    def run(self, stdin=None):
        stdin = stdin or sys.stdin.buffer
        for line in iter(stdin.readline, b""):
            self.handle_line(line)
            self.threads = [t for t in self.threads if t.is_alive()]
        self.close()
        return 0


def main(url):
    if not url.startswith(("https://", "http://")):
        sys.stderr.write("jaix mcp-bridge: 주소는 https:// (시험용 http://) 로 시작해야 함\n")
        return 2
    try:
        return Bridge(url).run()
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 0

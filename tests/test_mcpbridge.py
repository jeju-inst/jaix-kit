"""jaix mcp-bridge: stdio ↔ 원격 streamable-HTTP MCP 중계. 가짜 HTTP MCP 서버(json 답·SSE 답)로 왕복을 본다."""
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from jaix import cli, mcpbridge, remotemcp

TOOLS = [{"name": "search_people", "inputSchema": {"type": "object"}},
         {"name": "get_schedule", "inputSchema": {"type": "object"}}]


def _server(mode):
    """mode: "json" 또는 "sse". 받은 요청(메서드, 헤더)을 seen 에 남긴다."""
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_DELETE(self):
            seen.append(("DELETE", {k.lower(): v for k, v in self.headers.items()}))
            self.send_response(200)
            self.end_headers()

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((body.get("method"), {k.lower(): v for k, v in self.headers.items()}))
            method, mid = body.get("method"), body.get("id")
            if mid is None:  # 알림
                self.send_response(202)
                self.end_headers()
                return
            if method != "initialize" and self.headers.get("Mcp-Session-Id") != "sid-1":
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"jsonrpc": "2.0", "id": mid,
                                             "error": {"code": -32600, "message": "no session"}}).encode())
                return
            if method == "initialize":
                result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                          "serverInfo": {"name": "fake", "version": "1"}}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = {"content": [{"type": "text", "text": f"안녕 {body['params']['arguments']['q']}"}]}
            elif method == "half":  # SSE 로 진행 알림만 보내고 답 없이 닫음
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                note = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {"progress": 1}}
                self.wfile.write(f"data: {json.dumps(note)}\n\n".encode())
                return
            elif method == "proxy503":  # 프록시가 JSON-RPC 아닌 JSON 본문으로 막음
                self.send_response(503)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"detail": "Service unavailable"}')
                return
            elif method == "boom":
                self.send_response(500)
                self.end_headers()
                return
            else:
                result = {}
            msg = {"jsonrpc": "2.0", "id": mid, "result": result}
            self.send_response(200)
            if method == "initialize":
                self.send_header("Mcp-Session-Id", "sid-1")
            if mode == "sse":
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                if method == "tools/call":  # 진행 알림이 먼저 오고 답이 뒤에(여러 줄 data)
                    note = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {"progress": 1}}
                    self.wfile.write(f"event: message\ndata: {json.dumps(note)}\n\n".encode())
                text = json.dumps(msg, ensure_ascii=False, indent=1)
                self.wfile.write(("".join(f"data: {ln}\n" for ln in text.splitlines()) + "\n").encode("utf-8"))
            else:
                data = json.dumps(msg, ensure_ascii=False).encode("utf-8")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


def _lines(*msgs):
    return io.BytesIO(b"".join(json.dumps(m, ensure_ascii=False).encode("utf-8") + b"\n" for m in msgs))


INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}
INITED = {"jsonrpc": "2.0", "method": "notifications/initialized"}
LIST = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
CALL = {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "search_people", "arguments": {"q": "김"}}}


@pytest.mark.parametrize("mode", ["json", "sse"])
def test_bridge_roundtrip(mode):
    srv, seen = _server(mode)
    out, err = io.BytesIO(), io.StringIO()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/mcp"
        assert mcpbridge.Bridge(url, out=out, err=err).run(_lines(INIT, INITED, LIST, CALL)) == 0
    finally:
        srv.shutdown()
    got = [json.loads(ln) for ln in out.getvalue().decode("utf-8").splitlines()]
    by_id = {m.get("id"): m for m in got if "id" in m}
    assert by_id[1]["result"]["serverInfo"]["name"] == "fake"
    assert [t["name"] for t in by_id[2]["result"]["tools"]] == ["search_people", "get_schedule"]
    assert by_id[3]["result"]["content"][0]["text"] == "안녕 김"
    assert all(ln.isascii() for ln in out.getvalue().decode("utf-8").splitlines())  # 한 줄·ASCII 이스케이프
    if mode == "sse":
        assert any(m.get("method") == "notifications/progress" for m in got)
    methods = [m for m, _ in seen]
    assert methods[:2] == ["initialize", "notifications/initialized"] and methods[-1] == "DELETE"
    after = [h for m, h in seen if m != "initialize"]
    assert all(h.get("mcp-session-id") == "sid-1" and h.get("mcp-protocol-version") == "2025-06-18" for h in after)
    assert err.getvalue() == ""


def test_bridge_errors_become_jsonrpc_errors():
    srv, _ = _server("json")
    out, err = io.BytesIO(), io.StringIO()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/mcp"
        b = mcpbridge.Bridge(url, out=out, err=err)
        b.run(_lines(INIT, {"jsonrpc": "2.0", "id": 9, "method": "boom"}, {"jsonrpc": "2.0", "id": 10, "method": "half"},
                     {"jsonrpc": "2.0", "id": 11, "method": "proxy503"}))
        b2 = mcpbridge.Bridge(url, out=out, err=err)
        b2.run(io.BytesIO(b"not json\n" + json.dumps(LIST).encode() + b"\n"))  # 세션 없이: 서버의 JSON-RPC 오류를 넘김
    finally:
        srv.shutdown()
    got = [json.loads(ln) for ln in out.getvalue().decode().splitlines()]
    by_id = {m.get("id"): m for m in got if "method" not in m}
    assert by_id[9]["error"]["code"] == mcpbridge.SERVER_ERROR and "HTTP 500" in by_id[9]["error"]["message"]
    assert "답 없이" in by_id[10]["error"]["message"]                     # 진행 알림만 오고 끝나도 답한다
    assert "HTTP 503" in by_id[11]["error"]["message"]                   # JSON-RPC 아닌 오류 본문은 넘기지 않음
    assert not any("detail" in m for m in got)
    assert by_id[None]["error"]["code"] == mcpbridge.PARSE_ERROR
    assert by_id[2]["error"]["message"] == "no session"
    assert "HTTP 500" in err.getvalue()


def test_bridge_unreachable_answers_requests_only():
    out, err = io.BytesIO(), io.StringIO()
    mcpbridge.Bridge("http://127.0.0.1:9/mcp", out=out, err=err, timeout=3).run(_lines(INITED, LIST))
    got = [json.loads(ln) for ln in out.getvalue().decode().splitlines()]
    assert [m["id"] for m in got] == [2] and "접속 못 함" in got[0]["error"]["message"]  # 알림엔 답하지 않음
    assert "접속 못 함" in err.getvalue()


def test_sse_events_multiline_and_crlf():
    raw = [b"event: message\r\n", b"data: {\"a\":\r\n", b"data: 1}\r\n", b"\r\n", b": ping\n", b"data:{}\n"]
    assert list(mcpbridge.sse_events(raw)) == ['{"a":\n1}', "{}"]


def test_cli_parses_mcp_bridge(monkeypatch):
    got = []
    monkeypatch.setattr(mcpbridge, "main", lambda url: got.append(url) or 0)
    assert cli.main(["mcp-bridge", "https://cal.example.org/mcp"]) == 0
    assert got == ["https://cal.example.org/mcp"]


def test_bridge_url_and_servers_in():
    url = "https://cal.example.org/mcp"
    assert remotemcp.bridge_url({"command": "jaix", "args": ["mcp-bridge", url]}) == url
    assert remotemcp.bridge_url({"command": r"C:\x\jaix.exe", "args": ["mcp-bridge", url]}) == url
    assert remotemcp.bridge_url({"command": "jaix", "args": ["mcp-bridge", "http://plain/mcp"]}) is None
    assert remotemcp.bridge_url({"command": "uvx", "args": ["mcp-bridge", url]}) is None
    assert remotemcp.bridge_url({"command": "jaix", "args": ["doctor"]}) is None
    cfg = {"mcpServers": {"cal": {"command": "jaix", "args": ["mcp-bridge", url]},
                          "rio": {"command": "uvx", "args": ["korea-rio-mcp"]}}}
    assert remotemcp.servers_in(cfg) == {"cal": {"url": url}}


def test_ji_calendar_uses_bridge():
    cfg = json.loads((Path(__file__).resolve().parents[1] / "plugins" / "ji-calendar" / ".mcp.json")
                     .read_text(encoding="utf-8"))
    spec = cfg["mcpServers"]["ji-calendar"]
    assert spec["command"] == "jaix" and spec["args"][0] == "mcp-bridge"

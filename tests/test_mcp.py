import asyncio
import json
import os
import subprocess
import sys

import pytest

pytest.importorskip("mcp")

from openline import mcp_server  # noqa: E402


def tools_of(server):
    return {t.name: t for t in asyncio.run(server.list_tools())}


def test_tool_schemas():
    tools = tools_of(mcp_server.build_server())
    assert set(tools) == {"check_number", "check_numbers", "data_info"}
    schema = lambda t: getattr(t, "input_schema", None) or t.inputSchema      # mcp 2.x / 1.x
    one = schema(tools["check_number"])
    assert one["required"] == ["number"]
    assert one["properties"]["number"]["type"] == "string"
    assert one["properties"]["default_region"]["default"] == "US"
    many = schema(tools["check_numbers"])
    assert many["required"] == ["numbers"]
    assert many["properties"]["numbers"] == {"items": {"type": "string"}, "title": "Numbers", "type": "array"}
    assert schema(tools["data_info"]).get("required", []) == []
    for t in tools.values():
        assert t.description and len(t.description) > 40


def test_instructions_say_the_limits():
    text = mcp_server._INSTRUCTIONS
    for must in ("FIRST", "ported", "unknown", "never", "not legal advice", "own Twilio key"):
        assert must in text


def test_exact_mode_is_off_without_opt_in(monkeypatch):
    monkeypatch.delenv("OPENLINE_EXACT", raising=False)
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "t")
    assert mcp_server._exact_lookup() is None            # a key alone must not turn on paid lookups
    monkeypatch.setenv("OPENLINE_EXACT", "1")
    assert mcp_server._exact_lookup() is not None
    monkeypatch.delenv("TWILIO_AUTH_TOKEN")
    assert mcp_server._exact_lookup() is None


def rpc(messages, timeout=60):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.pop("OPENLINE_EXACT", None)
    p = subprocess.Popen([sys.executable, "-m", "openline.cli", "mcp"], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    out = {}
    try:
        for m in messages:
            p.stdin.write((json.dumps(m) + "\n").encode())
            p.stdin.flush()
            if "id" in m:
                while True:
                    line = p.stdout.readline()
                    assert line, p.stderr.read().decode(errors="replace")[-500:]
                    msg = json.loads(line)
                    if msg.get("id") == m["id"]:
                        out[m["id"]] = msg
                        break
    finally:
        p.kill()
    return out


def payload(reply):
    res = reply["result"]
    sc = res.get("structuredContent")
    if sc:
        return sc.get("result", sc) if isinstance(sc.get("result"), dict) else sc
    return json.loads(res["content"][0]["text"])


def test_stdio_session_end_to_end():
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    call = lambda i, name, args: {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}
    r = rpc([init, {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
             call(3, "check_number", {"number": "+44 7911 123456"}),
             call(4, "check_numbers", {"numbers": ["020 7946 0958", "banana", "020 7946 0958"], "default_region": "GB"}),
             call(5, "data_info", {}),
             call(6, "check_numbers", {"numbers": ["1"] * 1001})])
    assert "ported" in r[1]["result"]["instructions"]
    assert {t["name"] for t in r[2]["result"]["tools"]} == {"check_number", "check_numbers", "data_info"}
    one = payload(r[3])
    assert (one["type"], one["e164"], one["source"]) == ("mobile", "+447911123456", "libphonenumber")
    many = payload(r[4])
    assert many["summary"] == {"landline": 2, "invalid": 1} and len(many["results"]) == 3
    info = payload(r[5])
    assert info["exact_mode"] is False and info["prefixes"] > 0
    assert r[6]["result"].get("isError") is True


def test_huge_input_is_not_echoed_back():
    server = mcp_server.build_server()
    out = asyncio.run(server.call_tool("check_number", {"number": "9" * 500_000}))
    assert len(json.dumps(out, default=str)) < 5_000


def test_stdio_rejects_an_unknown_region():
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}}
    r = rpc([init, {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
              "params": {"name": "check_number", "arguments": {"number": "07400 123456", "default_region": "zz"}}},
             {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
              "params": {"name": "check_number", "arguments": {"number": "07400 123456", "default_region": "UK"}}}])
    assert r[2]["result"].get("isError") is True
    assert "two-letter" in json.dumps(r[2]["result"])
    assert payload(r[3])["type"] == "mobile"

"""`openline selftest`: end-to-end check of everything an agent touches, in whatever sandbox
this runs in (number checks, the bundled block table, CSV, MCP over stdio).

Offline: it never opens a network connection. Exit 1 on any failure.
"""

from __future__ import annotations

import csv
import json
import os
import platform
import subprocess
import sys
import tempfile
import time

FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{('  (' + detail + ')') if detail else ''}", flush=True)
    if not ok:
        FAILS.append(name)


def run_cli(*args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, "-m", "openline.cli", *args], capture_output=True, timeout=timeout, env=env)


def mcp_session(messages: list[dict], timeout: float = 60) -> list[dict]:
    """Talk to `openline mcp` over stdio with raw JSON-RPC, exactly like an agent host does."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.pop("OPENLINE_EXACT", None)
    p = subprocess.Popen([sys.executable, "-m", "openline.cli", "mcp"], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    replies = []
    try:
        for m in messages:
            p.stdin.write((json.dumps(m) + "\n").encode())
            p.stdin.flush()
            if "id" not in m:
                continue
            deadline = time.time() + timeout
            while time.time() < deadline:
                line = p.stdout.readline()
                if not line:
                    break
                msg = json.loads(line)
                if msg.get("id") == m["id"]:
                    replies.append(msg)
                    break
    finally:
        p.kill()
    return replies


def tool_result(reply: dict) -> dict:
    res = reply["result"]
    if res.get("structuredContent"):
        sc = res["structuredContent"]
        return sc.get("result", sc) if isinstance(sc.get("result"), dict) else sc
    return json.loads(res["content"][0]["text"])


def main() -> int:
    from . import __version__
    from .nanp import default_table

    info = default_table().info()
    print(f"environment: {platform.system()} {platform.machine()} · Python {platform.python_version()} · "
          f"openline {__version__} · block table built {info['built']} ({info['prefixes']:,} prefixes)", flush=True)

    print("number checks (offline):", flush=True)
    t = time.time()
    r = run_cli("check", "--json", "+44 7911 123456", "+44 20 7946 0958", "+1 800 555 0199",
                "+1 900 555 0199", "(202) 456-1111", "+1 212 555 01", "banana", "1.21E+10")
    took = time.time() - t
    try:
        res = json.loads(r.stdout)
    except ValueError:
        check("check returns JSON", False, r.stderr.decode(errors="replace")[-300:])
        return 1
    by = {x["input"]: x for x in res}
    check("UK mobile range", by["+44 7911 123456"]["type"] == "mobile")
    check("UK landline range", by["+44 20 7946 0958"]["type"] == "landline")
    check("toll-free", by["+1 800 555 0199"]["type"] == "toll_free")
    check("premium", by["+1 900 555 0199"]["type"] == "premium")
    wh = by["(202) 456-1111"]
    check("US number answered from the block table", wh["source"] == "nanp_block" and wh["e164"] == "+12024561111"
          and wh["type"] == "landline",
          f"{wh['type']} / {wh['reason']}")
    check("US answer is never called certain", wh["confidence"] < 1)
    check("too-short number is invalid", by["+1 212 555 01"]["type"] == "invalid")
    check("garbage is invalid, not a crash", by["banana"]["type"] == "invalid")
    check("Excel-mangled number is refused, not guessed", by["1.21E+10"]["reason"] == "excel_scientific_notation_lost_digits")
    check("exit code 1 when any number is invalid", r.returncode == 1, str(r.returncode))
    check("8 checks finish fast", took < 30, f"{took:.1f}s")

    print("block table:", flush=True)
    check("table is full size", info["prefixes"] > 100_000, f"{info['prefixes']:,}")
    check("table says where it came from", bool(info["source"]) and bool(info["built"]))

    print("csv:", flush=True)
    with tempfile.TemporaryDirectory() as d:
        src, out = os.path.join(d, "leads.csv"), os.path.join(d, "out")
        with open(src, "w", newline="", encoding="utf-8") as fh:
            fh.write("name,phone\nAnn,+44 7911 123456\nBob,+44 20 7946 0958\nCat,not a number\nDan,\n")
        r = run_cli("csv", src, "-o", out, "--json")
        rows = list(csv.DictReader(open(os.path.join(out, "checked.csv"), encoding="utf-8"))) if r.returncode == 0 else []
        check("csv round trip keeps every row and column", len(rows) == 4 and rows[0].get("name") == "Ann"
              and rows[0].get("phone_type") == "mobile", r.stderr.decode(errors="replace")[-200:] if r.returncode else "")
        def count(name):
            path = os.path.join(out, name)
            return len(list(csv.DictReader(open(path, encoding="utf-8")))) if os.path.exists(path) else -1
        got = (count("mobile.csv"), count("landline.csv"), count("invalid.csv"), count("other.csv"))
        check("csv split files", got == (1, 1, 2, 0), str(got))
        check("original file untouched", open(src, encoding="utf-8").read().startswith("name,phone\nAnn,+44 7911 123456"))

    print("MCP over stdio (how agents connect):", flush=True)
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "selftest", "version": "1"}}}
    msgs = [init, {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "check_number", "arguments": {"number": "+44 7911 123456"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "check_numbers", "arguments": {"numbers": ["020 7946 0958", "banana"], "default_region": "GB"}}}]
    try:
        replies = {m["id"]: m for m in mcp_session(msgs)}
        tools = {x["name"] for x in replies[2]["result"]["tools"]}
        check("MCP tools listed", tools == {"check_number", "check_numbers", "data_info"}, ",".join(sorted(tools)))
        check("MCP check_number works", tool_result(replies[3])["type"] == "mobile")
        many = tool_result(replies[4])
        check("MCP check_numbers works", many["summary"] == {"landline": 1, "invalid": 1}, json.dumps(many["summary"]))
    except Exception as exc:  # report, don't crash
        check("MCP session", False, f"{type(exc).__name__}: {exc}")

    print(f"\n{'ALL PASSED' if not FAILS else str(len(FAILS)) + ' FAILED: ' + ', '.join(FAILS)}", flush=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())

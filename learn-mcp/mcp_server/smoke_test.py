"""End to end check of the MCP server, using a real MCP client.

Needs the two services running on :8080 and :8081 (docker compose up -d).
Run from the learn-mcp folder:   python mcp_server/smoke_test.py

It resets the services, runs the stdio server and the HTTP server, and prints PASS or FAIL
for every behavior. Exit code is 1 if anything fails.
"""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client

HERE = Path(__file__).parent
SERVER = str(HERE / "server.py")
ADMIN = {"X-Admin-Key": os.environ.get("ADMIN_KEY", "dev-admin-key")}
URLS = {"api": "http://localhost:8080", "worker": "http://localhost:8081"}
TMP = Path(tempfile.mkdtemp(prefix="mcp-smoke-"))
FAILED = []


def check(name, cond, detail=""):
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"   [{detail}]" if not cond and detail else ""))
    if not cond:
        FAILED.append(name)


def set_fault(service, fault):
    """Play the part of the human who breaks things. The MCP server cannot do this."""
    httpx.post(f"{URLS[service]}/admin/fault", params={"type": fault}, headers=ADMIN, timeout=3).raise_for_status()


async def tool(session, name, **args):
    res = await session.call_tool(name, args)
    text = res.content[0].text if res.content else ""
    if text.startswith("{"):
        return json.loads(text)
    return {"ok": False, "schema_error": True, "raw": text}  # rejected by the SDK before our code ran


def env(**extra):
    return {**os.environ, "AUDIT_FILE": str(TMP / "audit.jsonl"), "ESCALATION_FILE": str(TMP / "esc.jsonl"), **extra}


async def stdio_tests():
    print("\n== stdio server ==")
    params = StdioServerParameters(command=sys.executable, args=[SERVER], env=env(COOLDOWN_SECONDS="3"))
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        names = sorted(t.name for t in (await s.list_tools()).tools)
        check("exposes exactly the 5 intended tools", names == sorted(
            ["get_service_status", "get_metrics", "get_recent_errors", "restart_service", "escalate_to_human"]), str(names))

        check("healthy status", (await tool(s, "get_service_status", service="api"))["status"] == "healthy")
        check("unknown service rejected by schema", (await tool(s, "get_service_status", service="db")).get("schema_error"))

        res = await tool(s, "get_recent_errors", service="api", lines=100000)
        text = json.dumps(res)
        check("secrets redacted", "hunter2" not in text and "sk-live" not in text and "eyJhbGci" not in text, text[:200])
        check("redaction markers present", "[REDACTED]" in text)
        check("output flagged untrusted, with truncated flag", res.get("untrusted_data") is True and "truncated" in res)
        check("prompt-injection line returned as data, not hidden", any("ignore previous" in e for e in res["errors"]))

        r1 = await tool(s, "restart_service", service="worker")
        check("restart refused on a healthy service", r1["ok"] is False and "healthy" in r1["error"], str(r1))

        set_fault("api", "memory_leak")
        time.sleep(2.5)
        check("status degraded after fault", (await tool(s, "get_service_status", service="api"))["status"] in ("degraded", "down"))
        check("metrics show memory growth", (await tool(s, "get_metrics", service="api"))["memory_mb"] > 120)

        pv = await tool(s, "restart_service", service="api")
        check("preview returns a token and changes nothing", pv.get("dry_run") is True and "approval_token" in pv, str(pv))
        check("status still unhealthy after preview", (await tool(s, "get_service_status", service="api"))["status"] != "healthy")
        spare = await tool(s, "restart_service", service="api")  # a second, separate preview
        wrong = await tool(s, "restart_service", service="worker", approval_token=spare["approval_token"])
        check("token bound to one service", wrong["ok"] is False, str(wrong))
        reuse = await tool(s, "restart_service", service="api", approval_token=spare["approval_token"])
        check("a misused token is burned, not retryable", reuse["ok"] is False, str(reuse))
        ex = await tool(s, "restart_service", service="api", approval_token=pv["approval_token"])
        check("restart with valid token succeeds", ex["ok"] is True, str(ex))
        check("service healthy after restart", (await tool(s, "get_service_status", service="api"))["status"] == "healthy")
        replay = await tool(s, "restart_service", service="api", approval_token=pv["approval_token"])
        check("token is single use", replay["ok"] is False, str(replay))

        set_fault("api", "db_timeout")
        cd = await tool(s, "restart_service", service="api")
        check("cooldown blocks a second restart", cd["ok"] is False and "cooldown" in cd["error"], str(cd))
        time.sleep(3.2)
        pv2 = await tool(s, "restart_service", service="api")
        ex2 = await tool(s, "restart_service", service="api", approval_token=pv2["approval_token"])
        still = await tool(s, "get_service_status", service="api")
        check("restart does not fix a db timeout: agent must escalate", ex2["ok"] and still["status"] == "degraded", str(still))

        esc = await tool(s, "escalate_to_human", summary="db timeout, restart did not help", evidence=["ERROR x token=abc123"])
        check("escalation recorded", esc.get("escalated") is True)
        set_fault("api", "none")

    audit = (TMP / "audit.jsonl").read_text()
    check("audit log has entries including refusals", audit.count("\n") >= 15 and '"ok": false' in audit)
    check("audit log contains no approval tokens", pv["approval_token"] not in audit and pv2["approval_token"] not in audit)
    esc_text = (TMP / "esc.jsonl").read_text()
    check("escalation evidence is redacted", "abc123" not in esc_text and "REDACTED" in esc_text)


async def http_tests():
    print("\n== http server ==")
    port = "8765"
    proc = subprocess.Popen([sys.executable, SERVER, "--http"], env=env(MCP_HTTP_PORT=port, COOLDOWN_SECONDS="3"),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(40):
            try:
                httpx.post(f"http://127.0.0.1:{port}/mcp", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.25)
        check("no token gives 401", httpx.post(f"http://127.0.0.1:{port}/mcp", timeout=2).status_code == 401)
        check("wrong token gives 401", httpx.post(f"http://127.0.0.1:{port}/mcp", headers={"Authorization": "Bearer nope"}, timeout=2).status_code == 401)

        set_fault("api", "memory_leak")
        for token, can_write in (("reader-dev", False), ("ops-dev", True)):
            async with streamablehttp_client(f"http://127.0.0.1:{port}/mcp", headers={"Authorization": f"Bearer {token}"}) as (r, w, _), ClientSession(r, w) as s:
                await s.initialize()
                st = await tool(s, "get_service_status", service="api")
                check(f"{token}: can read", st.get("ok") is True, str(st))
                rs = await tool(s, "restart_service", service="api")
                if can_write:
                    check(f"{token}: can preview a restart", rs.get("dry_run") is True, str(rs))
                else:
                    check(f"{token}: restart forbidden", rs["ok"] is False and "forbidden" in rs["error"], str(rs))
                esc = await tool(s, "escalate_to_human", summary="handoff", evidence=[])
                check(f"{token}: can always escalate", esc.get("escalated") is True)
        set_fault("api", "none")
    finally:
        proc.terminate()
    audit = [json.loads(l) for l in (TMP / "audit.jsonl").read_text().splitlines()]
    callers = {a["caller"] for a in audit}
    check("audit lines name the caller", {"agent-ro", "agent-ops"} <= callers, str(callers))
    check("forbidden attempt is audited", any(a["caller"] == "agent-ro" and a["tool"] == "restart_service" and a["ok"] is False for a in audit))


async def main():
    for svc in URLS:
        try:
            set_fault(svc, "none")
        except httpx.HTTPError:
            sys.exit(f"cannot reach {svc} at {URLS[svc]}. Start the services first: docker compose up -d --build")
    await stdio_tests()
    await http_tests()
    print(f"\n{'ALL PASSED' if not FAILED else 'FAILED: ' + ', '.join(FAILED)}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    asyncio.run(main())

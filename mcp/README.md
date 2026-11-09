# MCP server for infrastructure incidents

Code for the blog post "How to Build an MCP Server That an AI Agent Can Use Safely". Read `BLOG.md`.

| File | What it is |
|---|---|
| `mock_service.py` | Fake service with /health, /logs, /restart |
| `stages/stage1_hello.py` | First tools |
| `stages/stage2_http_calls.py` | Calling a real service, timeouts, allowlist |
| `stages/stage3_safety.py` | Redaction, caps, truncation flag, audit log |
| `stages/stage4_write_tools.py` | Write tool with preview, approval token, cooldown, escalation |
| `server.py` | Final version: bearer auth, scopes, stdio and HTTP |
| `smoke_test.py` | End to end checks using a real MCP client |

## Run

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
python mock_service.py                 # terminal A
mcp dev server.py                      # terminal B (inspector, stdio)
python server.py --http                # or serve over HTTP with auth
```

Pinned to `mcp<2`. Version 2 renamed `FastMCP`.

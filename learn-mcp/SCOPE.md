# Scope: an MCP tool layer for incident response

This is the design decision document. Write your own version of this in the first 10 minutes of the interview.

## Who is the caller

An AI agent. Assume it is fallible (wrong diagnosis), manipulable (prompt injection through logs) and fast (it can loop). A human is the approver for anything that changes production.

## Worst things the agent could do

| Worst case | Why it matters |
|---|---|
| Restart a healthy service | Self-inflicted outage |
| Restart in a loop | A failing restart hides the real problem and extends downtime |
| Leak secrets from logs into the model context | Credentials end up in transcripts |
| Obey an instruction hidden in a log line | Attacker controls the agent through data |
| Reach beyond the intended services | Blast radius grows |

## Tiers

**Tier 1: read-only, on by default**

| Tool | Notes |
|---|---|
| `get_service_status` | health only |
| `get_metrics` | four numbers |
| `get_recent_errors` | ERROR/WARN lines only, max 200 scanned, redacted, flagged untrusted |

**Tier 2: gated write**

| Tool | Gates |
|---|---|
| `restart_service` | service must be unhealthy, dry-run preview first, single-use token bound to one service (2 minute expiry), 5 minute cooldown, write scope required |

**Tier 3: never exposed**

Shell or exec, docker socket, delete, config edits, scaling, fault injection (`/admin/fault`), reading arbitrary files or URLs.

**Escape hatch: `escalate_to_human`.** Open to every credential. Records a handoff and does nothing else. Not acting is a valid, good outcome.

## Blast radius

The MCP server only knows two services by name (an allowlist in the type). It holds one credential (`SERVICE_ADMIN_KEY`) that can call `/restart` and nothing else it exposes. It has no docker socket and no shell. The worst a fully compromised agent can do with a write credential is restart an already unhealthy service once per cooldown, after approval.

## Auth

- **stdio:** the OS user who launched the process is the identity. No network exposure.
- **HTTP:** bearer token on every request, constant-time compare, two credentials: `reader` (read scope) and `ops` (read and write). Scopes are enforced in code by a decorator. The caller name is written to every audit line.

## Approval

The preview token is friction, not authentication: an agent can fetch its own token. The real approval gate is the client (Cursor and Claude Code ask before running a write tool). In production add an out-of-band approval, for example a Slack button, tied to a human identity.

## Prompt-injection stance

Logs are hostile input. Defenses, strongest first:
1. Blast radius: a read-only token cannot restart anything, whatever a log says.
2. Code gates: unhealthy precondition, cooldown, approval. These hold even if the model is fooled.
3. Labels: `untrusted_data: true` and docstring warnings. A hint to the model, not a guarantee.

## Known limitations (say these out loud)

- Redaction is regex, best-effort. Real fix: do not log secrets.
- Tokens and cooldowns live in memory and reset on restart. Production: Redis or the service itself.
- Static tokens. Production: OAuth or short-lived signed credentials, one identity per agent, a secrets manager.
- No rate limit per caller. No TLS (localhost only).
- No evals yet for tool selection accuracy.

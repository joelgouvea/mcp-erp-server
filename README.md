# mcp-erp-server

[![CI](https://github.com/joelgouvea/mcp-erp-server/actions/workflows/ci.yml/badge.svg)](https://github.com/joelgouvea/mcp-erp-server/actions/workflows/ci.yml)

An [MCP](https://modelcontextprotocol.io) server that lets an AI agent work on ERP orders **without
trusting the model**: the server decides who is calling, what they may see, which changes are valid,
and keeps a record of every one.

All companies, users and orders are synthetic.

## The problem

Giving an agent write access to business data is easy to demo and hard to do safely. Models pick the
wrong record, retry after timeouts, act on stale reads and can be talked into things by the text they
process. This project puts the guarantees in the server instead of the prompt.

| Risk | What the server does |
| --- | --- |
| The model claims to be someone else | Identity comes from the process environment or HTTP header, never from tool arguments |
| Reading another tenant's data | Every query is scoped by company; a foreign order looks exactly like a missing one |
| A read-only user changes data | Role check before any write |
| Invalid state changes | Explicit state machine |
| Acting on a stale read | `expected_version` (optimistic concurrency) plus a row lock |
| A retry applies the change twice | `request_id` is an idempotency key; a replay returns the original event |
| "Who changed this?" | The status change and its audit event are written in one transaction |

## Architecture

```
AI agent ──MCP (stdio)──► mcp_server.py ─┐
                                         ├─► service.py (rules) ──► PostgreSQL
HTTP client ──REST──────► api.py ────────┘
```

Both entry points are thin: every rule lives in `src/erp_mcp/service.py`.

## Tools

| Tool | Writes | Description |
| --- | --- | --- |
| `get_order` | no | Customer, status and version |
| `list_allowed_transitions` | no | Statuses the order can move to now |
| `get_order_history` | no | Actor, change, reason and timestamp |
| `update_order_status` | yes | Needs `expected_version` and `request_id`; operator role |

```
draft ─► confirmed ─► picking ─► shipped ─► delivered
  └──────────┴───────────┴─► cancelled
```

## Quick start

Requires Python 3.11+ and Docker.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
docker compose up -d --wait db
python examples/demo_client.py
```

The demo uses a real MCP client, needs no LLM or API key, and shows:

1. A viewer reads order 1042.
2. The viewer's attempt to change it is refused.
3. An operator lists the valid transitions and changes the status.
4. The same request is sent again and is recognised as a replay.
5. The history holds exactly one event.

## Use it from an MCP client

Seed the database once:

```bash
DATABASE_URL=postgresql://erp:local-demo-only@127.0.0.1:54329/erp mcp-erp-seed
```

Then add the server to your client configuration (Claude Desktop format), using the absolute path to
the virtualenv:

```json
{
  "mcpServers": {
    "erp-orders": {
      "command": "/absolute/path/to/mcp-erp-server/.venv/bin/mcp-erp-server",
      "env": {
        "DATABASE_URL": "postgresql://erp:local-demo-only@127.0.0.1:54329/erp",
        "ERP_TOKEN": "demo-acme-operator"
      }
    }
  }
}
```

Try: *"Move order 1042 to picking, then show me its history."*

| Demo token | Company | Role |
| --- | --- | --- |
| `demo-acme-viewer` | Acme | viewer |
| `demo-acme-operator` | Acme | operator |
| `demo-globex-operator` | Globex | operator |

## REST API

```bash
docker compose --profile api up -d --build --wait
curl -H 'Authorization: Bearer demo-acme-viewer' http://127.0.0.1:8000/orders/1042
```

Interactive docs: <http://127.0.0.1:8000/docs>.

## Tests

```bash
pytest
ruff check .
```

Tests run against a real PostgreSQL, each in its own temporary schema, and go through the public
interfaces (MCP client, HTTP, stdio). They cover tenant isolation, permissions, unknown orders,
invalid transitions, stale versions, replays and concurrent writers.

## Design decisions

- **Idempotency lives in the database.** A unique constraint on `(company_id, request_id)` holds
  even if application code is wrong.
- **Row lock and version check.** The lock serialises concurrent writers; the version rejects
  decisions made on old data, which is common when a model reads, thinks and then writes.
- **Errors are written for the model.** Each one has a stable code and says what to do next.

## Limitations

This is a focused demo, not a production ERP:

- Static demo tokens. A real deployment needs an identity provider and expiring credentials.
- stdio transport only for MCP; no remote HTTP transport with OAuth yet.
- One database connection per call, with no pool.
- Refused attempts are not audited, only applied changes.
- No schema migrations.

## License

MIT

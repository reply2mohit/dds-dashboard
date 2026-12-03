# DDS Dashboard MCP server

Separate MCP server (FastMCP) that talks to the running Flask dashboard at `DDS_URL`
(default `http://localhost:8082`). It never imports the app's modules.

## Setup (needs Python 3.10+)
```bash
python3.12 -m venv mcp_server/.venv
mcp_server/.venv/bin/pip install -r mcp_server/requirements.txt
```
Run the dashboard first: `python3 app.py`.

## Accounts and MCP keys
Keys now belong to user accounts and live in a database (not a file).

- Database: `DATABASE_URL` (Postgres, e.g. Railway Postgres). Without it a local SQLite file is used.
- Open `https://<dashboard>/account`. The **first account to sign up becomes admin**; later sign-ups wait for
  admin approval (`/account/admin`).
- A logged-in user creates keys (`ddsmcp_...`, shown once, stored hashed), sees the MCP URL and copy-paste
  connection guides (Claude Code, Claude Desktop, Cursor, curl), and can revoke keys.
- Clients authenticate with `Authorization: Bearer <key>`.

Admin/CLI helpers (same database):
```bash
python -m mcp_server.tokens users
python -m mcp_server.tokens approve <email>
python -m mcp_server.tokens create --email <email> --name laptop
python -m mcp_server.tokens list [--email <email>]
python -m mcp_server.tokens revoke <key-id>
```

## Run
- HTTP (cloud, second service next to the dashboard):
  `python -m mcp_server --transport http --host 0.0.0.0 --port $PORT` — endpoint `/mcp`.
- stdio (local Claude Desktop): `DDS_MCP_TOKEN=<key> python -m mcp_server`

## Environment variables
| Var | Used by | Purpose |
|---|---|---|
| `DATABASE_URL` | dashboard + MCP | Postgres URL; must be the **same** on both services |
| `SECRET_KEY` | dashboard | signs login sessions (set a long random value in prod) |
| `MCP_PUBLIC_URL` | dashboard | public URL of the MCP service, shown in the portal |
| `DDS_URL` | MCP | dashboard URL (default `http://localhost:8082`) |
| `DDS_DATA_DIR` | MCP | for `get_forced_completions` |
| `COOKIE_SECURE` | dashboard | `0` to disable Secure cookies (auto-on when `DATABASE_URL` is set) |

## Tools
Read: `get_summary`, `get_brand_detail`, `get_marketplace_status`, `get_changes`, `lookup_sku`,
`get_forced_completions`, `get_email_recipients`.
Write: `refresh_data`, `mark_complete`, `reset_baseline`, `mark_report_sent`, `send_email`, `generate_pdf`.

## Caveats
- `send_email` needs `RESEND_API_KEY` set in the dashboard's environment (the app has no Gmail path for it).
- The dashboard has no auth of its own; protect port 8082 (bind to localhost / firewall).
- The Google Sheet must be readable ("Anyone with the link can view") or refresh returns 401.
- Manual completions only count for the day they were made.

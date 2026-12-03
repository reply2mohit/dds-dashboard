# DDS Dashboard MCP server

Separate MCP server (FastMCP) that talks to the running Flask dashboard at `DDS_URL`
(default `http://localhost:8082`). It never imports the app's modules.

## Setup (needs Python 3.10+)
```bash
python3.12 -m venv mcp_server/.venv
mcp_server/.venv/bin/pip install -r mcp_server/requirements.txt
```
Run the dashboard first: `python3 app.py`.

## Tokens (single owner; stored hashed in `mcp_server/tokens.json`, git-ignored)
```bash
python -m mcp_server.tokens create --name claude-desktop   # raw token shown once
python -m mcp_server.tokens list
python -m mcp_server.tokens revoke <id-or-name>
```
Future: add `user_id` to token records if the dashboard gets accounts.

## Run
- stdio (Claude Desktop): `DDS_MCP_TOKEN=<token> python -m mcp_server`
- HTTP (remote): `python -m mcp_server --transport http --host 0.0.0.0 --port 8090`
  — endpoint `/mcp`, every request needs `Authorization: Bearer <token>`. Put TLS in front for remote use.

Env: `DDS_URL`, `DDS_MCP_TOKEN` (stdio), `DDS_DATA_DIR` (for `get_forced_completions`), `DDS_MCP_TOKENS_FILE`.

## Tools
Read: `get_summary`, `get_brand_detail`, `get_marketplace_status`, `get_changes`, `lookup_sku`,
`get_forced_completions`, `get_email_recipients`.
Write: `refresh_data`, `mark_complete`, `reset_baseline`, `mark_report_sent`, `send_email`, `generate_pdf`.

## Caveats
- `send_email` needs `RESEND_API_KEY` set in the dashboard's environment (the app has no Gmail path for it).
- The dashboard has no auth of its own; protect port 8082 (bind to localhost / firewall).
- The Google Sheet must be readable ("Anyone with the link can view") or refresh returns 401.
- Manual completions only count for the day they were made.

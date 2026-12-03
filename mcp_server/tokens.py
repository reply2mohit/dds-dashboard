"""Bearer-token store for the DDS MCP server.

Tokens are random, shown once at creation, and stored only as SHA-256 hashes
in mcp_server/tokens.json (override with DDS_MCP_TOKENS_FILE).

    python -m mcp_server.tokens create [--name NAME]
    python -m mcp_server.tokens list
    python -m mcp_server.tokens revoke <id-or-name>
"""
import argparse
import hashlib
import hmac
import json
import os
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

TOKENS_FILE = Path(os.environ.get("DDS_MCP_TOKENS_FILE", Path(__file__).parent / "tokens.json"))
PREFIX = "ddsmcp_"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _load() -> list:
    try:
        return json.loads(TOKENS_FILE.read_text()).get("tokens", [])
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _save(tokens: list) -> None:
    TOKENS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = TOKENS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"tokens": tokens}, indent=2))
    os.chmod(tmp, 0o600)
    tmp.replace(TOKENS_FILE)


def create(name: str = "") -> tuple:
    """Create a token. Returns (raw_token, record). The raw token is never stored."""
    raw = PREFIX + secrets.token_urlsafe(32)
    record = {
        "id": secrets.token_hex(4),
        "name": name or "unnamed",
        "hash": _hash(raw),
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "revoked": False,
        # Future: add "user_id" here if the dashboard ever gets accounts.
    }
    tokens = _load()
    tokens.append(record)
    _save(tokens)
    return raw, record


def verify(token) -> bool:
    """True if token matches a non-revoked stored hash (constant-time compare)."""
    if not token:
        return False
    digest = _hash(token.strip())
    ok = False
    for t in _load():
        if hmac.compare_digest(t["hash"], digest) and not t.get("revoked"):
            ok = True
    return ok


def revoke(ident: str) -> int:
    tokens = _load()
    n = 0
    for t in tokens:
        if (t["id"] == ident or t["name"] == ident) and not t.get("revoked"):
            t["revoked"] = True
            t["revoked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            n += 1
    if n:
        _save(tokens)
    return n


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m mcp_server.tokens")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create", help="create a new token")
    c.add_argument("--name", default="", help="label, e.g. claude-desktop")
    sub.add_parser("list", help="list tokens (hashes are never shown)")
    r = sub.add_parser("revoke", help="revoke a token by id or name")
    r.add_argument("ident")
    args = p.parse_args(argv)

    if args.cmd == "create":
        raw, rec = create(args.name)
        print(f"Token id:   {rec['id']}\nName:       {rec['name']}\n")
        print(f"Token (shown once, copy it now):\n\n  {raw}\n")
    elif args.cmd == "list":
        toks = _load()
        if not toks:
            print("No tokens.")
        for t in toks:
            state = "REVOKED" if t.get("revoked") else "active"
            print(f"{t['id']}  {t['name']:<20} {state:<8} created {t['created']}")
    elif args.cmd == "revoke":
        n = revoke(args.ident)
        print(f"Revoked {n} token(s)." if n else "No active token matched.")
        return 0 if n else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

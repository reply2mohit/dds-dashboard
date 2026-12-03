"""MCP keys (bearer tokens), stored per user account in the database.

A key looks like a GitHub PAT: `ddsmcp_<random>`. It is shown once at creation and only its
SHA-256 hash is stored. Users create/revoke keys in the web portal (/account); this CLI is
for admins and local use:

    python -m mcp_server.tokens users
    python -m mcp_server.tokens approve <email>
    python -m mcp_server.tokens create --email <email> [--name NAME]
    python -m mcp_server.tokens list [--email <email>]
    python -m mcp_server.tokens revoke <key-id>
"""
import argparse
import hashlib
import secrets
import sys
from datetime import timedelta
from typing import Optional

from sqlalchemy import select, update

from . import db

PREFIX = "ddsmcp_"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_token(user_id: int, name: str = "") -> tuple:
    """Create a key for a user. Returns (raw_key, row_dict). The raw key is never stored."""
    db.init()
    raw = PREFIX + secrets.token_urlsafe(32)
    with db.engine.begin() as c:
        res = c.execute(db.mcp_tokens.insert().values(
            user_id=user_id, name=(name or "unnamed")[:100], token_hash=_hash(raw),
            prefix=raw[:11], created_at=db.now()))
        key_id = res.inserted_primary_key[0]
    return raw, {"id": key_id, "name": name or "unnamed", "prefix": raw[:11]}


def verify(token) -> Optional[int]:
    """Return the owning user's id if the key is valid, active and its user is approved, else None."""
    if not token:
        return None
    db.init()
    t, u = db.mcp_tokens, db.users
    with db.engine.begin() as c:
        row = c.execute(
            select(t.c.id, t.c.user_id, t.c.last_used_at)
            .join(u, u.c.id == t.c.user_id)
            .where(t.c.token_hash == _hash(token.strip()), t.c.revoked_at.is_(None), u.c.approved.is_(True))
        ).first()
        if not row:
            return None
        n = db.now()
        if row.last_used_at is None or n - row.last_used_at > timedelta(minutes=1):
            c.execute(update(t).where(t.c.id == row.id).values(last_used_at=n))
        return row.user_id


def list_tokens(user_id: Optional[int] = None) -> list:
    db.init()
    t = db.mcp_tokens
    q = select(t).order_by(t.c.created_at.desc())
    if user_id is not None:
        q = q.where(t.c.user_id == user_id)
    with db.engine.connect() as c:
        return [dict(r._mapping) for r in c.execute(q)]


def revoke_token(key_id: int, user_id: Optional[int] = None) -> bool:
    """Revoke a key. If user_id is given, only that user's key can be revoked."""
    db.init()
    t = db.mcp_tokens
    cond = [t.c.id == key_id, t.c.revoked_at.is_(None)]
    if user_id is not None:
        cond.append(t.c.user_id == user_id)
    with db.engine.begin() as c:
        return c.execute(update(t).where(*cond).values(revoked_at=db.now())).rowcount > 0


def _user_by_email(email: str):
    with db.engine.connect() as c:
        return c.execute(select(db.users).where(db.users.c.email == email.strip().lower())).first()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m mcp_server.tokens")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("users", help="list accounts")
    a = sub.add_parser("approve", help="approve a pending account")
    a.add_argument("email")
    c_ = sub.add_parser("create", help="create a key for an account")
    c_.add_argument("--email", required=True)
    c_.add_argument("--name", default="")
    l_ = sub.add_parser("list", help="list keys (hashes are never shown)")
    l_.add_argument("--email")
    r = sub.add_parser("revoke", help="revoke a key by id")
    r.add_argument("key_id", type=int)
    args = p.parse_args(argv)
    db.init()

    if args.cmd == "users":
        with db.engine.connect() as c:
            for u in c.execute(select(db.users).order_by(db.users.c.id)):
                print(f"{u.id:<4}{u.email:<35}{'admin' if u.is_admin else 'user':<7}"
                      f"{'approved' if u.approved else 'PENDING'}")
    elif args.cmd == "approve":
        u = _user_by_email(args.email)
        if not u:
            print("No such account.")
            return 1
        with db.engine.begin() as c:
            c.execute(update(db.users).where(db.users.c.id == u.id).values(approved=True))
        print(f"Approved {u.email}.")
    elif args.cmd == "create":
        u = _user_by_email(args.email)
        if not u or not u.approved:
            print("No approved account with that email. Sign up at /account/signup first.")
            return 1
        raw, rec = create_token(u.id, args.name)
        print(f"Key id: {rec['id']}\nName:   {rec['name']}\n\nKey (shown once, copy it now):\n\n  {raw}\n")
    elif args.cmd == "list":
        uid = None
        if args.email:
            u = _user_by_email(args.email)
            if not u:
                print("No such account.")
                return 1
            uid = u.id
        rows = list_tokens(uid)
        if not rows:
            print("No keys.")
        for t in rows:
            state = "REVOKED" if t["revoked_at"] else "active"
            print(f"{t['id']:<4}user={t['user_id']:<4}{t['name']:<20}{t['prefix']}…  {state:<8}created {t['created_at']}")
    elif args.cmd == "revoke":
        ok = revoke_token(args.key_id)
        print("Revoked." if ok else "No active key with that id.")
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

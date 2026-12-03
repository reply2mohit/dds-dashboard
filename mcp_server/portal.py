"""Account portal (Flask blueprint, mounted at /account by app.py).

Email + password accounts. The first account becomes admin; later sign-ups wait for an admin
to approve them. Approved users create/revoke MCP keys here and get the MCP URL plus connection
guides. Keys are stored hashed in the database (see tokens.py).
"""
import os
import re
import secrets
import time
from functools import wraps

from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from . import db, tokens

bp = Blueprint("portal", __name__, url_prefix="/account", template_folder="templates")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 10
_attempts = {}  # (ip, email) -> [count, window_start]; in-memory login throttle
MAX_ATTEMPTS, WINDOW = 8, 600


@bp.record_once
def _setup(state):
    app = state.app
    if not app.secret_key:
        app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
        if not os.environ.get("SECRET_KEY"):
            print("[portal] WARNING: SECRET_KEY not set; logins reset on every restart.", flush=True)
    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Lax")
    app.config.setdefault("SESSION_COOKIE_SECURE", os.environ.get("COOKIE_SECURE", "1" if os.environ.get("DATABASE_URL") else "0") == "1")
    app.config.setdefault("PERMANENT_SESSION_LIFETIME", 60 * 60 * 24 * 7)
    db.init()


def _csrf() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


@bp.app_context_processor
def _inject():
    return {"csrf_token": _csrf}


@bp.before_request
def _protect():
    if request.method == "POST":
        sent = request.form.get("csrf", "")
        if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
            abort(400, "Invalid form token. Reload the page and try again.")
    g.user = None
    uid = session.get("uid")
    if uid:
        with db.engine.connect() as c:
            row = c.execute(select(db.users).where(db.users.c.id == uid)).first()
        if row and row.approved:
            g.user = row


@bp.after_request
def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


def login_required(admin=False):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not g.user:
                return redirect(url_for("portal.login"))
            if admin and not g.user.is_admin:
                abort(403)
            return fn(*a, **kw)
        return wrapper
    return deco


def mcp_url() -> str:
    configured = os.environ.get("MCP_PUBLIC_URL", "").strip().rstrip("/")
    if configured:
        return configured if configured.endswith("/mcp") else configured + "/mcp"
    return request.host_url.rstrip("/") + "/mcp"


def _throttled(ip, email) -> bool:
    now = time.time()
    rec = _attempts.get((ip, email))
    if rec and now - rec[1] < WINDOW:
        return rec[0] >= MAX_ATTEMPTS
    return False


def _fail(ip, email):
    now = time.time()
    rec = _attempts.get((ip, email))
    if rec and now - rec[1] < WINDOW:
        rec[0] += 1
    else:
        _attempts[(ip, email)] = [1, now]


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        pw = request.form.get("password", "")
        if not EMAIL_RE.match(email) or len(email) > 255:
            flash("Enter a valid email address.")
        elif len(pw) < MIN_PASSWORD:
            flash(f"Password must be at least {MIN_PASSWORD} characters.")
        else:
            try:
                with db.engine.begin() as c:
                    first = c.execute(select(db.users.c.id).limit(1)).first() is None
                    c.execute(db.users.insert().values(
                        email=email, password_hash=generate_password_hash(pw),
                        is_admin=first, approved=first, created_at=db.now()))
            except IntegrityError:
                flash("An account with that email already exists.")
            else:
                if first:
                    flash("Account created. You are the admin. Log in below.")
                else:
                    flash("Account created. An admin must approve it before you can log in.")
                return redirect(url_for("portal.login"))
    return render_template("portal/signup.html", min_password=MIN_PASSWORD)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        pw = request.form.get("password", "")
        ip = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()
        if _throttled(ip, email):
            flash("Too many attempts. Try again in a few minutes.")
        else:
            with db.engine.connect() as c:
                u = c.execute(select(db.users).where(db.users.c.email == email)).first()
            if not u or not check_password_hash(u.password_hash, pw):
                _fail(ip, email)
                flash("Wrong email or password.")
            elif not u.approved:
                flash("Your account is waiting for admin approval.")
            else:
                _attempts.pop((ip, email), None)
                session.clear()
                session["uid"] = u.id
                session.permanent = True
                _csrf()
                return redirect(url_for("portal.home"))
    return render_template("portal/login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("portal.login"))


def _render_home(new_key=None):
    return render_template("portal/account.html", user=g.user, keys=tokens.list_tokens(g.user.id),
                           mcp_url=mcp_url(), new_key=new_key,
                           url_is_default=not os.environ.get("MCP_PUBLIC_URL"))


@bp.route("/")
@login_required()
def home():
    return _render_home()


@bp.route("/keys", methods=["POST"])
@login_required()
def create_key():
    name = request.form.get("name", "").strip()[:100] or "my key"
    raw, _ = tokens.create_token(g.user.id, name)
    return _render_home(new_key=raw)  # shown once, never stored in clear


@bp.route("/keys/<int:key_id>/revoke", methods=["POST"])
@login_required()
def revoke_key(key_id):
    flash("Key revoked." if tokens.revoke_token(key_id, g.user.id) else "Key not found.")
    return redirect(url_for("portal.home"))


@bp.route("/admin")
@login_required(admin=True)
def admin():
    with db.engine.connect() as c:
        rows = c.execute(select(db.users).order_by(db.users.c.created_at)).all()
    return render_template("portal/admin.html", users=rows, me=g.user)


@bp.route("/admin/approve/<int:uid>", methods=["POST"])
@login_required(admin=True)
def approve(uid):
    with db.engine.begin() as c:
        c.execute(update(db.users).where(db.users.c.id == uid).values(approved=True))
    flash("Approved.")
    return redirect(url_for("portal.admin"))


@bp.route("/admin/remove/<int:uid>", methods=["POST"])
@login_required(admin=True)
def remove(uid):
    if uid == g.user.id:
        flash("You can't remove your own account.")
    else:
        with db.engine.begin() as c:
            c.execute(update(db.mcp_tokens).where(db.mcp_tokens.c.user_id == uid,
                                                  db.mcp_tokens.c.revoked_at.is_(None))
                      .values(revoked_at=db.now()))
            c.execute(delete(db.mcp_tokens).where(db.mcp_tokens.c.user_id == uid))
            c.execute(delete(db.users).where(db.users.c.id == uid))
        flash("Account removed and its keys deleted.")
    return redirect(url_for("portal.admin"))

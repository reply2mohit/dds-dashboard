"""Thin HTTP client for the existing DDS Flask app. No app modules are imported."""
import os

import requests

DDS_URL = os.environ.get("DDS_URL", "http://localhost:8082").rstrip("/")


class DDSError(RuntimeError):
    pass


def _call(method: str, path: str, timeout: int = 60, **kw):
    try:
        r = requests.request(method, DDS_URL + path, timeout=timeout, **kw)
    except requests.RequestException as e:
        raise DDSError(
            f"Cannot reach the DDS dashboard at {DDS_URL} ({e}). "
            "Start it with `python3 app.py` or set DDS_URL."
        )
    if r.status_code >= 400:
        try:
            detail = r.json().get("message", r.text)
        except ValueError:
            detail = r.text[:300]
        raise DDSError(f"DDS app returned HTTP {r.status_code} for {path}: {detail}")
    return r


def get_data() -> dict:
    return _call("GET", "/api/data", timeout=120).json()


def refresh() -> dict:
    return _call("POST", "/api/refresh", timeout=180).json()


def force_complete(asins: list, mp_updates: list) -> dict:
    return _call("POST", "/api/force-complete", timeout=180,
                 json={"asins": asins, "mp_updates": mp_updates}).json()


def reset_baseline() -> dict:
    return _call("POST", "/api/reset-baseline").json()


def mark_sent() -> dict:
    return _call("POST", "/api/mark-sent").json()


def email_config() -> dict:
    return _call("GET", "/api/email-config").json()


def send_email(recipients: list) -> dict:
    return _call("POST", "/api/send-email", timeout=180, json={"recipients": recipients}).json()


def download_pdf() -> bytes:
    return _call("GET", "/download-pdf", timeout=180).content

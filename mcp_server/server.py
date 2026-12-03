"""DDS dashboard MCP server (FastMCP). All data comes from the Flask app at DDS_URL."""
import base64
import json
import os
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import FastMCP

from . import client
from .client import DDSError

mcp = FastMCP("dds-dashboard")


def _data(with_skus: bool = False) -> dict:
    d = client.get_data()
    if not with_skus:
        d = dict(d, brands=[{k: v for k, v in b.items() if k != "skus"} for b in d.get("brands", [])])
    return d


def _find_brand(data: dict, name: str):
    n = name.strip().lower()
    for b in data.get("brands", []):
        if b["name"].lower() == n:
            return b
    matches = [b for b in data.get("brands", []) if n in b["name"].lower()]
    return matches[0] if len(matches) == 1 else None


# ───────────────────────── Read tools ─────────────────────────

@mcp.tool()
def get_summary() -> dict:
    """Overall DDS status: totals, per-marketplace live counts and a one-line row per brand."""
    d = _data()
    return {
        "last_updated": d["last_updated"],
        "total_skus": d["total_skus"],
        "total_completed": d["total_completed"],
        "total_pending": d["total_pending"],
        "total_not_started": d["total_not_started"],
        "marketplace_totals": d["mp_totals"],
        "brands": [
            {"name": b["name"], "total": b["total"], "completed": b["completed"],
             "pending": b["pending"], "not_started": b["not_started"],
             "pct_complete": b["pct_complete"]}
            for b in d["brands"]
        ],
    }


@mcp.tool()
def get_brand_detail(brand: str, include_skus: bool = False) -> dict:
    """Detail for one brand (case-insensitive, partial names allowed if unambiguous).
    Set include_skus=true to list every SKU/ASIN with its status and live marketplaces."""
    d = _data(with_skus=include_skus)
    b = _find_brand(d, brand)
    if not b:
        return {"error": f"No unique brand matching '{brand}'.",
                "available_brands": [x["name"] for x in d["brands"]]}
    return b


@mcp.tool()
def get_marketplace_status(marketplace: Optional[str] = None) -> dict:
    """Live SKU counts per marketplace. Without an argument: totals plus a per-brand
    breakdown for every marketplace. With a marketplace name (e.g. 'Walmart'): only that one."""
    d = _data()
    names = d["all_marketplaces"]
    if marketplace:
        match = [m for m in names if m.lower() == marketplace.strip().lower()]
        if not match:
            return {"error": f"Unknown marketplace '{marketplace}'.", "available": names}
        names = match
    return {
        "last_updated": d["last_updated"],
        "marketplaces": {
            m: {"total_live_skus": d["mp_totals"].get(m, 0),
                "by_brand": {b["name"]: b["mp_sku_counts"].get(m, 0)
                             for b in d["brands"] if b["mp_sku_counts"].get(m, 0)}}
            for m in names
        },
    }


@mcp.tool()
def get_changes(brand: Optional[str] = None) -> dict:
    """What changed (new SKUs, DDS completions, marketplace gains). The dashboard picks the
    comparison point itself: the last report marked as sent if there is one, otherwise the
    daily baseline. The 'since' field says which. Optionally filter to one brand."""
    d = _data()
    ch = d.get("changes")
    if not ch:
        return {"since": None, "message": "No changes baseline yet (nothing to compare against)."}
    out = {"since": ch["since"],
           "total_new_skus": ch["total_new_skus"],
           "total_dds_completed": ch["total_dds_completed"],
           "total_mp_gained": ch["total_mp_gained"],
           "new_skus": ch["new_skus"], "dds_completed": ch["dds_completed"],
           "mp_gained": ch["mp_gained"]}
    if brand:
        bl = brand.strip().lower()
        for key in ("new_skus", "dds_completed", "mp_gained"):
            out[key] = [x for x in out[key] if x["brand"].lower() == bl]
            out["total_" + key] = len(out[key])
    return out


@mcp.tool()
def lookup_sku(query: str) -> dict:
    """Find SKUs by ASIN or SKU code (exact or partial, case-insensitive)."""
    q = query.strip().lower()
    if not q:
        return {"error": "Empty query."}
    hits = []
    for b in _data(with_skus=True)["brands"]:
        for s in b.get("skus", []):
            if q in s["asin"].lower() or q in s["sku"].lower():
                hits.append({"brand": b["name"], **s})
    return {"query": query, "count": len(hits), "results": hits[:100],
            "truncated": len(hits) > 100}


@mcp.tool()
def get_forced_completions() -> dict:
    """Items marked complete by hand today. Read from forced_completions.json, so this needs
    DDS_DATA_DIR to point at the dashboard's DATA_DIR (default: the dashboard repo folder).
    Note: entries only count for the day they were made."""
    base = Path(os.environ.get("DDS_DATA_DIR") or Path(__file__).resolve().parent.parent)
    f = base / "forced_completions.json"
    try:
        return json.loads(f.read_text())
    except FileNotFoundError:
        return {"message": f"No manual completions found ({f} does not exist). "
                           "If the dashboard runs elsewhere, set DDS_DATA_DIR."}
    except json.JSONDecodeError:
        return {"error": f"{f} is not valid JSON."}


@mcp.tool()
def get_email_recipients() -> dict:
    """Default email recipients. The dashboard also always adds its built-in
    ALWAYS_INCLUDE address to every send."""
    return client.email_config()


# ───────────────────────── Write tools ─────────────────────────

@mcp.tool()
def refresh_data() -> dict:
    """Pull the latest data from the Google Sheet and rebuild the dashboard cache."""
    return client.refresh()


@mcp.tool()
def mark_complete(asins: Optional[list[str]] = None,
                  marketplace_updates: Optional[list[dict]] = None) -> dict:
    """Mark items complete by hand for today (shows up under 'changes'; also triggers a refresh).
    asins: ASINs to treat as DDS-completed.
    marketplace_updates: [{"asin": "B0...", "marketplaces": ["Walmart", "Target"]}, ...]."""
    asins = [a.strip() for a in (asins or []) if a and a.strip()]
    mp = marketplace_updates or []
    for m in mp:
        if not isinstance(m, dict) or "asin" not in m or not isinstance(m.get("marketplaces"), list):
            return {"error": 'Each marketplace update must look like {"asin": "...", "marketplaces": ["..."]}'}
    if not asins and not mp:
        return {"error": "Provide asins and/or marketplace_updates."}
    return client.force_complete(asins, mp)


@mcp.tool()
def reset_baseline() -> dict:
    """Reset the daily baseline to the current data so all change counters go to zero.
    Note: a 'last sent' snapshot, if one exists, still takes priority over this baseline."""
    return client.reset_baseline()


@mcp.tool()
def mark_report_sent() -> dict:
    """Save the current data as the 'last sent' snapshot so future changes are measured from now."""
    return client.mark_sent()


@mcp.tool()
def send_email(recipients: Optional[list[str]] = None, mark_as_sent: bool = True) -> dict:
    """Email the DDS report. Sends to the given recipients, or the defaults if omitted.
    The dashboard always adds its built-in address too. This really sends email, so only call it
    when the user has asked for it. If mark_as_sent is true (default) the report is then recorded
    as sent. The dashboard needs RESEND_API_KEY set or this fails."""
    res = client.send_email(recipients or [])
    if mark_as_sent and res.get("status") == "ok":
        try:
            res["marked_sent"] = client.mark_sent()
        except DDSError as e:
            res["marked_sent_error"] = str(e)
    return res


@mcp.tool()
def generate_pdf(save_to: Optional[str] = None, return_base64: bool = False) -> dict:
    """Generate the management summary PDF. Saved to save_to (default: ~/Downloads/DDS_Summary.pdf).
    Set return_base64=true to also get the file contents inline (large)."""
    pdf = client.download_pdf()
    path = Path(save_to).expanduser() if save_to else Path.home() / "Downloads" / "DDS_Summary.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pdf)
    out = {"saved_to": str(path), "bytes": len(pdf)}
    if return_base64:
        out["base64"] = base64.b64encode(pdf).decode()
    return out

"""IP-Rotation Klicker.

Per-Proxy hinterlegte GET-URL alle N Minuten aufrufen (typisch:
LTE-SOCKS-Rotation-Endpoints). Läuft als asyncio-Hintergrundtask,
der jede 30s nachschaut, welcher Proxy dran ist.

DB-Spalten auf trans_proxies:
  rotate_url            TEXT   — die GET-URL (leer = aus)
  rotate_interval_min   INT    — Minuten; 0 = aus
  last_rotated_at       TEXT   — ISO-UTC der letzten Rotation
  last_rotate_status    TEXT   — "ok 200" / "err Timeout" / etc.
"""
from __future__ import annotations
import asyncio
import logging
from datetime import datetime, timezone, timedelta

import requests

log = logging.getLogger("trans.proxy_rotator")

# Wie oft der Scheduler aufwacht (Sekunden). Eine Rotation alle
# 5 Minuten verträgt 30s Jitter problemlos.
TICK_SECONDS = 30
HTTP_TIMEOUT = 15


def _rotate_one(url: str) -> str:
    """Fire the GET; return short status string."""
    try:
        r = requests.get(url, timeout=HTTP_TIMEOUT, allow_redirects=True)
        return f"ok {r.status_code}"
    except requests.Timeout:
        return "err timeout"
    except requests.RequestException as e:
        return f"err {type(e).__name__}"
    except Exception as e:  # pragma: no cover
        return f"err {type(e).__name__}"


def _is_due(last_iso: str, interval_min: int, now: datetime) -> bool:
    if not last_iso:
        return True
    try:
        last = datetime.fromisoformat(last_iso)
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
    except Exception:
        return True
    return now - last >= timedelta(minutes=interval_min)


async def rotate_proxy_now(db, pid: int) -> str:
    """Manuelle Rotation via Button. Blocking HTTP → to_thread."""
    p = db.get_proxy(pid)
    if not p:
        return "err not-found"
    url = (dict(p).get("rotate_url") or "").strip()
    if not url:
        return "err no-url"
    status = await asyncio.to_thread(_rotate_one, url)
    db.update_proxy(
        pid,
        last_rotated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        last_rotate_status=status,
    )
    return status


async def _tick(db) -> None:
    try:
        rows = db.get_rotation_due_proxies()
    except Exception as e:
        log.warning("rotator: query failed: %s", e)
        return
    now = datetime.now(timezone.utc)
    for row in rows:
        p = dict(row)
        url = (p.get("rotate_url") or "").strip()
        interval = int(p.get("rotate_interval_min") or 0)
        if not url or interval <= 0:
            continue
        if not _is_due(p.get("last_rotated_at") or "", interval, now):
            continue
        status = await asyncio.to_thread(_rotate_one, url)
        try:
            db.update_proxy(
                p["id"],
                last_rotated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                last_rotate_status=status,
            )
        except Exception as e:
            log.warning("rotator: update failed for pid=%s: %s", p.get("id"), e)
        log.info("rotator: pid=%s name=%r → %s", p.get("id"), p.get("name"), status)


async def scheduler_loop(db) -> None:
    """Wake every TICK_SECONDS; rotate any proxy that is due."""
    log.info("proxy rotator: scheduler started (tick=%ss)", TICK_SECONDS)
    while True:
        try:
            await _tick(db)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # pragma: no cover
            log.exception("rotator: tick crashed: %s", e)
        try:
            await asyncio.sleep(TICK_SECONDS)
        except asyncio.CancelledError:
            raise

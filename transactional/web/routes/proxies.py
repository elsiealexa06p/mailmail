"""Proxy Management — saved proxy configs, single or pool.

IP-Rotation Klicker: pro Proxy eine GET-URL hinterlegen, die
automatisch alle N Minuten aufgerufen wird. Dazu der
'Jetzt rotieren'-Button für einen Sofort-Trigger.
"""
from fastapi import APIRouter, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse

from ..proxy_rotator import rotate_proxy_now

router = APIRouter()


# Dropdown-Optionen für Minuten. 0 = aus.
ROTATE_INTERVAL_CHOICES = [0, 1, 2, 5, 10, 15, 30, 60, 120]


@router.get("/proxies", response_class=HTMLResponse)
async def proxies_page(request: Request):
    db = request.app.state.db
    uid = request.state.user["id"]
    proxies = [dict(p) for p in db.get_proxies(uid)]
    cfg = db.get_config()
    return request.app.state.templates.TemplateResponse(request, "proxies.html", {
        "active": "proxies", "proxies": proxies, "cfg": cfg, "db": db,
        "rotate_interval_choices": ROTATE_INTERVAL_CHOICES,
    })


@router.post("/proxies/add")
async def add_proxy(request: Request,
                    name: str = Form(""),
                    proxy_type: str = Form("single"),
                    value: str = Form(""),
                    rotate_every: int = Form(0),
                    rotate_url: str = Form(""),
                    rotate_interval_min: int = Form(0)):
    if name.strip() and value.strip():
        uid = request.state.user['id']
        request.app.state.db.add_proxy(
            name.strip(), proxy_type, value.strip(), rotate_every,
            rotate_url=rotate_url.strip(),
            rotate_interval_min=max(0, rotate_interval_min),
            user_id=uid,
        )
    return RedirectResponse("/proxies", status_code=303)


@router.post("/proxies/{pid}/save")
async def save_proxy(request: Request, pid: int,
                     name: str = Form(""),
                     proxy_type: str = Form("single"),
                     value: str = Form(""),
                     rotate_every: int = Form(0),
                     rotate_url: str = Form(""),
                     rotate_interval_min: int = Form(0)):
    request.app.state.db.update_proxy(
        pid,
        name=name.strip(),
        proxy_type=proxy_type,
        value=value.strip(),
        rotate_every=rotate_every,
        rotate_url=rotate_url.strip(),
        rotate_interval_min=max(0, rotate_interval_min),
    )
    return RedirectResponse("/proxies", status_code=303)


@router.post("/proxies/{pid}/delete")
async def delete_proxy(request: Request, pid: int):
    request.app.state.db.delete_proxy(pid)
    return RedirectResponse("/proxies", status_code=303)


@router.post("/proxies/{pid}/activate")
async def activate_proxy(request: Request, pid: int):
    """Set this proxy config as the active one in global config."""
    db = request.app.state.db
    proxy = db.get_proxy(pid)
    if proxy:
        p = dict(proxy)
        db.update_config(
            proxy_mode=p["proxy_type"],
            proxy_value=p["value"],
            proxy_rotate_every=p["rotate_every"])
    return RedirectResponse("/proxies", status_code=303)


@router.post("/proxies/{pid}/rotate-now")
async def rotate_now(request: Request, pid: int):
    """Manueller Klick: einmal die Rotate-URL abfeuern."""
    await rotate_proxy_now(request.app.state.db, pid)
    return RedirectResponse("/proxies", status_code=303)

"""FastAPI surface + static dashboard + docs page + cookie upload."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .cookie_check import authenticates
from .cookie_tool import parse_header
from .cookies import Account, CookiePool
from .logging_setup import configure_logging
from .models import BoostRequest, RunReport
from .engines.orchestrator import Orchestrator
from .proxy_pool import ProxyPool

configure_logging()
app = FastAPI(title="ytboost", version="0.2.0")
STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")

@app.get("/docs-page")
async def docs_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "docs.html")

@app.get("/api/health")
async def health() -> dict:
    proxies = ProxyPool.from_file(settings.proxy_file)
    cookies = CookiePool.from_file(settings.cookie_file)
    return {"ok": True, "proxies": len(proxies), "accounts": len(cookies)}

@app.post("/api/cookies")
async def upload_cookie(payload: dict) -> dict:
    """Body: {"label": str, "header": raw Cookie header}. Validates live, saves if PASS."""
    jar = parse_header(payload.get("header", ""))
    label = payload.get("label", "acct")
    if not jar:
        raise HTTPException(400, "no cookies parsed from header")
    ok, detail = await authenticates(Account(label=label, jar=jar))
    if not ok:
        raise HTTPException(400, f"cookie rejected: {detail}")

    settings.cookie_file.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict] = []
    if settings.cookie_file.exists():
        try:
            existing = json.loads(settings.cookie_file.read_text())
        except json.JSONDecodeError:
            existing = []
    existing = [x for x in existing if x.get("label") != label]
    existing.append({"label": label, **jar})
    settings.cookie_file.write_text(json.dumps(existing, indent=2))
    return {"saved": label, "detail": detail}

@app.post("/api/proxies")
async def upload_proxies(file: UploadFile) -> dict:
    text = (await file.read()).decode("utf-8")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    settings.proxy_file.parent.mkdir(parents=True, exist_ok=True)
    settings.proxy_file.write_text("\n".join(lines) + "\n")
    return {"saved": len(lines)}

@app.post("/api/boost", response_model=RunReport)
async def boost(req: BoostRequest) -> RunReport:
    proxies = ProxyPool.from_file(settings.proxy_file)
    cookies = CookiePool.from_file(settings.cookie_file)
    return await Orchestrator(proxies, cookies).run(req)

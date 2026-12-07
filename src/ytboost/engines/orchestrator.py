"""Ties pools + engines together and produces a run report."""
from __future__ import annotations

import logging

from ..cookies import CookiePool
from ..models import BoostRequest, EngineKind, RunReport
from ..proxy_pool import ProxyPool
from ..targets import extract_video_id
from . import ENGINES

log = logging.getLogger("ytboost.orchestrator")
_AUTH_KEYS = ("SID", "SAPISID", "__Secure-3PSID")

class Orchestrator:
    def __init__(self, proxy_pool: ProxyPool, cookie_pool: CookiePool):
        self.proxies = proxy_pool
        self.cookies = cookie_pool

    def _auth_problem(self) -> str | None:
        if not self.cookies:
            return "needs at least one cookie account"
        accounts = [self.cookies.next() for _ in range(len(self.cookies))]
        if not any(any(a and a.jar.get(k) for k in _AUTH_KEYS) for a in accounts):
            return "cookie jar looks signed-out (no SID/SAPISID) — run ytboost.cookie_check"
        return None

    def _validate(self, req: BoostRequest) -> tuple[str, str | None]:
        video_id = extract_video_id(req.video_url)
        if req.engine in (EngineKind.SUBSCRIBERS, EngineKind.LIKES):
            return video_id, self._auth_problem()
        return video_id, None

    async def run(self, req: BoostRequest) -> RunReport:
        video_id, problem = self._validate(req)
        if problem:
            log.warning("aborting run: %s", problem)
            return RunReport(engine=req.engine, requested=req.count, succeeded=0,
                             failed=req.count, aborted_reason=problem)

        engine = ENGINES[req.engine.value](self.proxies, self.cookies)
        if req.min_watch_seconds is not None or req.max_watch_seconds is not None:
            from .. import config
            if req.min_watch_seconds is not None:
                config.settings.view_min_watch_seconds = req.min_watch_seconds
            if req.max_watch_seconds is not None:
                config.settings.view_max_watch_seconds = req.max_watch_seconds

        workers = req.workers or config_default_workers()
        log.info("running %s x%d on %s with %d workers", req.engine.value, req.count, video_id, workers)
        results = await engine.run_batch(video_id, req.count, workers)
        succeeded = sum(1 for r in results if r.ok)
        return RunReport(engine=req.engine, requested=req.count, succeeded=succeeded,
                         failed=len(results) - succeeded, results=results)

def config_default_workers() -> int:
    from ..config import settings
    return settings.default_workers

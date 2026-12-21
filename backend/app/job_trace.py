"""Optional request-to-worker trace events. No request content or customer IDs."""
import hashlib
import json
import logging
import os
from contextvars import ContextVar
from time import perf_counter
from uuid import uuid4

current = ContextVar("cod_guard_trace", default=None)
logger = logging.getLogger("cod_guard.trace")


def enabled():
    return os.getenv("COD_GUARD_TRACE") == "1"


def voice_trace(job_id):
    return hashlib.sha256(job_id.encode()).hexdigest()[:32]


def event(stage, trace_id, **fields):
    if enabled():
        logger.info(json.dumps({"stage": stage, "trace_id": trace_id, **fields}))


class TraceMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not enabled():
            return await self.app(scope, receive, send)
        trace_id = uuid4().hex
        token = current.set(trace_id)
        started = perf_counter()
        status = 500

        async def traced_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message = dict(message, headers=[*message.get("headers", []),
                                                (b"x-trace-id", trace_id.encode())])
            await send(message)

        try:
            await self.app(scope, receive, traced_send)
        finally:
            current.reset(token)
            event("http", trace_id, status=status, duration_ms=round((perf_counter() - started) * 1000, 2))

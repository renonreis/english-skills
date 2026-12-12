"""The bot's HTTP surface on 127.0.0.1 (specs 0001 and 0004).

GET /health, POST /api/recheck, POST /api/offer, PATCH /api/offer. Every request needs the per
launch bearer token, the loopback Host, and (when a browser sends one) an
Origin from the Tauri window. Only one talk runs at a time.
"""

import asyncio
import hmac
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pipecat.transports.smallwebrtc.request_handler import (
    ConnectionMode,
    IceCandidate,
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)

from . import readiness
from .config import Config
from .gemini import run_session
from .history import History, HistoryFailure, history_health
from .logs import KeyMask

TAURI_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "http://localhost:1420"]


def create_app(
    config: Config, key_mask: KeyMask | None = None, history: History | HistoryFailure | None = None
) -> FastAPI:
    """The FastAPI app: the guard, /health, and the WebRTC offer endpoints."""
    recorder_history = history if isinstance(history, History) else None
    state = readiness.Readiness(remember_key=key_mask.remember if key_mask else lambda _key: None)
    # No ICE servers: host candidates on loopback are all a local session needs.
    webrtc = SmallWebRTCRequestHandler(ice_servers=[], connection_mode=ConnectionMode.SINGLE)
    sessions: set[asyncio.Task] = set()
    allowed_hosts = {f"127.0.0.1:{config.port}", f"localhost:{config.port}"}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await webrtc.close()

    app = FastAPI(lifespan=lifespan)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method == "OPTIONS":
            return await call_next(request)
        if request.headers.get("host") not in allowed_hosts:
            return JSONResponse({"detail": "bad host"}, status_code=403)
        origin = request.headers.get("origin")
        if origin and origin not in TAURI_ORIGINS:
            return JSONResponse({"detail": "bad origin"}, status_code=403)
        sent = request.headers.get("authorization", "").removeprefix("Bearer ")
        if not hmac.compare_digest(sent, config.token):
            return JSONResponse({"detail": "bad token"}, status_code=401)
        return await call_next(request)

    # Added after the guard so it wraps it: preflights and error answers carry CORS headers.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=TAURI_ORIGINS,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["authorization", "content-type"],
    )

    @app.get("/health")
    async def health():
        return {**await readiness.health(config, state), "history": history_health(history)}

    @app.post("/api/recheck")
    async def recheck():
        """The window stored a new key: drop the cached answer (spec 0008)."""
        state.forget()
        return {"status": "ok"}

    @app.post("/api/offer")
    async def offer(request: Request):
        status = await readiness.health(config, state)
        key = state.key
        if status["status"] != "ready" or key is None:
            raise HTTPException(status_code=503, detail=status if status["status"] != "ready" else readiness.LOADING)
        body = SmallWebRTCRequest.from_dict(await request.json())
        if not body.pc_id and any(not t.done() for t in sessions):
            raise HTTPException(status_code=409, detail="a session is already live")

        async def start(connection):
            task = asyncio.create_task(run_session(connection, config, key, state.hold_quota, recorder_history))
            sessions.add(task)
            task.add_done_callback(sessions.discard)

        return await webrtc.handle_web_request(body, start)

    @app.patch("/api/offer")
    async def ice(request: Request):
        data = await request.json()
        patch = SmallWebRTCPatchRequest(
            pc_id=data["pc_id"],
            candidates=[IceCandidate(**c) for c in data.get("candidates", [])],
        )
        await webrtc.handle_patch_request(patch)
        return {"status": "ok"}

    return app

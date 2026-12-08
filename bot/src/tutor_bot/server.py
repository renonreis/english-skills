"""The bot's HTTP surface on 127.0.0.1 (spec 0001).

GET /health, POST /api/offer, PATCH /api/offer. Every request needs the per
launch bearer token, the loopback Host, and (when a browser sends one) an
Origin from the Tauri window. Only one conversation runs at a time.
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
from .ollama_server import PrivateOllama, find_binary
from .pipeline import run_session

TAURI_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "http://localhost:1420"]


def create_app(config: Config) -> FastAPI:
    state = readiness.Readiness()
    ollama = PrivateOllama(find_binary(config.ollama_bin))
    # No ICE servers: host candidates on loopback are all a local session needs.
    webrtc = SmallWebRTCRequestHandler(ice_servers=[], connection_mode=ConnectionMode.SINGLE)
    sessions: set[asyncio.Task] = set()
    allowed_hosts = {f"127.0.0.1:{config.port}", f"localhost:{config.port}"}

    gemini = config.chat_engine == "gemini"

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if gemini:
            # Spike: nothing local to load; Gemini Live hears, thinks, and speaks.
            yield
            await webrtc.close()
            return
        starting = asyncio.create_task(ollama.start())
        readiness.start_loading(config, state)
        yield
        starting.cancel()
        if state.loader is not None:
            state.loader.cancel()
        await webrtc.close()
        await ollama.stop()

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

    async def status() -> dict:
        if gemini:
            return {"status": "ready", "missing": [], "fix": None}
        return await readiness.health(config, ollama, state)

    @app.get("/health")
    async def health():
        return await status()

    @app.post("/api/offer")
    async def offer(request: Request):
        now = await status()
        if now["status"] != "ready":
            raise HTTPException(status_code=503, detail=now)
        body = SmallWebRTCRequest.from_dict(await request.json())
        if not body.pc_id and any(not t.done() for t in sessions):
            raise HTTPException(status_code=409, detail="a session is already live")

        async def start(connection):
            async def on_model_error():
                # The server or a runner may have died: restart it and warm the models again
                # now, so the next Start does not find the bot still loading.
                state.warmed.clear()
                await ollama.ensure_running()
                await readiness.health(config, ollama, state)

            if gemini:
                from .gemini import run_session as run_gemini_session

                task = asyncio.create_task(run_gemini_session(connection, config))
            else:
                task = asyncio.create_task(run_session(connection, config, ollama.base_url, on_model_error))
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

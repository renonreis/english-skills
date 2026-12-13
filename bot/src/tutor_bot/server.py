"""The bot's HTTP surface on 127.0.0.1 (specs 0001, 0004, and 0011).

GET /health, POST /api/recheck, POST /api/offer, PATCH /api/offer, GET and
POST /api/review/{talk}, GET /api/voices, GET and PUT /api/voice, and the past
talk routes under /api/sessions (`past.py`, spec 0012). Every
request needs the per launch bearer token, the loopback Host, and (when a
browser sends one) an Origin from the Tauri window. Only one talk runs at a time.
"""

import asyncio
import hmac
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.request_handler import (
    ConnectionMode,
    IceCandidate,
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)
from pydantic import BaseModel

from . import readiness
from .config import Config
from .gemini import run_session
from .history import History, HistoryFailure, history_health
from .logs import KeyMask
from .past import add_past_talk_routes
from .review import Reviews
from .scenarios import scenario_choices, scenario_for, unknown_scenario_detail
from .voices import VoiceCatalog, VoiceChoice, VoiceSettings, find_voice

# How long a talk that never began gets to close before its task is cancelled.
ABANDONED_CLOSE_SECS = 3.0

TAURI_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "http://localhost:1420"]


class VoicePick(BaseModel):
    """The body of PUT /api/voice: an id from the list, and nothing else the window decides."""

    voice: str


def create_app(
    config: Config,
    key_mask: KeyMask | None = None,
    history: History | HistoryFailure | None = None,
    reviews: Reviews | None = None,
    catalog: VoiceCatalog | None = None,
) -> FastAPI:
    """The FastAPI app: the guard, /health, the WebRTC offer endpoints, the reviews, and the voice pick."""
    recorder_history = history if isinstance(history, History) else None
    talk_reviews = reviews if reviews is not None else Reviews(config.review_model, recorder_history)
    state = readiness.Readiness(remember_key=key_mask.remember if key_mask else lambda _key: None)
    voice_settings = VoiceSettings(config.voice_path, config.gemini_voice)
    voice_catalog = catalog if catalog is not None else VoiceCatalog()
    # No ICE servers: host candidates on loopback are all a local session needs.
    webrtc = SmallWebRTCRequestHandler(ice_servers=[], connection_mode=ConnectionMode.SINGLE)
    # Each live talk's task, with its WebRTC connection and whether the window ever got into it.
    sessions: dict[asyncio.Task, tuple[SmallWebRTCConnection, asyncio.Event]] = {}
    # One offer at a time: making room for a talk and starting it must not interleave with another offer doing so.
    offering = asyncio.Lock()
    allowed_hosts = {f"127.0.0.1:{config.port}", f"localhost:{config.port}"}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await webrtc.close()
        await talk_reviews.close()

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
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["authorization", "content-type"],
    )

    @app.get("/health")
    async def health():
        return {
            **await readiness.health(config, state),
            "history": history_health(history),
            "scenarios": scenario_choices(),
        }

    @app.post("/api/recheck")
    async def recheck():
        """The window stored a new key: drop the cached answer (spec 0008)."""
        state.forget()
        return {"status": "ok"}

    async def drop_abandoned() -> None:
        """Close a talk the window never got into, so the next one can start.

        Cancel in the window while connecting leaves such a talk behind, and it would otherwise hold its place for a
        minute. A connected talk is left alone, and so is one that began and is now ending: cancelling its task could
        cut off the saving of its history and review.
        """
        if any(began.is_set() or connection.is_connected() for connection, began in sessions.values()):
            return
        await webrtc.close()
        live = [task for task in sessions if not task.done()]
        if not live:
            return
        _, stuck = await asyncio.wait(live, timeout=ABANDONED_CLOSE_SECS)
        for task in stuck:
            task.cancel()
        if stuck:
            await asyncio.wait(stuck, timeout=ABANDONED_CLOSE_SECS)

    @app.post("/api/offer")
    async def offer(request: Request):
        status = await readiness.health(config, state)
        key = state.key
        if status["status"] != "ready" or key is None:
            raise HTTPException(status_code=503, detail=status if status["status"] != "ready" else readiness.LOADING)
        body = SmallWebRTCRequest.from_dict(await request.json())
        async with offering:
            if not body.pc_id and any(not t.done() for t in sessions):
                await drop_abandoned()
                if any(not t.done() for t in sessions):
                    raise HTTPException(status_code=409, detail="a session is already live")
            scenario = scenario_for(body.request_data)
            if scenario is None:
                raise HTTPException(status_code=422, detail=unknown_scenario_detail())

            async def start(connection):
                # Read once per talk: rollovers and reconnects keep this voice.
                voice = voice_settings.current()
                began = asyncio.Event()
                task = asyncio.create_task(
                    run_session(
                        connection,
                        config,
                        key,
                        state.hold_quota,
                        recorder_history,
                        talk_reviews,
                        scenario,
                        voice=voice,
                        on_ready=began.set,
                    )
                )
                sessions[task] = (connection, began)
                task.add_done_callback(lambda done: sessions.pop(done, None))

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

    @app.get("/api/review/{talk_id}")
    async def review(talk_id: str):
        body = talk_reviews.get(talk_id)
        if body is None:
            raise HTTPException(status_code=404, detail="unknown talk")
        return body

    @app.post("/api/review/{talk_id}")
    async def retry_review(talk_id: str):
        body = talk_reviews.retry(talk_id)
        if body is None:
            raise HTTPException(status_code=404, detail="unknown talk")
        return body

    async def voice_list():
        """Google's voices, or the /health code saying why there is no list."""
        if voice_catalog.voices is not None:
            return voice_catalog.voices
        status = await readiness.health(config, state)
        key = state.key
        if status["status"] != "ready" or key is None:
            return status["missing"][0] if status["missing"] else "gemini_down"
        return await voice_catalog.load(key)

    @app.get("/api/voices")
    async def voices():
        found = await voice_list()
        if isinstance(found, str):
            return {"voices": [], "missing": found}
        return {"voices": found, "missing": None}

    @app.get("/api/voice")
    async def current_voice():
        return voice_settings.current()

    @app.put("/api/voice")
    async def pick_voice(pick: VoicePick):
        found = await voice_list()
        if isinstance(found, str):
            raise HTTPException(status_code=503, detail={"missing": found})
        voice = find_voice(found, pick.voice)
        if voice is None:
            raise HTTPException(status_code=404, detail="unknown voice")
        choice = VoiceChoice(voice=voice.id, language=voice.language, name=voice.name)
        if not voice_settings.save(choice):
            raise HTTPException(status_code=500, detail="the voice could not be saved")
        return choice

    async def gemini_key() -> tuple[str | None, str]:
        """The key for a request made between talks, or (None, the `/health` code saying why not)."""
        status = await readiness.health(config, state)
        if status["status"] != "ready" or state.key is None:
            return None, status["missing"][0] if status["missing"] else "gemini_down"
        return state.key, ""

    add_past_talk_routes(app, history, talk_reviews, gemini_key)

    return app

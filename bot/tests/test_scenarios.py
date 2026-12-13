"""The practice scenarios: the list, each part's prompt, the choice on the offer (spec 0010)."""

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from tutor_bot import gemini, readiness, server
from tutor_bot.config import Config
from tutor_bot.persona import PERSONA_V5, persona_prompt
from tutor_bot.scenarios import (
    FREE_TALK,
    ROLE_PLAY_RULES,
    SCENARIOS,
    scenario_choices,
    scenario_for,
    unknown_scenario_detail,
)
from tutor_bot.voices import VoiceChoice

PARTS = SCENARIOS[1:]
ABOUT = "About you: you are an American who lives in Chicago and works in a small bakery."
CONFIG = Config(port=7999, token="tok")


def test_the_five_are_listed_in_order_free_talk_first():
    assert scenario_choices() == [
        {"id": "free_talk", "name": "Free talk", "tag": "free talk"},
        {"id": "job_interview", "name": "Job interview", "tag": "interview"},
        {"id": "work_meeting", "name": "Work meeting", "tag": "meeting"},
        {"id": "small_talk", "name": "Small talk", "tag": "small talk"},
        {"id": "cafe_order", "name": "Ordering at a café", "tag": "café"},
    ]


def test_free_talk_keeps_the_prompt_and_greeting_it_had():
    assert FREE_TALK.scene is None
    assert persona_prompt(FREE_TALK.scene) == PERSONA_V5
    assert FREE_TALK.opening == "Greet me in one short sentence and ask how my day is going."
    assert PERSONA_V5.split("\n\n")[1].startswith(ABOUT)


@pytest.mark.parametrize("scenario", PARTS, ids=lambda s: s.id)
def test_a_scene_takes_the_place_of_about_you_and_keeps_every_rule(scenario):
    prompt = persona_prompt(scenario.scene)
    intro, _about, rules = PERSONA_V5.split("\n\n", 2)
    assert prompt == f"{intro}\n\n{scenario.scene}\n\n{rules}"
    assert scenario.scene is not None and scenario.scene.startswith("The scene: ")
    assert scenario.scene.endswith(f"\n\n{ROLE_PLAY_RULES}")
    assert "About you:" not in prompt
    assert scenario.opening.startswith("Start the ")


def test_only_small_talk_keeps_sams_own_life():
    with_bakery = [s.id for s in PARTS if "works in a small bakery" in persona_prompt(s.scene)]
    assert with_bakery == ["small_talk"]
    assert "an American who lives in Chicago" in persona_prompt(SCENARIOS[3].scene)


@pytest.mark.parametrize(
    ("request_data", "expected"),
    [
        (None, "free_talk"),
        ({}, "free_talk"),
        ({"voice": "Puck"}, "free_talk"),
        ({"scenario": "cafe_order", "voice": "Puck"}, "cafe_order"),
        *[({"scenario": s.id}, s.id) for s in SCENARIOS],
    ],
)
def test_scenario_for_a_known_or_absent_choice(request_data, expected):
    chosen = scenario_for(request_data)
    assert chosen is not None and chosen.id == expected


@pytest.mark.parametrize(
    "request_data",
    [{"scenario": "nope"}, {"scenario": None}, {"scenario": ["cafe_order"]}, {"scenario": ""}, "cafe_order", [], 0],
)
def test_scenario_for_an_unknown_id_or_a_wrong_shape(request_data):
    assert scenario_for(request_data) is None


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)
def test_a_talk_is_built_and_saved_with_its_scenario(scenario):
    service = gemini.gemini_service(CONFIG, "k", scenario, voice=VoiceChoice("Kore", "en-US", "Kore"))
    assert service._settings.system_instruction == persona_prompt(scenario.scene)
    meta = gemini.session_meta(CONFIG, 0.0, scenario, voice=VoiceChoice("Kore", "en-US", "Kore"))
    assert (meta.scenario_id, meta.scenario_name, meta.prompt) == (scenario.id, scenario.name, "persona_v5")


@pytest.fixture
def bot(monkeypatch):
    """The bot's HTTP app with a ready key, recording each talk's scenario instead of starting one."""
    talks: list[str] = []

    async def ready(_config, state):
        state.key = "k"
        return {"status": "ready", "missing": [], "fix": None}

    async def run_session(*args, **_kwargs):
        talks.append(args[-1].id)

    class Handler(server.SmallWebRTCRequestHandler):
        async def handle_web_request(self, request, webrtc_connection_callback):
            await webrtc_connection_callback(None)
            return {"sdp": "a", "type": "answer", "pc_id": "p"}

    monkeypatch.setattr(readiness, "health", ready)
    monkeypatch.setattr(server, "run_session", run_session)
    monkeypatch.setattr(server, "SmallWebRTCRequestHandler", Handler)
    with TestClient(server.create_app(CONFIG), base_url="http://127.0.0.1:7999") as client:
        client.headers["authorization"] = "Bearer tok"
        yield client, talks


def test_health_lists_the_scenarios(bot):
    client, _talks = bot
    assert client.get("/health").json()["scenarios"] == scenario_choices()


@pytest.mark.parametrize(
    ("extra", "expected"),
    [({}, "free_talk"), ({"requestData": {"scenario": "work_meeting"}}, "work_meeting")],
)
def test_the_offers_scenario_reaches_the_talk(bot, extra, expected):
    client, talks = bot
    assert client.post("/api/offer", json={"sdp": "x", "type": "offer", **extra}).status_code == 200
    client.get("/health")  # let the talk's task run
    assert talks == [expected]


def test_an_unknown_scenario_is_refused_and_no_talk_starts(bot):
    client, talks = bot
    response = client.post("/api/offer", json={"sdp": "x", "type": "offer", "requestData": {"scenario": "nope"}})
    assert response.status_code == 422
    assert response.json() == {"detail": unknown_scenario_detail()}
    assert unknown_scenario_detail() == (
        "unknown scenario; use one of: free_talk, job_interview, work_meeting, small_talk, cafe_order"
    )
    client.get("/health")
    assert talks == []


def test_small_talk_and_free_talk_live_where_the_voice_is_from():
    for scene in (None, scenario_for({"scenario": "small_talk"}).scene):  # pyright: ignore[reportOptionalMemberAccess]
        british = persona_prompt(scene, "en-GB")
        assert "a British person who lives in London" in british
        assert "an American who lives in Chicago" not in british


class FakeConnection:
    """A talk's WebRTC connection as the offer route sees it: connected or not, and closable."""

    def __init__(self, connected: bool):
        self.connected = connected
        self.closed = asyncio.Event()
        self.cancelled = False

    def is_connected(self) -> bool:
        return self.connected


@pytest.fixture(params=["closes", "stuck"])
def two_talks(monkeypatch, request):
    """The HTTP app where each talk runs until its connection closes, or, when stuck, until it is cancelled."""
    connections: list[FakeConnection] = []
    ended: list[FakeConnection] = []
    talks = {"connected": False, "began": False, "gone": False}

    async def ready(_config, state):
        state.key = "k"
        return {"status": "ready", "missing": [], "fix": None}

    async def run_session(connection, *_args, on_ready, on_gone, **_kwargs):
        if talks["began"]:
            on_ready()
        if talks["gone"]:
            on_gone()
        try:
            await (asyncio.Event() if request.param == "stuck" else connection.closed).wait()
        except asyncio.CancelledError:
            connection.cancelled = True
            raise
        finally:
            ended.append(connection)

    class Handler(server.SmallWebRTCRequestHandler):
        async def handle_web_request(self, request, webrtc_connection_callback):
            connections.append(FakeConnection(talks["connected"]))
            await webrtc_connection_callback(connections[-1])
            return {"sdp": "a", "type": "answer", "pc_id": str(len(connections))}

        async def close(self):
            for connection in connections:
                connection.closed.set()

    monkeypatch.setattr(readiness, "health", ready)
    monkeypatch.setattr(server, "run_session", run_session)
    monkeypatch.setattr(server, "SmallWebRTCRequestHandler", Handler)
    monkeypatch.setattr(server, "ABANDONED_CLOSE_SECS", 0.2)
    with TestClient(server.create_app(CONFIG), base_url="http://127.0.0.1:7999") as client:
        client.headers["authorization"] = "Bearer tok"
        yield client, connections, ended, talks


def wait_until(done) -> None:
    """Give the app's event loop, on its own thread, a moment to finish what an offer started."""
    deadline = time.monotonic() + 2
    while not done() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert done()


def test_a_talk_that_never_began_gives_way_to_the_next(two_talks):
    client, connections, ended, _ = two_talks
    offer = {"sdp": "x", "type": "offer"}
    assert client.post("/api/offer", json=offer).status_code == 200
    assert client.post("/api/offer", json=offer).status_code == 200
    wait_until(lambda: ended == [connections[0]])


@pytest.mark.parametrize("state", ["connected", "began"])
def test_a_talk_the_window_is_in_refuses_a_second_one(two_talks, state):
    client, connections, ended, talks = two_talks
    offer = {"sdp": "x", "type": "offer"}
    talks[state] = True
    assert client.post("/api/offer", json=offer).status_code == 200
    assert client.post("/api/offer", json=offer).status_code == 409
    assert (len(connections), ended) == (1, [])


def test_a_stopped_talk_still_saving_does_not_delay_the_next_and_is_not_cancelled(two_talks):
    client, connections, _, talks = two_talks
    offer = {"sdp": "x", "type": "offer"}
    # Stopped, yet its connection still reads as alive for a few seconds after the last ping.
    talks.update(connected=True, began=True, gone=True)
    assert client.post("/api/offer", json=offer).status_code == 200
    assert client.post("/api/offer", json=offer).status_code == 200
    time.sleep(0.4)  # past the close allowance the fixture sets
    assert not connections[0].cancelled


def test_two_offers_at_once_both_get_through(two_talks):
    # Cancel and Start again while the first offer is still making room: the newest one must not be refused.
    client, connections, ended, _ = two_talks
    offer = {"sdp": "x", "type": "offer"}
    assert client.post("/api/offer", json=offer).status_code == 200
    with ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(lambda _: client.post("/api/offer", json=offer).status_code, range(2)))
    assert codes == [200, 200]
    wait_until(lambda: ended == connections[:2])

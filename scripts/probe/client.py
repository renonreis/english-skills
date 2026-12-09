"""Play a WAV into the bot over WebRTC, the way the window does.

Like the window, it sends the RTVI `client-ready` message once the data
channel opens: the bot greets on it, and Gemini Live takes mic audio only
after that first context (spec 0004, AC-13).

Usage: client.py PORT TOKEN SECONDS WAV
"""

import asyncio
import json
import sys
import uuid

import httpx
from aiortc import RTCPeerConnection, RTCSessionDescription
from aiortc.contrib.media import MediaBlackhole, MediaPlayer


async def main(port: int, token: str, secs: float, wav: str) -> None:
    pc = RTCPeerConnection()
    audio = MediaPlayer(wav).audio
    assert audio is not None, f"{wav} has no audio track"
    pc.addTrack(audio)
    pc.addTransceiver("video", direction="recvonly")
    sink = MediaBlackhole()
    pc.on("track", sink.addTrack)
    channel = pc.createDataChannel("chat")

    @channel.on("open")
    def on_open():
        ready = {"label": "rtvi-ai", "type": "client-ready", "id": uuid.uuid4().hex[:8], "data": {"version": "2.4.0"}}
        channel.send(json.dumps(ready))

    await pc.setLocalDescription(await pc.createOffer())
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"http://127.0.0.1:{port}/api/offer",
            json={"sdp": pc.localDescription.sdp, "type": "offer"},
            headers={"Authorization": f"Bearer {token}"},
        )
        r.raise_for_status()
        answer = r.json()
    await pc.setRemoteDescription(RTCSessionDescription(answer["sdp"], answer["type"]))
    await sink.start()
    await asyncio.sleep(secs)
    await pc.close()


asyncio.run(main(int(sys.argv[1]), sys.argv[2], float(sys.argv[3]), sys.argv[4]))

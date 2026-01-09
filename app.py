import asyncio
import base64
import binascii
import json
import inspect
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import websockets

load_dotenv(override=True)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_REALTIME_MODEL = os.getenv(
    "OPENAI_REALTIME_MODEL", "gpt-4o-realtime-preview"
)
OPENAI_REALTIME_VOICE = os.getenv("OPENAI_REALTIME_VOICE", "alloy")
OPENAI_REALTIME_INPUT_FORMAT = os.getenv("OPENAI_REALTIME_INPUT_FORMAT", "pcm16")
OPENAI_REALTIME_OUTPUT_FORMAT = os.getenv("OPENAI_REALTIME_OUTPUT_FORMAT", "pcm16")
OPENAI_REALTIME_INSTRUCTIONS = os.getenv("OPENAI_REALTIME_INSTRUCTIONS")
OPENAI_REALTIME_TRANSCRIPTION_MODEL = os.getenv(
    "OPENAI_REALTIME_TRANSCRIPTION_MODEL", "gpt-4o-mini-transcribe"
)

OPENAI_REALTIME_URL = (
    f"wss://api.openai.com/v1/realtime?model={OPENAI_REALTIME_MODEL}"
)

BASE_DIR = Path(__file__).resolve().parent
INDEX_HTML = BASE_DIR / "static" / "index.html"

app = FastAPI()
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

STATS: dict[str, int] = {
    "client_connections": 0,
    "client_disconnects": 0,
    "client_messages": 0,
    "client_audio_bytes": 0,
    "openai_messages": 0,
    "openai_connects": 0,
    "openai_connect_errors": 0,
}


def _bump(key: str, amount: int = 1) -> None:
    STATS[key] = STATS.get(key, 0) + amount


def _log(event: str, detail: str) -> None:
    print(f"[realtime] {event}: {detail}")


def _connect_openai():
    headers = _realtime_headers()
    params: dict[str, object] = {
        "ping_interval": 20,
        "ping_timeout": 20,
    }
    signature = inspect.signature(websockets.connect)
    if "additional_headers" in signature.parameters:
        params["additional_headers"] = headers
    else:
        params["extra_headers"] = headers
    _bump("openai_connects")
    return websockets.connect(OPENAI_REALTIME_URL, **params)


async def _send_client_error(ws: WebSocket, message: str) -> None:
    payload = {"type": "error", "error": {"message": message}}
    try:
        await ws.send_text(json.dumps(payload))
    except Exception:
        pass


def _realtime_headers() -> dict[str, str]:
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is not set")
    return {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "OpenAI-Beta": "realtime=v1",
    }


async def _init_session(openai_ws) -> None:
    session = {
        "type": "session.update",
        "session": {
            "modalities": ["audio", "text"],
            "voice": OPENAI_REALTIME_VOICE,
            "input_audio_format": OPENAI_REALTIME_INPUT_FORMAT,
            "output_audio_format": OPENAI_REALTIME_OUTPUT_FORMAT,
            "turn_detection": {"type": "server_vad"},
            "input_audio_transcription": {
                "model": OPENAI_REALTIME_TRANSCRIPTION_MODEL
            },
        },
    }
    if OPENAI_REALTIME_INSTRUCTIONS:
        session["session"]["instructions"] = OPENAI_REALTIME_INSTRUCTIONS
    await openai_ws.send(json.dumps(session))


async def _client_to_openai(client_ws: WebSocket, openai_ws) -> None:
    while True:
        message = await client_ws.receive()
        if message["type"] == "websocket.disconnect":
            _log("client", "disconnect")
            break

        text_data = message.get("text")
        if text_data is not None:
            _bump("client_messages")
            event_type = "text"
            payload = None
            try:
                payload = json.loads(text_data)
                event_type = payload.get("type", "text")
            except json.JSONDecodeError:
                payload = None
            _log("client", f"text {event_type}")
            if payload and event_type == "client.hello":
                continue
            if payload and event_type == "input_audio_buffer.append":
                audio = payload.get("audio")
                if isinstance(audio, str) and audio:
                    try:
                        audio_bytes = len(base64.b64decode(audio))
                    except (ValueError, binascii.Error):
                        audio_bytes = 0
                    if audio_bytes:
                        _bump("client_audio_bytes", audio_bytes)
            await openai_ws.send(text_data)
            continue

        bytes_data = message.get("bytes")
        if bytes_data:
            _bump("client_messages")
            _bump("client_audio_bytes", len(bytes_data))
            _log("client", f"bytes {len(bytes_data)}")
            audio_b64 = base64.b64encode(bytes_data).decode("ascii")
            event = {"type": "input_audio_buffer.append", "audio": audio_b64}
            await openai_ws.send(json.dumps(event))


async def _openai_to_client(client_ws: WebSocket, openai_ws) -> None:
    async for message in openai_ws:
        _bump("openai_messages")
        if isinstance(message, str):
            try:
                payload = json.loads(message)
                event_type = payload.get("type", "unknown")
            except json.JSONDecodeError:
                event_type = "text"
            _log("openai", event_type)
        else:
            _log("openai", "bytes")
        if isinstance(message, bytes):
            await client_ws.send_bytes(message)
        else:
            await client_ws.send_text(message)


async def _handle_realtime(websocket: WebSocket) -> None:
    await websocket.accept()
    _bump("client_connections")

    try:
        _log("client", "connected")
        try:
            openai_ctx = _connect_openai()
        except Exception as exc:
            _bump("openai_connect_errors")
            _log("error", str(exc))
            await _send_client_error(websocket, str(exc))
            await websocket.close(code=1011)
            return
        async with openai_ctx as openai_ws:
            await _init_session(openai_ws)

            client_task = asyncio.create_task(_client_to_openai(websocket, openai_ws))
            openai_task = asyncio.create_task(_openai_to_client(websocket, openai_ws))

            done, pending = await asyncio.wait(
                {client_task, openai_task},
                return_when=asyncio.FIRST_EXCEPTION,
            )
            for task in pending:
                task.cancel()
            for task in done:
                if task.exception():
                    raise task.exception()
    except WebSocketDisconnect:
        _log("client", "disconnected")
        _bump("client_disconnects")
        return
    except Exception as exc:
        _log("error", str(exc))
        await websocket.close(code=1011)


@app.websocket("/realtime")
async def realtime_bridge(websocket: WebSocket) -> None:
    await _handle_realtime(websocket)


@app.websocket("/ws")
async def realtime_ws(websocket: WebSocket) -> None:
    await _handle_realtime(websocket)


@app.get("/")
async def root() -> FileResponse:
    return FileResponse(INDEX_HTML)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/stats")
async def stats() -> dict[str, int]:
    return dict(STATS)

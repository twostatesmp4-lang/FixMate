import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

from fastapi import FastAPI, WebSocket
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types

import fixmate_agent as agent

# Two modes, chosen in .env:
#  - AI Studio key (free):  GEMINI_API_KEY=...
#  - Vertex AI (uses your Google Cloud credits): USE_VERTEX=true, GOOGLE_CLOUD_PROJECT=..., GOOGLE_CLOUD_LOCATION=global
# If a model name is rejected, copy the current Live model name from AI Studio / Vertex AI and set LIVE_MODEL in .env.
USE_VERTEX = os.getenv("USE_VERTEX", "").lower() in ("1", "true", "yes")
if USE_VERTEX:
    client = genai.Client(
        vertexai=True,
        project=os.environ["GOOGLE_CLOUD_PROJECT"],
        location=os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
    )
    MODEL = os.getenv("LIVE_MODEL", "gemini-live-2.5-flash-preview-native-audio-09-2025")
else:
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    MODEL = os.getenv("LIVE_MODEL", "gemini-3.8-live")
print(f"FixMate using {'Vertex AI' if USE_VERTEX else 'AI Studio key'} with model {MODEL}")
app = FastAPI()


def build_config() -> types.LiveConnectConfig:
    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=agent.SYSTEM_PROMPT,
        tools=[types.Tool(function_declarations=agent.FUNCTION_DECLARATIONS)],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    state = {}  # this conversation's memory: plan, current step, draft log
    try:
        async with client.aio.live.connect(model=MODEL, config=build_config()) as session:

            async def from_browser():
                while True:
                    msg = await ws.receive()
                    if msg["type"] == "websocket.disconnect":
                        return
                    data = msg.get("bytes")
                    if data:
                        await session.send_realtime_input(
                            audio=types.Blob(data=data, mime_type="audio/pcm;rate=16000")
                        )

            async def to_browser():
                while True:
                    async for resp in session.receive():
                        sc = resp.server_content
                        if sc:
                            if sc.interrupted:
                                await ws.send_json({"type": "interrupted"})
                            if sc.model_turn:
                                for part in sc.model_turn.parts or []:
                                    if part.inline_data and part.inline_data.data:
                                        await ws.send_bytes(part.inline_data.data)
                            if sc.input_transcription and sc.input_transcription.text:
                                await ws.send_json({"type": "user", "text": sc.input_transcription.text})
                            if sc.output_transcription and sc.output_transcription.text:
                                await ws.send_json({"type": "agent", "text": sc.output_transcription.text})
                            if sc.turn_complete:
                                await ws.send_json({"type": "turn_complete"})
                        if resp.tool_call:
                            replies = []
                            for fc in resp.tool_call.function_calls:
                                args = dict(fc.args or {})
                                result = await asyncio.to_thread(agent.run_tool, fc.name, args, state)
                                await ws.send_json({"type": "tool", "name": fc.name, "args": args, "result": result})
                                replies.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": result}))
                            await session.send_tool_response(function_responses=replies)

            tasks = [asyncio.create_task(from_browser()), asyncio.create_task(to_browser())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            for t in done:
                if t.exception():
                    raise t.exception()
    except Exception as e:  # show problems (bad key, wrong model name) on screen
        try:
            await ws.send_json({"type": "error", "text": f"{type(e).__name__}: {e}"})
        except Exception:
            pass


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
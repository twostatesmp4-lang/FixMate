import asyncio
import base64
import json
import os
import time
from contextlib import AsyncExitStack
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

from fastapi import FastAPI, WebSocket
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types

import fixmate_agent as agent
import economics

# Three ways to connect, picked automatically from .env:
#  1. USE_VERTEX_KEY=true -> a Google Cloud console (Vertex AI) API key in GEMINI_API_KEY, billed to your credits
#  2. USE_VERTEX=true + GOOGLE_CLOUD_PROJECT -> Vertex AI with gcloud login (also what Cloud Run uses)
#  3. otherwise GEMINI_API_KEY is an AI Studio key (starts with "AIza" or the newer "AQ.")
# The app tries several voice model names in order and uses the first one that connects.
API_KEY = os.getenv("GEMINI_API_KEY", "")
USE_VERTEX = os.getenv("USE_VERTEX", "").lower() in ("1", "true", "yes")
_defaults = [
    "gemini-live-2.5-flash-native-audio",
    "gemini-3.8-live",
    "gemini-live-2.5-flash-preview-native-audio-09-2025",
    "gemini-2.5-flash-native-audio-preview-12-2025",
]
MODELS = ([os.environ["LIVE_MODEL"]] if os.getenv("LIVE_MODEL") else []) + _defaults

# CANDIDATES = every (label, client, model) we will try, in order, until one connects.
if USE_VERTEX:
    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    locations = [os.environ["GOOGLE_CLOUD_LOCATION"]] if os.getenv("GOOGLE_CLOUD_LOCATION") else ["us-central1", "global"]
    clients = [(loc, genai.Client(vertexai=True, project=project, location=loc)) for loc in locations]
    MODE = f"Vertex AI, project {project}, locations {locations}"
elif os.getenv("USE_VERTEX_KEY", "").lower() in ("1", "true", "yes"):
    clients = [("vertex-key", genai.Client(vertexai=True, api_key=API_KEY))]
    MODE = "Google Cloud API key (Vertex AI, uses your credits)"
else:
    clients = [("ai-studio", genai.Client(api_key=API_KEY))]
    MODE = "AI Studio key"
import agent_tools
agent_tools.PLAN_CLIENT = clients[0][1]
CANDIDATES = [(f"{label}/{m}", c, m) for label, c in clients for m in MODELS]
print(f"FixMate using {MODE}. Will try {len(CANDIDATES)} model/location combinations.", flush=True)
app = FastAPI()


VOICE = os.getenv("VOICE_NAME", "Charon")  # pinned so the voice does not change mid-conversation
LANGS = {"en": "English", "hi": "Hindi (Devanagari script)", "gu": "Gujarati", "mr": "Marathi", "ta": "Tamil", "bn": "Bengali"}


def lang_rule(lang: str) -> str:
    if lang in LANGS:
        return (f"\n\nFIXED LANGUAGE: the technician chose {LANGS[lang]}. ALWAYS speak and reply in {LANGS[lang]}, "
                "even if their words sound like another language. Never switch. Keep error codes, part names and model numbers exactly as written. "
                "Write search_manual queries in English.")
    return ("\n\nLANGUAGE: reply in the language of the technician's MOST RECENT sentence only. Do not carry over a language from earlier turns. "
            "Two people may take turns and switch language every sentence: always follow the latest sentence. Hindi (Devanagari) and Gujarati are different languages: if unsure which, use Hindi or Hinglish. "
            "Always write search_manual queries in English, e.g. 'E04 error LG'.")


def build_config(compress: bool = True, lang: str = "", resume: str = "") -> types.LiveConnectConfig:
    extra = {}
    if compress:  # lets audio+video sessions run longer than the default short limit
        extra["context_window_compression"] = types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow())
    return types.LiveConnectConfig(
        **extra,
        response_modalities=["AUDIO"],
        system_instruction=agent.SYSTEM_PROMPT + lang_rule(lang) + resume,
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE))),
        tools=[types.Tool(function_declarations=agent.FUNCTION_DECLARATIONS)],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )


SESSIONS: dict = {}  # job memory kept across stop/start, language change and dropped connections


def get_state(sid: str) -> dict:
    now = time.time()
    for k in [k for k, v in SESSIONS.items() if now - v.get("seen", now) > 6 * 3600]:
        SESSIONS.pop(k, None)
    st = SESSIONS.get(sid) if sid else None
    if st is None or st.get("closed"):  # unknown id, or the last job was finished: start a fresh job
        st = {"t0": now}
        if sid:
            SESSIONS[sid] = st
    st["seen"] = now
    return st


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket, lang: str = "", sid: str = ""):
    await ws.accept()
    state = get_state(sid)  # this job's memory: plan, step, draft log, timer
    state["lang_name"] = LANGS.get(lang, "English")
    resume = agent.resume_note(state)
    print(f"[FixMate] voice={VOICE} lang={lang or 'auto'}", flush=True)
    print(f"[FixMate] session sid={sid[:8]!r} resume={'yes' if resume else 'no'}", flush=True)
    try:
        async with AsyncExitStack() as stack:
            session, last_err = None, None
            for label, cl, model_name in CANDIDATES:
                for compress in (True, False):
                    try:
                        session = await stack.enter_async_context(
                            cl.aio.live.connect(model=model_name, config=build_config(compress, lang, resume))
                        )
                        print(f"[FixMate] connected with {label} (compression={compress})", flush=True)
                        break
                    except Exception as e:
                        last_err = e
                        print(f"[FixMate] {label} compression={compress} failed: {e}", flush=True)
                if session is not None:
                    break
            if session is None:
                raise RuntimeError(f"No voice model worked. Last error: {last_err}. Tried {len(CANDIDATES)} combinations.")

            nv = [0]

            async def from_browser():
                n = 0
                while True:
                    msg = await ws.receive()
                    if msg["type"] == "websocket.disconnect":
                        print(f"[FixMate] browser disconnected after {n} audio chunks", flush=True)
                        return
                    txt = msg.get("text")
                    if txt:  # camera frames arrive as small JSON text messages
                        try:
                            j = json.loads(txt)
                            if j.get("type") == "video" and j.get("data"):
                                nv[0] += 1
                                if nv[0] in (1, 10) or nv[0] % 60 == 0:
                                    print(f"[FixMate] camera frames received: {nv[0]}", flush=True)
                                await session.send_realtime_input(
                                    video=types.Blob(data=base64.b64decode(j["data"]), mime_type="image/jpeg")
                                )
                        except Exception as e:
                            print(f"[FixMate] bad video frame: {e}", flush=True)
                        continue
                    data = msg.get("bytes")
                    if data:
                        n += 1
                        if n in (1, 10, 50) or n % 250 == 0:
                            print(f"[FixMate] audio chunks received from browser: {n} (last size {len(data)} bytes)", flush=True)
                        await session.send_realtime_input(
                            audio=types.Blob(data=data, mime_type="audio/pcm;rate=16000")
                        )

            async def to_browser():
                n_resp = 0
                while True:
                    async for resp in session.receive():
                        n_resp += 1
                        if n_resp <= 25:
                            kinds = [k for k in ("setup_complete", "server_content", "tool_call", "go_away", "usage_metadata")
                                     if getattr(resp, k, None)]
                            sc_ = resp.server_content
                            if sc_:
                                kinds += ["sc." + k for k in ("model_turn", "interrupted", "turn_complete", "input_transcription", "output_transcription")
                                          if getattr(sc_, k, None)]
                            print(f"[FixMate] gemini message #{n_resp}: {kinds}", flush=True)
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
        print(f"[FixMate] session error: {type(e).__name__}: {e}", flush=True)
        try:
            await ws.send_json({"type": "error", "text": f"{type(e).__name__}: {e}"})
        except Exception:
            pass


@app.get("/api/economics")
def economics_endpoint(seconds: float = 600):
    return economics.compute(seconds)


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
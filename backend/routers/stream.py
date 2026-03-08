"""Stream API: real-time pipeline via Gemini Live API."""
import asyncio
import base64
import json
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from analysis.gemini_live import GeminiLiveSession, _extract_json
from context import ChromaContextService
from outputs.lyria_realtime import build_soundscape_prompt, lyria_session, stream_lyria_audio
from outputs.nano_banana import generate_context_card
from config import config
from outputs.gemini_tts import synthesize_speech_base64 as gemini_synthesize_speech_base64
from outputs.elevenlabs_tts import synthesize_speech_base64 as elevenlabs_synthesize_speech_base64
from pipeline import run_pipeline
from state import active_sessions

router = APIRouter()
_context_services: dict[str, ChromaContextService] = {}


def _get_ctx(session_id: str) -> ChromaContextService:
    if session_id not in _context_services:
        _context_services[session_id] = ChromaContextService()
    return _context_services[session_id]


@router.get("/status")
def stream_status():
    return {"message": "WS /api/stream/ws/live for real-time screen capture pipeline."}


@router.get("/tts-check")
async def tts_check():
    """Check ElevenLabs connection. Returns whether key is set and if a test synthesis succeeds."""
    if not config.ELEVENLABS_API_KEY:
        return {
            "elevenlabs_configured": False,
            "elevenlabs_ok": False,
            "error": "ELEVENLABS_API_KEY not set in .env.local",
        }
    try:
        audio_b64 = await elevenlabs_synthesize_speech_base64("One.")
        if audio_b64:
            return {"elevenlabs_configured": True, "elevenlabs_ok": True, "error": None}
        return {
            "elevenlabs_configured": True,
            "elevenlabs_ok": False,
            "error": "ElevenLabs returned no audio. Check server logs for HTTP/connection errors.",
        }
    except Exception as e:
        return {
            "elevenlabs_configured": True,
            "elevenlabs_ok": False,
            "error": str(e),
        }


@router.websocket("/ws/live")
async def live_screen_websocket(websocket: WebSocket):
    """
    Real-time pipeline using Gemini Live API.

    Client sends: {"image_base64": "...", "frame_index": 0, "timestamp": 1.0}

    Server sends back two kinds of messages:
      1. {"type": "narration_token", "token": "..."} — streamed as tokens arrive
      2. {"type": "narration_complete", "narration": "...", "soundscape": [...], "soundscape_prompt": "...", "context_cards": [...]}
      3. {"type": "context_card", "image": "data:..."} — arrives later, non-blocking
    """
    await websocket.accept()
    session_id = uuid.uuid4().hex
    ctx = _get_ctx(session_id)
    recent_context = ""
    current_theme = ""
    narration_counter = 0
    live = GeminiLiveSession()
    frame_queue: asyncio.Queue = asyncio.Queue(maxsize=2)
    stop_event = asyncio.Event()

    # Music only after analyzing across frames and understanding the video
    theme_ready_event = asyncio.Event()
    confirmed_theme: list[str] = [""]
    lyria_task_holder: list[asyncio.Task | None] = [None]

    card_tasks: list[asyncio.Task] = []
    lyria_ref = [None]  # set_prompts when Lyria is active

    async def lyria_worker():
        async with lyria_session() as (session, set_prompts):
            lyria_ref[0] = set_prompts
            if session is None:
                return
            # Start with the theme we derived from multi-frame analysis (not empty placeholder)
            await set_prompts(confirmed_theme[0] or "", [])
            async def send_chunk(b64, sr, ch):
                if not stop_event.is_set():
                    await websocket.send_json({
                        "type": "soundscape_audio",
                        "audio_base64": b64,
                        "sample_rate": sr,
                        "channels": ch,
                    })
            await stream_lyria_audio(session, send_chunk, stop_event)
        lyria_ref[0] = None

    async def run_lyria_when_ready():
        await theme_ready_event.wait()
        if stop_event.is_set():
            return
        t = asyncio.create_task(lyria_worker())
        lyria_task_holder[0] = t
        try:
            await t
        except asyncio.CancelledError:
            pass

    lyria_starter_task = asyncio.create_task(run_lyria_when_ready())

    async def receiver():
        try:
            while not stop_event.is_set():
                data = await websocket.receive_json()
                if data.get("type") == "stop":
                    stop_event.set()
                    break
                # Always replace what's in queue — latest frame wins
                while not frame_queue.empty():
                    try:
                        frame_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                await frame_queue.put(data)
        except (WebSocketDisconnect, Exception):
            stop_event.set()

    async def generate_card_bg(spec: str):
        """Generate context card in background, send when ready."""
        try:
            img = await generate_context_card(spec)
            if img and not stop_event.is_set():
                await websocket.send_json({"type": "context_card", "image": img, "spec": spec})
        except Exception:
            pass

    async def generate_tts_bg(narration_text: str, narration_id: int):
        """Generate TTS audio in background (ElevenLabs if key set, else Gemini). Fallback to Gemini if ElevenLabs fails."""
        try:
            audio_b64 = None
            if config.ELEVENLABS_API_KEY:
                audio_b64 = await elevenlabs_synthesize_speech_base64(narration_text)
                if not audio_b64:
                    # ElevenLabs failed (e.g. rate limit, invalid key) — fall back to Gemini so we don't end up with browser TTS
                    print("[TTS] ElevenLabs returned no audio, using Gemini fallback")
                    audio_b64 = await gemini_synthesize_speech_base64(narration_text)
            else:
                print("[TTS] ELEVENLABS_API_KEY not set, using Gemini")
                audio_b64 = await gemini_synthesize_speech_base64(narration_text)
            if audio_b64 and not stop_event.is_set():
                await websocket.send_json({
                    "type": "narration_audio",
                    "narration_id": narration_id,
                    "audio_base64": audio_b64,
                    "format": "pcm",
                    "sample_rate": 24000,
                    "channels": 1,
                    "bit_depth": 16,
                })
        except Exception:
            pass

    async def processor():
        nonlocal recent_context, current_theme, narration_counter
        try:
            while not stop_event.is_set():
                try:
                    data = await asyncio.wait_for(frame_queue.get(), timeout=5.0)
                except asyncio.TimeoutError:
                    continue
                image_b64 = data.get("image_base64", "")
                timestamp_sec = data.get("timestamp", 0.0)
                fi = data.get("frame_index", 0)
                if not image_b64:
                    continue
                try:
                    image_bytes = base64.b64decode(image_b64)
                except Exception:
                    continue

                full_text = ""
                try:
                    async for token in live.analyze_frame_streaming(image_bytes, recent_context):
                        full_text += token
                        if not stop_event.is_set():
                            await websocket.send_json({"type": "narration_token", "token": token})
                except WebSocketDisconnect:
                    stop_event.set()
                    break
                except Exception as e:
                    try:
                        from analysis import analyze_frame
                        result = await asyncio.to_thread(analyze_frame, image_bytes, recent_context)
                        full_text = json.dumps({
                            "narration": result.narration,
                            "soundscape": result.soundscape,
                            "context_cards": result.context_cards,
                        })
                    except Exception:
                        full_text = json.dumps({"narration": f"[Error: {e}]", "soundscape": [], "context_cards": []})

                parsed = _extract_json(full_text)
                if not parsed:
                    parsed = {"narration": full_text[:300], "soundscape": [], "context_cards": []}

                narration = parsed.get("narration", "")
                soundscape = parsed.get("soundscape", [])
                context_cards = parsed.get("context_cards", [])
                soundscape_prompt = build_soundscape_prompt(soundscape)

                # Sticky theme: only update if Gemini provides one and it's genuinely different
                new_theme = parsed.get("theme", "")
                if new_theme and new_theme.lower() != current_theme.lower():
                    current_theme = new_theme

                # Steer Lyria RealTime with theme + frame soundscape cues (music + sounds)
                if lyria_ref[0]:
                    try:
                        await lyria_ref[0](current_theme or "", soundscape)
                    except Exception:
                        pass

                ctx.add(session_id, narration, soundscape, context_cards)
                recent_context = ctx.get_recent_context(session_id, last_n_seconds=30.0)

                narration_counter += 1
                nid = narration_counter

                # Only allow music after analyzing across frames and understanding the video
                if not theme_ready_event.is_set():
                    if (narration_counter >= 2 and (current_theme or "").strip()) or narration_counter >= 5:
                        confirmed_theme[0] = current_theme or ""
                        theme_ready_event.set()

                try:
                    await websocket.send_json({
                        "type": "narration_complete",
                        "narration_id": nid,
                        "narration": narration,
                        "soundscape": soundscape,
                        "soundscape_prompt": soundscape_prompt,
                        "context_cards": context_cards,
                        "theme": current_theme,
                        "timestamp_sec": timestamp_sec,
                        "frame_index": fi,
                    })
                except WebSocketDisconnect:
                    stop_event.set()
                    break

                if narration:
                    task = asyncio.create_task(generate_tts_bg(narration, nid))
                    card_tasks.append(task)
                if context_cards:
                    task = asyncio.create_task(generate_card_bg(context_cards[0]))
                    card_tasks.append(task)

        except Exception:
            stop_event.set()

    try:
        recv_task = asyncio.create_task(receiver())
        proc_task = asyncio.create_task(processor())
        await asyncio.gather(recv_task, proc_task, return_exceptions=True)
    finally:
        stop_event.set()
        lyria_starter_task.cancel()
        try:
            await lyria_starter_task
        except asyncio.CancelledError:
            pass
        if lyria_task_holder[0] is not None:
            lyria_task_holder[0].cancel()
            try:
                await lyria_task_holder[0]
            except asyncio.CancelledError:
                pass
        for t in card_tasks:
            t.cancel()
        await live.close()
        _context_services.pop(session_id, None)
        try:
            await websocket.close()
        except Exception:
            pass


@router.websocket("/ws/{session_id}")
async def pipeline_websocket(websocket: WebSocket, session_id: str):
    """File/URL session pipeline WebSocket (non-live, legacy)."""
    await websocket.accept()
    if session_id not in active_sessions:
        await websocket.send_json({"error": "session not found"})
        await websocket.close()
        return
    try:
        async for payload in run_pipeline(session_id):
            await websocket.send_json(payload)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.send_json({"error": str(e)})
        except Exception:
            pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass

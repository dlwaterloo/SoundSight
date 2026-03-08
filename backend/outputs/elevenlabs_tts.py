"""ElevenLabs TTS: human-like narration (optional, requires ELEVENLABS_API_KEY)."""
import asyncio
import base64
from typing import Optional

import httpx

from config import config

# Deep male narrator (Morgan Freeman–style). Brian: "Deep, Resonant and Comforting", great for narrations.
VOICE_ID = "nPczCjzI2devNBz1zQrb"
API_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
OUTPUT_FORMAT = "pcm_24000"  # 16-bit PCM 24kHz mono, same as Gemini for frontend
MODEL_ID = "eleven_multilingual_v2"


async def synthesize_speech(text: str) -> Optional[bytes]:
    """
    Generate speech with ElevenLabs. Returns raw PCM (24kHz, 16-bit, mono) or None.
    """
    if not text or not text.strip() or not config.ELEVENLABS_API_KEY:
        return None

    url = API_URL.format(voice_id=VOICE_ID)
    params = {"output_format": OUTPUT_FORMAT}
    payload = {
        "text": text,
        "model_id": MODEL_ID,
        "voice_settings": {
            "stability": 0.65,
            "similarity_boost": 0.85,
        },
    }

    try:
        def _post():
            with httpx.Client(timeout=30.0) as client:
                r = client.post(
                    url,
                    params=params,
                    json=payload,
                    headers={
                        "xi-api-key": config.ELEVENLABS_API_KEY,
                        "Content-Type": "application/json",
                    },
                )
                r.raise_for_status()
                return r.content

        body = await asyncio.to_thread(_post)
        return body if body else None
    except httpx.HTTPStatusError as e:
        status = e.response.status_code
        body_preview = (e.response.text or "")[:400]
        print(f"[ElevenLabs TTS] HTTP {status}: {body_preview}")
        if status == 401:
            if "unusual_activity" in body_preview.lower() or "free tier" in body_preview.lower():
                print("[ElevenLabs TTS] 401: Unusual activity / Free Tier disabled. Try: different network (no VPN), or upgrade to a paid plan.")
            else:
                print("[ElevenLabs TTS] Invalid or expired API key. Check ELEVENLABS_API_KEY in .env.local")
        elif status == 429:
            print("[ElevenLabs TTS] Rate limit or quota exceeded. Check your ElevenLabs plan.")
        elif status == 404:
            print("[ElevenLabs TTS] Voice or model not found. Voice ID may not be available on your plan.")
        return None
    except httpx.ConnectError as e:
        print(f"[ElevenLabs TTS] Connection error: {e}. Check network / firewall.")
        return None
    except Exception as e:
        print(f"[ElevenLabs TTS error] {type(e).__name__}: {e}")
        return None


async def synthesize_speech_base64(text: str) -> Optional[str]:
    """Return base64-encoded PCM for WebSocket transport."""
    pcm = await synthesize_speech(text)
    if pcm:
        return base64.b64encode(pcm).decode("ascii")
    return None

"""Gemini 2.5 TTS: natural-sounding speech from narration text."""
import asyncio
import base64
from typing import Optional

from google import genai
from google.genai import types

from config import config

# Pro TTS is tuned for audiobooks/narration with higher expressivity
TTS_MODEL = "gemini-2.5-pro-tts"
VOICE_NAME = "Callirrhoe"  # Pro narrator voice, better for long-form

# Style prompt aimed at reducing robotic tone: natural pauses, varied intonation, human-like flow
SPEECH_STYLE = (
    "You are a real person describing what you see, in a relaxed documentary style. "
    "Speak naturally with slight variations in pace and tone — not a flat, even delivery. "
    "Use brief pauses where a human would breathe. Sound warm and present, not like a machine. "
    "Do not over-enunciate or sound formal. Just say the following as you would if talking to a friend."
)


async def synthesize_speech(
    text: str,
    voice: str = VOICE_NAME,
    style: Optional[str] = None,
) -> Optional[bytes]:
    """
    Generate natural speech audio from text using Gemini TTS.

    Returns raw PCM audio (24kHz, 16-bit, mono) as bytes, or None on failure.
    """
    if not text or not text.strip():
        return None

    prompt_style = style or SPEECH_STYLE
    prompt = f"{prompt_style}: {text}"

    client = genai.Client(api_key=config.GEMINI_API_KEY)
    try:
        response = await asyncio.to_thread(
            client.models.generate_content,
            model=TTS_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(
                            voice_name=voice,
                        )
                    )
                ),
            ),
        )
        audio_data = response.candidates[0].content.parts[0].inline_data.data
        return audio_data
    except Exception as e:
        # Fallback to Flash if Pro model is not available (e.g. region or API tier)
        if "404" in str(e) or "not found" in str(e).lower():
            try:
                response = await asyncio.to_thread(
                    client.models.generate_content,
                    model="gemini-2.5-flash-preview-tts",
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_modalities=["AUDIO"],
                        speech_config=types.SpeechConfig(
                            voice_config=types.VoiceConfig(
                                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                    voice_name="Kore",
                                )
                            )
                        ),
                    ),
                )
                audio_data = response.candidates[0].content.parts[0].inline_data.data
                return audio_data
            except Exception as e2:
                print(f"[Gemini TTS fallback error] {e2}")
                return None
        print(f"[Gemini TTS error] {e}")
        return None


async def synthesize_speech_base64(
    text: str,
    voice: str = VOICE_NAME,
    style: Optional[str] = None,
) -> Optional[str]:
    """Generate speech and return as base64-encoded PCM string for WebSocket transport."""
    pcm = await synthesize_speech(text, voice, style)
    if pcm:
        return base64.b64encode(pcm).decode("ascii")
    return None

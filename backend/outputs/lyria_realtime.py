"""Lyria RealTime: real-time music + soundscape from theme and frame cues."""
import asyncio
import base64
import contextlib
from typing import AsyncIterator, Optional

from google import genai
from google.genai import types

from config import config

LYRIA_MODEL = "models/lyria-realtime-exp"


def build_weighted_prompts(theme: str, soundscape_cues: list[str]) -> list[types.WeightedPrompt]:
    """
    Real-time Lyria prompts only: theme (from video) + frame cues (from image).
    No examples, no predefined sounds or music — Lyria generates from these alone.
    """
    prompts = []
    if theme and theme.strip():
        prompts.append(types.WeightedPrompt(text=theme.strip(), weight=1.5))
    if soundscape_cues:
        combined = ", ".join(soundscape_cues[:4])
        prompts.append(types.WeightedPrompt(text=combined, weight=1.0))
    if not prompts:
        prompts.append(types.WeightedPrompt(text="music and sounds", weight=1.0))
    return prompts


def build_soundscape_prompt(soundscape_cues: list[str]) -> str:
    """Display string for UI from real-time cues only (no predefined text)."""
    if not soundscape_cues:
        return ""
    return ", ".join(soundscape_cues[:4])


@contextlib.asynccontextmanager
async def lyria_session():
    """
    Connect to Lyria RealTime. Yields (session, set_prompts_func).
    Uses v1alpha API for experimental Lyria model.
    """
    if not config.GEMINI_API_KEY:
        yield None, None
        return

    client = genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=types.HttpOptions(api_version="v1alpha"),
    )

    try:
        async with client.aio.live.music.connect(model=LYRIA_MODEL) as session:
            async def set_prompts(theme: str, soundscape_cues: list[str]) -> None:
                prompts = build_weighted_prompts(theme, soundscape_cues)
                await session.set_weighted_prompts(prompts=prompts)

            await session.set_music_generation_config(
                config=types.LiveMusicGenerationConfig(
                    bpm=85,
                    temperature=0.9,
                    density=0.4,
                    brightness=0.5,
                )
            )
            await session.play()
            yield session, set_prompts
    except Exception as e:
        print(f"[Lyria] connect error: {e}")
        yield None, None


async def stream_lyria_audio(
    session,
    send_chunk_cb,
    stop_event: asyncio.Event,
) -> None:
    """
    Receive audio chunks from Lyria and send them to the client via send_chunk_cb.
    send_chunk_cb is async (audio_base64: str, sample_rate: int, channels: int) -> None.
    """
    if session is None:
        return
    try:
        async for message in session.receive():
            if stop_event.is_set():
                break
            if not getattr(message, "server_content", None):
                continue
            sc = message.server_content
            if not getattr(sc, "audio_chunks", None):
                continue
            for chunk in sc.audio_chunks:
                if stop_event.is_set():
                    break
                data = getattr(chunk, "data", None)
                if not data:
                    continue
                b64 = base64.b64encode(data).decode("ascii")
                await send_chunk_cb(b64, 48000, 2)
    except asyncio.CancelledError:
        pass
    except Exception as e:
        print(f"[Lyria] stream error: {e}")

"""Gemini Live API: persistent session for real-time frame analysis with streaming text."""
import asyncio
import json
import re
from typing import AsyncIterator, Optional

from google import genai
from google.genai import types

from config import config

SYSTEM_INSTRUCTION = """You are a real-time accessibility narrator for live video content. Every time you receive a new video frame, respond IMMEDIATELY with a JSON object. Be fast and concise.

Output exactly this JSON format, nothing else:
{"narration":"1 sentence: what a sighted person notices first","soundscape":["cue1","cue2"],"theme":"2-3 word video genre","context_cards":["high-contrast card spec"]}

Rules:
- narration: ONE short sentence, present tense, what matters most IN THE CONTENT. Write narration that flows naturally from the previous narration — like a continuous documentary voiceover. Do NOT repeat yourself.
- soundscape: Generate 1-3 short sound or atmosphere cues for THIS frame only, in real time from the image. Use your own words only; no predefined list. Each cue is a few words.
- theme: Identify what the OVERALL VIDEO is about (not the individual frame). A few words. Once you identify the theme in the first 1-2 frames, KEEP IT THE SAME unless the video completely changes to different content.
- context_cards: 0-1 spec for a high-contrast accessibility image of the key visual
- IGNORE all player UI, browser chrome, video controls, progress bars, like/share buttons, subscriber counts, and channel logos (YouTube, Vimeo, etc.)
- IGNORE static watermarks and network logos (e.g. National Geographic, BBC, Netflix) — only mention them once at the very start if they appear, never again
- Focus ONLY on the actual video content: people, animals, actions, scenes, text that is PART of the content (subtitles, signs in the scene), emotions, movement, and changes between frames
- Describe what CHANGED since the last frame — continuing action, new subjects, scene cuts
- Respond ONLY with valid JSON, no markdown, no explanation"""


def _extract_json(text: str) -> Optional[dict]:
    text = text.strip()
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    return None


class GeminiLiveSession:
    """Manages a persistent Gemini Live API session for streaming frame analysis."""

    def __init__(self, api_key: Optional[str] = None):
        self._api_key = api_key or config.GEMINI_API_KEY
        self._client = genai.Client(api_key=self._api_key)
        self._session = None
        self._lock = asyncio.Lock()

    async def connect(self):
        """Open the Live API WebSocket session."""
        self._session = await self._client.aio.live.connect(
            model=config.GEMINI_LIVE_MODEL,
            config=types.LiveConnectConfig(
                response_modalities=[types.Modality.TEXT],
                system_instruction=types.Content(
                    parts=[types.Part(text=SYSTEM_INSTRUCTION)]
                ),
            ),
        )
        return self._session

    async def ensure_connected(self):
        async with self._lock:
            if self._session is None:
                await self.connect()

    async def send_frame(self, image_bytes: bytes):
        """Send a JPEG frame to the live session."""
        await self.ensure_connected()
        await self._session.send_realtime_input(
            media=types.Blob(data=image_bytes, mime_type="image/jpeg")
        )

    async def send_frame_and_prompt(self, image_bytes: bytes, recent_context: str = ""):
        """Send frame + text prompt requesting analysis."""
        await self.ensure_connected()
        # Send the image
        await self._session.send_realtime_input(
            media=types.Blob(data=image_bytes, mime_type="image/jpeg")
        )
        # Send a text nudge to trigger response
        ctx_text = f" Recent: {recent_context}" if recent_context else ""
        await self._session.send_client_content(
            turns=types.Content(
                role="user",
                parts=[types.Part(text=f"Describe this frame now.{ctx_text}")]
            ),
            turn_complete=True,
        )

    async def receive_text(self, timeout: float = 10.0) -> str:
        """Collect the full text response for the current turn."""
        parts = []
        try:
            async for msg in self._session.receive():
                if msg.text:
                    parts.append(msg.text)
                # server_content with turn_complete signals end of response
                if getattr(msg, "server_content", None) and getattr(
                    msg.server_content, "turn_complete", False
                ):
                    break
        except asyncio.TimeoutError:
            pass
        except Exception:
            pass
        return "".join(parts)

    async def receive_streaming(self) -> AsyncIterator[str]:
        """Yield text tokens as they arrive (for real-time narration)."""
        try:
            async for msg in self._session.receive():
                if msg.text:
                    yield msg.text
                if getattr(msg, "server_content", None) and getattr(
                    msg.server_content, "turn_complete", False
                ):
                    break
        except Exception:
            pass

    async def analyze_frame_streaming(
        self, image_bytes: bytes, recent_context: str = ""
    ) -> AsyncIterator[str]:
        """Send frame, yield text tokens as they stream back."""
        await self.send_frame_and_prompt(image_bytes, recent_context)
        async for token in self.receive_streaming():
            yield token

    async def analyze_frame_full(
        self, image_bytes: bytes, recent_context: str = ""
    ) -> dict:
        """Send frame, wait for full response, parse JSON."""
        await self.send_frame_and_prompt(image_bytes, recent_context)
        text = await self.receive_text()
        parsed = _extract_json(text)
        if parsed:
            return parsed
        return {"narration": text[:300] if text else "[no response]", "soundscape": [], "context_cards": []}

    async def close(self):
        if self._session:
            try:
                await self._session.close()
            except Exception:
                pass
            self._session = None

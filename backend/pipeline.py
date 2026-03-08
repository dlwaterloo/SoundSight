"""Full pipeline: frames -> Gemini -> ChromaDB -> narration, soundscape, context cards."""
import asyncio
import base64
from typing import Any, AsyncIterator

from analysis import analyze_frame
from context import ChromaContextService
from outputs.narration import format_narration
from outputs.lyria_realtime import build_soundscape_prompt
from outputs.nano_banana import generate_context_card
from state import frame_payloads

_context_service: ChromaContextService | None = None


def get_context_service() -> ChromaContextService:
    global _context_service
    if _context_service is None:
        _context_service = ChromaContextService()
    return _context_service


async def process_frame(
    session_id: str,
    image_bytes: bytes,
    timestamp_sec: float,
    frame_index: int,
    recent_context: str = "",
) -> tuple[dict[str, Any], str]:
    """
    Run the full pipeline on a single frame.
    Returns (payload_dict, updated_recent_context).
    """
    ctx = get_context_service()
    result = await asyncio.to_thread(analyze_frame, image_bytes, recent_context)
    ctx.add(
        session_id,
        narration=result.narration,
        soundscape=result.soundscape,
        context_cards=result.context_cards,
    )
    updated_context = ctx.get_recent_context(session_id, last_n_seconds=30.0)
    soundscape_prompt = build_soundscape_prompt(result.soundscape)
    context_card_data: str | None = None
    if result.context_cards:
        context_card_data = await generate_context_card(result.context_cards[0])
    payload = {
        "type": "pipeline",
        "narration": result.narration,
        "narration_full": format_narration(
            result.narration, timestamp_sec=timestamp_sec, frame_index=frame_index
        ),
        "soundscape": result.soundscape,
        "soundscape_prompt": soundscape_prompt,
        "context_cards": result.context_cards,
        "context_card_image": context_card_data,
        "timestamp_sec": timestamp_sec,
        "frame_index": frame_index,
    }
    return payload, updated_context


async def run_pipeline(session_id: str) -> AsyncIterator[dict[str, Any]]:
    """
    For each frame in the session (server-side ingestion): analyze and yield payload.
    Used for file/URL/HLS sources started via /api/ingest/start.
    """
    ctx = get_context_service()
    recent_context = ""
    async for fp in frame_payloads(session_id):
        image_b64 = fp.get("image_base64")
        timestamp_sec = fp.get("timestamp", 0.0)
        frame_index = fp.get("frame_index", 0)
        if not image_b64:
            continue
        try:
            image_bytes = base64.b64decode(image_b64)
        except Exception:
            continue
        payload, recent_context = await process_frame(
            session_id, image_bytes, timestamp_sec, frame_index, recent_context
        )
        yield payload
    yield {"type": "pipeline_end"}

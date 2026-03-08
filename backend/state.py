"""Shared state: active ingest sessions and frame stream."""
import asyncio
import json
from pathlib import Path
from typing import Any, AsyncIterator

from config import config
from ingest import FrameSampler, resolve_video_to_path

# session_id -> { kind, path?, stream_url? }
active_sessions: dict[str, dict] = {}


async def frame_payloads(session_id: str) -> AsyncIterator[dict[str, Any]]:
    """Async generator of frame payloads (timestamp, frame_index, image_base64) for a session."""
    session = active_sessions.get(session_id)
    if not session:
        return
    sampler = FrameSampler(interval_seconds=config.FRAME_INTERVAL_SECONDS)
    try:
        if session["kind"] == "file" and session["path"]:
            async for frame in sampler.stream_samples_from_file(Path(session["path"])):
                yield {
                    "timestamp": frame.timestamp_sec,
                    "frame_index": frame.frame_index,
                    "image_base64": frame.to_base64_jpeg(),
                }
        elif session["kind"] == "stream" and session["stream_url"]:
            async for frame in sampler.stream_samples_from_stream_url(session["stream_url"]):
                yield {
                    "timestamp": frame.timestamp_sec,
                    "frame_index": frame.frame_index,
                    "image_base64": frame.to_base64_jpeg(),
                }
    except asyncio.CancelledError:
        pass
    finally:
        active_sessions.pop(session_id, None)

"""Ingest API: start stream from URL or file, expose frame stream."""
import json
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from config import config
from ingest import resolve_video_to_path
from state import active_sessions, frame_payloads

router = APIRouter()


class StartStreamRequest(BaseModel):
    source_type: str  # "youtube" | "url" | "hls" | "file"
    source: str  # URL or for file use upload first then pass path


class StartStreamResponse(BaseModel):
    session_id: str
    kind: str  # "file" | "stream"
    message: str


@router.post("/upload", response_model=dict)
async def upload_video(file: UploadFile = File(...)):
    """Upload a video file; returns path for use in start_stream with source_type=file."""
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "video").suffix or ".mp4"
    path = config.UPLOAD_DIR / f"{uuid.uuid4().hex}{ext}"
    content = await file.read()
    path.write_bytes(content)
    return {"path": str(path.resolve()), "session_id": None}


@router.post("/start", response_model=StartStreamResponse)
async def start_stream(req: StartStreamRequest):
    """Resolve video source and create a session. Use session_id for /frames stream."""
    try:
        kind, local_path, stream_url = resolve_video_to_path(
            req.source, req.source_type, config.UPLOAD_DIR
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    session_id = uuid.uuid4().hex
    active_sessions[session_id] = {
        "kind": kind,
        "path": str(local_path) if local_path else None,
        "stream_url": stream_url,
    }
    return StartStreamResponse(
        session_id=session_id,
        kind=kind,
        message="Stream ready. Connect to /api/stream/frames/{session_id} for frame stream.",
    )


async def _generate_frames(session_id: str):
    """SSE async generator of frames for a session."""
    if session_id not in active_sessions:
        yield f"data: {json.dumps({'error': 'session not found'})}\n\n"
        return
    async for payload in frame_payloads(session_id):
        yield f"data: {json.dumps(payload)}\n\n"


@router.get("/frames/{session_id}")
async def stream_frames(session_id: str):
    """Server-Sent Events: stream of frames (base64 JPEG) for the session."""
    if session_id not in active_sessions:
        raise HTTPException(status_code=404, detail="Session not found")
    return StreamingResponse(
        _generate_frames(session_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

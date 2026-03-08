"""SoundSight backend: video accessibility pipeline."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from config import config
from routers import ingest, stream


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    config.CHROMA_PERSIST_DIR.mkdir(parents=True, exist_ok=True)
    if config.ELEVENLABS_API_KEY:
        print("[TTS] Narration voice: ElevenLabs (ELEVENLABS_API_KEY set)")
    else:
        print("[TTS] Narration voice: Gemini (set ELEVENLABS_API_KEY for human-like voice)")
    yield
    # cleanup if needed
    pass


app = FastAPI(
    title="SoundSight",
    description="Video accessibility: narration, spatial audio, context cards",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ingest.router, prefix="/api/ingest", tags=["ingest"])
app.include_router(stream.router, prefix="/api/stream", tags=["stream"])


@app.get("/health")
def health():
    return {"status": "ok"}

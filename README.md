# SoundSight — Video Accessibility Platform

Real-time video accessibility: **narration**, **spatial soundscape** (Lyria), and **high-contrast context cards** (Nano Banana 2) from any video stream, powered by **Gemini Agentic Vision** and **ChromaDB** for context.

## Quick start

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
```

Create `.env` from `.env.example` and set at least:

- `GEMINI_API_KEY` — for Gemini (Agentic Vision) analysis
- `REPLICATE_API_TOKEN` or `NANO_BANANA_API_KEY` — for context card images (Nano Banana 2 on Replicate)

Then:

```bash
uvicorn main:app --reload --port 8000
```

Requires **ffmpeg** (and **yt-dlp** for YouTube URLs) on the system path.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Paste a YouTube URL or upload a video, click **Start stream**, then watch the three panels: video (or placeholder), live narration + soundscape prompt, and context cards.

## Architecture

1. **Ingest** — YouTube URL, HLS URL, or uploaded file → backend resolves and samples frames every 1–2 s.
2. **Analysis** — Each frame is sent to **Gemini** (code execution / Agentic Vision). Output: narration, soundscape cues, context-card specs. **ChromaDB** stores recent context to avoid repetition.
3. **Outputs** — Narration and soundscape prompt stream to the frontend; **Nano Banana 2** (Replicate) generates one high-contrast image per frame from the first context-card spec.

## API

- `POST /api/ingest/upload` — Upload video file (multipart).
- `POST /api/ingest/start` — Body: `{ "source_type": "youtube"|"url"|"hls"|"file", "source": "..." }`. Returns `session_id`.
- `GET /api/ingest/frames/{session_id}` — SSE stream of frames (base64 JPEG).
- `WS /api/stream/ws/{session_id}` — WebSocket stream of pipeline results (narration, soundscape_prompt, context_card_image).

"""Resolve video source (YouTube, HLS, file) to a local path or stream URL for frame extraction."""
import os
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Optional

# Optional yt-dlp for YouTube; fail gracefully if not needed at import time
try:
    import yt_dlp
except ImportError:
    yt_dlp = None


def resolve_video_to_path(
    source: str,
    source_type: str,
    upload_dir: Path,
) -> tuple[str, Optional[Path], Optional[str]]:
    """
    Resolve a video source to something we can read frames from.
    Returns (kind, local_path_or_none, stream_url_or_none).
    kind: "file" | "stream"
    """
    if source_type == "file" or source_type == "upload":
        # source is a local file path (already uploaded)
        p = Path(source)
        if not p.is_file():
            raise FileNotFoundError(f"Uploaded file not found: {source}")
        return ("file", p, None)

    if source_type == "youtube" or source_type == "url":
        if not source.strip().startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://")
        # Check if it's YouTube
        if "youtube.com" in source or "youtu.be" in source:
            if yt_dlp is None:
                raise RuntimeError("yt-dlp is required for YouTube. pip install yt-dlp")
            return _resolve_youtube(source, upload_dir)
        # Assume HLS or direct video URL
        return ("stream", None, source)

    if source_type == "hls":
        return ("stream", None, source)

    raise ValueError(f"Unknown source_type: {source_type}")


def _resolve_youtube(url: str, upload_dir: Path) -> tuple[str, Optional[Path], Optional[str]]:
    """Use yt-dlp to get best format URL or download to temp file."""
    upload_dir.mkdir(parents=True, exist_ok=True)
    out_path = upload_dir / f"yt_{uuid.uuid4().hex}.mp4"

    ydl_opts = {
        "format": "best[ext=mp4]/best",
        "outtmpl": str(out_path),
        "quiet": True,
        "no_warnings": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])

    if not out_path.is_file():
        raise RuntimeError("yt-dlp did not produce a file")
    return ("file", out_path, None)


def get_stream_url_youtube(url: str) -> Optional[str]:
    """Get a direct stream URL for YouTube (e.g. for HLS). Returns None if not available."""
    if yt_dlp is None:
        return None
    ydl_opts = {
        "format": "best",
        "quiet": True,
        "extract_flat": False,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return info.get("url") or (info.get("urls") and info["urls"][0])
    except Exception:
        return None

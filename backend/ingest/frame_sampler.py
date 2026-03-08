"""Sample frames from a video file or stream at a fixed interval."""
import asyncio
import base64
import io
import subprocess
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import AsyncIterator, Optional

from PIL import Image


class SampleSource(str, Enum):
    FILE = "file"
    STREAM = "stream"


@dataclass
class FrameSample:
    """A single frame with optional base64 JPEG for API use."""
    timestamp_sec: float
    image_bytes: bytes
    frame_index: int

    def to_base64_jpeg(self) -> str:
        return base64.b64encode(self.image_bytes).decode("ascii")

    def to_data_uri(self) -> str:
        return f"data:image/jpeg;base64,{self.to_base64_jpeg()}"


class FrameSampler:
    """Sample frames from a video file or stream URL at a given interval."""

    def __init__(
        self,
        interval_seconds: float = 2.0,
        max_width: int = 1280,
        jpeg_quality: int = 85,
    ):
        self.interval_seconds = interval_seconds
        self.max_width = max_width
        self.jpeg_quality = jpeg_quality

    def _extract_frames_ffmpeg_file(self, path: Path) -> list[tuple[float, bytes]]:
        """Use ffmpeg to extract one frame per interval from a file. Returns (timestamp_sec, jpeg_bytes)."""
        results: list[tuple[float, bytes]] = []
        duration_sec = self._get_duration_ffprobe(path)
        if duration_sec <= 0:
            return results
        t = 0.0
        while t < duration_sec:
            out = self._read_frame_ffmpeg_at(path, t)
            if out:
                results.append((t, out))
            t += self.interval_seconds
        return results

    def _get_duration_ffprobe(self, path: Path) -> float:
        try:
            cmd = [
                "ffprobe",
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(path),
            ]
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if out.returncode == 0 and out.stdout.strip():
                return float(out.stdout.strip())
        except (FileNotFoundError, subprocess.TimeoutExpired, ValueError):
            pass
        return 0.0

    def _read_frame_ffmpeg_at(self, path: Path, timestamp_sec: float) -> Optional[bytes]:
        """Read a single frame at timestamp using ffmpeg; return JPEG bytes."""
        try:
            cmd = [
                "ffmpeg",
                "-ss", str(timestamp_sec),
                "-i", str(path),
                "-vframes", "1",
                "-f", "image2",
                "-vcodec", "mjpeg",
                "-q:v", str(2),  # high quality
                "pipe:1",
            ]
            result = subprocess.run(cmd, capture_output=True, timeout=15)
            if result.returncode == 0 and result.stdout:
                return self._resize_jpeg_if_needed(result.stdout)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
        return None

    def _resize_jpeg_if_needed(self, jpeg_bytes: bytes) -> bytes:
        """Optionally resize to max_width to reduce token usage."""
        try:
            img = Image.open(io.BytesIO(jpeg_bytes))
            w, h = img.size
            if w > self.max_width:
                ratio = self.max_width / w
                new_size = (self.max_width, int(h * ratio))
                img = img.resize(new_size, Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=self.jpeg_quality)
            return buf.getvalue()
        except Exception:
            return jpeg_bytes

    def samples_from_file(self, path: Path) -> list[FrameSample]:
        """Synchronous: get all frame samples from a video file."""
        frames = self._extract_frames_ffmpeg_file(path)
        return [
            FrameSample(ts, jpeg_bytes, i)
            for i, (ts, jpeg_bytes) in enumerate(frames)
        ]

    async def stream_samples_from_file(
        self, path: Path
    ) -> AsyncIterator[FrameSample]:
        """Async generator: yield frames at real-time interval (for live feel)."""
        duration_sec = self._get_duration_ffprobe(path)
        if duration_sec <= 0:
            return
        t = 0.0
        idx = 0
        start = time.monotonic()
        while t < duration_sec:
            jpeg_bytes = self._read_frame_ffmpeg_at(path, t)
            if jpeg_bytes:
                yield FrameSample(t, jpeg_bytes, idx)
                idx += 1
            t += self.interval_seconds
            # Real-time: wait until next interval
            elapsed = time.monotonic() - start
            target = t
            if target > elapsed:
                await asyncio.sleep(target - elapsed)

    async def stream_samples_from_stream_url(
        self, stream_url: str, max_duration_sec: float = 3600.0
    ) -> AsyncIterator[FrameSample]:
        """Stream frames from HLS/HTTP stream by sampling at interval. Uses ffmpeg -i url."""
        t = 0.0
        idx = 0
        start = time.monotonic()
        while t < max_duration_sec:
            jpeg_bytes = await asyncio.to_thread(
                self._read_frame_ffmpeg_at_url, stream_url, t
            )
            if jpeg_bytes:
                yield FrameSample(t, jpeg_bytes, idx)
                idx += 1
            t += self.interval_seconds
            elapsed = time.monotonic() - start
            if t > elapsed:
                await asyncio.sleep(t - elapsed)

    def _read_frame_ffmpeg_at_url(self, url: str, timestamp_sec: float) -> Optional[bytes]:
        try:
            cmd = [
                "ffmpeg",
                "-ss", str(timestamp_sec),
                "-i", url,
                "-vframes", "1",
                "-f", "image2",
                "-vcodec", "mjpeg",
                "-q:v", "2",
                "pipe:1",
            ]
            result = subprocess.run(cmd, capture_output=True, timeout=20)
            if result.returncode == 0 and result.stdout:
                return self._resize_jpeg_if_needed(result.stdout)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
        return None

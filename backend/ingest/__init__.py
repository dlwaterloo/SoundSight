"""Video ingestion: frame sampling from URL or file."""
from .frame_sampler import FrameSampler, SampleSource
from .resolver import resolve_video_to_path

__all__ = ["FrameSampler", "SampleSource", "resolve_video_to_path"]

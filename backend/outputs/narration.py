"""Narration: format and broadcast to frontend."""
from dataclasses import dataclass
from typing import Any


@dataclass
class NarrationMessage:
    narration: str
    timestamp_sec: float
    frame_index: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "narration",
            "narration": self.narration,
            "timestamp_sec": self.timestamp_sec,
            "frame_index": self.frame_index,
        }


def format_narration(narration: str, timestamp_sec: float = 0.0, frame_index: int = 0) -> dict:
    """Format narration for WebSocket/SSE."""
    return NarrationMessage(
        narration=narration,
        timestamp_sec=timestamp_sec,
        frame_index=frame_index,
    ).to_dict()

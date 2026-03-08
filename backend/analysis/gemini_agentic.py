"""Gemini 3.x Agentic Vision: analyze frame(s) with code execution, return structured output."""
import json
import re
from typing import Optional

from google import genai
from google.genai import types

from config import config


SYSTEM_PROMPT = """You are an accessibility narrator for video content. Analyze the video frame and produce three outputs for blind and partially sighted users.

CRITICAL: IGNORE all player UI, browser chrome, video controls, progress bars, like/share buttons, subscriber counts, channel logos (YouTube, Vimeo, etc.), and static watermarks/network logos (National Geographic, BBC, Netflix, etc.). Focus ONLY on the actual video content.

1. NARRATION: 1-2 sentences describing what a sighted person would notice first IN THE CONTENT. Prioritize narrative importance: who is doing what, actions, emotions, scene changes. Describe what CHANGED since recent context — advance the story. Be concise.

2. SOUNDSCAPE: A list of 1-4 short spatial/sound cues for the SCENE (not the UI). Examples: "sizzling pan center", "footsteps approaching from left", "crowd murmur rising", "wind through grass background".

3. CONTEXT_CARDS: A list of 1-2 simplified visual elements from the CONTENT that would help partially sighted users. Focus on: faces, key in-scene text (subtitles, signs), or one main subject. NOT logos or UI.

You may use code execution to zoom into regions, crop text, or re-examine details. Output a single JSON object with keys: "narration", "soundscape" (array of strings), "context_cards" (array of strings). Output only valid JSON, no markdown."""

USER_PROMPT_TEMPLATE = """Analyze this video frame for accessibility. Recent context from previous frames (use to avoid repetition): {recent_context}

Produce narration, soundscape cues, and context card specs. Output only a single JSON object with keys: narration, soundscape, context_cards."""


def _extract_json(text: str) -> Optional[dict]:
    """Extract JSON object from model output (may be wrapped in markdown)."""
    text = text.strip()
    # Try to find ```json ... ``` or raw { ... }
    m = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    start = text.find("{")
    if start != -1:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except json.JSONDecodeError:
                        break
    return None


class AnalysisResult:
    def __init__(
        self,
        narration: str,
        soundscape: list[str],
        context_cards: list[str],
    ):
        self.narration = narration or ""
        self.soundscape = soundscape or []
        self.context_cards = context_cards or []

    @classmethod
    def from_dict(cls, d: dict) -> "AnalysisResult":
        return cls(
            narration=d.get("narration", ""),
            soundscape=d.get("soundscape", []),
            context_cards=d.get("context_cards", []),
        )


def analyze_frame(
    image_bytes: bytes,
    recent_context: str = "",
    api_key: Optional[str] = None,
) -> AnalysisResult:
    """Run Gemini with Agentic Vision (code execution) on one frame; return structured result."""
    key = api_key or config.GEMINI_API_KEY
    if not key:
        return AnalysisResult(
            narration="[Gemini API key not set]",
            soundscape=[],
            context_cards=[],
        )
    client = genai.Client(api_key=key)
    user_prompt = USER_PROMPT_TEMPLATE.format(
        recent_context=recent_context or "None yet."
    )
    contents = [
        types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"),
        types.Part.from_text(text=SYSTEM_PROMPT + "\n\n" + user_prompt),
    ]
    try:
        response = client.models.generate_content(
            model=config.GEMINI_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                tools=[types.Tool(code_execution=types.ToolCodeExecution())],
            ),
        )
    except Exception as e:
        return AnalysisResult(
            narration=f"[Analysis error: {e}]",
            soundscape=[],
            context_cards=[],
        )
    text = ""
    for candidate in response.candidates or []:
        for part in candidate.content.parts or []:
            if part.text:
                text += part.text
    parsed = _extract_json(text) if text else None
    if parsed:
        return AnalysisResult.from_dict(parsed)
    return AnalysisResult(
        narration=text[:500] if text else "[No structured output]",
        soundscape=[],
        context_cards=[],
    )

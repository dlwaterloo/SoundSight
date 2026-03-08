"""Context cards: Gemini image generation (same API key) or Replicate Nano Banana 2."""
import asyncio
import base64
import os
from typing import Optional

import httpx

from config import config

REPLICATE_VERSION = "71516450bdbeafc41df33ad538bc8cc6a90f80038a563b1260531c02d694f4fd"
GEMINI_IMAGE_MODEL = "gemini-3.1-flash-image-preview"


def _build_prompt(spec: str) -> str:
    """Turn a context card spec into a high-contrast accessibility image prompt."""
    return (
        f"High contrast accessibility image, simplified, clear and easy to see. "
        f"{spec}. "
        "Style: bold shapes, minimal background, high contrast, large text if text is shown."
    )


def _generate_with_gemini(prompt: str, api_key: str) -> Optional[str]:
    """Use Gemini image generation API (same key as vision). Returns data URL or None."""
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=api_key)
        # response_modalities: IMAGE (+ TEXT) for image generation
        modality_arg = {}
        if hasattr(types, "Modality"):
            modality_arg["response_modalities"] = [types.Modality.TEXT, types.Modality.IMAGE]
        else:
            modality_arg["response_modalities"] = ["TEXT", "IMAGE"]
        response = client.models.generate_content(
            model=GEMINI_IMAGE_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(**modality_arg),
        )
        for candidate in response.candidates or []:
            for part in candidate.content.parts or []:
                if getattr(part, "inline_data", None) and part.inline_data.data:
                    b64 = base64.b64encode(part.inline_data.data).decode("ascii")
                    mime = getattr(part.inline_data, "mime_type", None) or "image/png"
                    return f"data:{mime};base64,{b64}"
        return None
    except Exception:
        return None


async def generate_context_card(spec: str) -> Optional[str]:
    """
    Generate one context card image from a spec string.
    Uses Gemini image generation (same API key) when GEMINI_API_KEY is set;
    otherwise falls back to Replicate if REPLICATE_API_TOKEN is set.
    Returns data URL or None.
    """
    prompt = _build_prompt(spec)
    # Prefer Gemini image gen with the same API key
    gemini_key = config.GEMINI_API_KEY or config.NANO_BANANA_API_KEY
    if gemini_key:
        result = await asyncio.to_thread(_generate_with_gemini, prompt, gemini_key)
        if result:
            return result
    # Fallback: Replicate (requires separate REPLICATE_API_TOKEN)
    api_token = os.getenv("REPLICATE_API_TOKEN")
    if not api_token:
        return None
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            r = await client.post(
                "https://api.replicate.com/v1/predictions",
                headers={
                    "Authorization": f"Bearer {api_token}",
                    "Content-Type": "application/json",
                },
                json={
                    "version": REPLICATE_VERSION,
                    "input": {
                        "prompt": prompt,
                        "aspect_ratio": "4:3",
                        "resolution": "1K",
                        "output_format": "jpg",
                    },
                },
            )
            if r.status_code != 201:
                return None
            pred = r.json()
            get_url = pred.get("urls", {}).get("get")
            if not get_url:
                return None
            for _ in range(90):
                poll_r = await client.get(
                    get_url,
                    headers={"Authorization": f"Bearer {api_token}"},
                )
                pred = poll_r.json()
                status = pred.get("status")
                if status == "succeeded":
                    output = pred.get("output")
                    img_url = output if isinstance(output, str) else (output[0] if isinstance(output, list) and output else None)
                    if not img_url:
                        return None
                    img_r = await client.get(img_url)
                    if img_r.status_code == 200:
                        b64 = base64.b64encode(img_r.content).decode("ascii")
                        return f"data:image/jpeg;base64,{b64}"
                    return img_url
                if status in ("failed", "canceled"):
                    return None
                await asyncio.sleep(1)
            return None
    except Exception:
        return None

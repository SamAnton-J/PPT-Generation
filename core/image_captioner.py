import asyncio
import base64
import io
from typing import Dict, List

from openai import AsyncOpenAI
from PIL import Image

from config import OPENAI_KEY, MODEL_VISION, CAPTION_WORKERS

client    = AsyncOpenAI(api_key=OPENAI_KEY)
_throttle = asyncio.Semaphore(CAPTION_WORKERS)

_VISION_SYSTEM = """
You are a precise document-vision analysis system.
Describe ONLY what is visible. Do NOT summarize or infer.
Preserve all numbers, labels, and terminology exactly.
For diagrams, charts, timelines, or org charts describe structure, labels, relationships, and all data points without omission.
If text is unreadable write [illegible].
Respond in a detailed neutral technical tone.
"""


def _image_to_data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    if getattr(img, "mode", "RGB") != "RGB":
        img = img.convert("RGB")
    img.save(buf, format="JPEG")
    encoded = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/jpeg;base64,{encoded}"


async def _caption_single(img: Image.Image) -> str:
    async with _throttle:
        data_url = _image_to_data_url(img)
        response = await client.chat.completions.create(
            model=MODEL_VISION,
            temperature=0,
            messages=[
                {"role": "system", "content": _VISION_SYSTEM},
                {"role": "user", "content": [
                    {"type": "text",      "text": "Provide a complete detailed description of this image."},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ]},
            ],
        )
        return response.choices[0].message.content.strip()


async def caption_all(images: List[Dict]) -> List[str]:
    tasks = [_caption_single(img["image"]) for img in images]
    return await asyncio.gather(*tasks)
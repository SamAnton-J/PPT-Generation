import uuid
from pathlib import Path

import httpx
from openai import AsyncOpenAI

from config import OPENAI_KEY, MODEL_IMAGE, AI_VISUAL_LIMIT
from schemas.slide import Deck

client = AsyncOpenAI(api_key=OPENAI_KEY)


async def generate_visuals(deck: Deck, run_dir: Path) -> Deck:
    output_dir = run_dir / "ai_visuals"
    output_dir.mkdir(parents=True, exist_ok=True)
    generated  = 0

    for slide in deck.slides:
        if not slide.ai_visual_prompt or slide.visual_hint != "generate":
            continue
        if generated >= AI_VISUAL_LIMIT:
            break

        try:
            response  = await client.images.generate(
                model   = MODEL_IMAGE,
                prompt  = slide.ai_visual_prompt,
                size    = "1792x1024",
                quality = "standard",
                n       = 1,
            )
            image_url = response.data[0].url
            dest_path = output_dir / f"{uuid.uuid4().hex[:8]}.png"

            async with httpx.AsyncClient() as http:
                download = await http.get(image_url)
                dest_path.write_bytes(download.content)

            slide.ai_image_path = str(dest_path.absolute())
            generated += 1

        except Exception as exc:
            print(f"Image generation failed for '{slide.title}': {exc}")

    return deck
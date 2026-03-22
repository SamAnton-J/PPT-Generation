import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
TMP_DIR = BASE_DIR / "tmp"
TMP_DIR.mkdir(parents=True, exist_ok=True)

RUNS_DIR = TMP_DIR / "runs"
RUNS_DIR.mkdir(parents=True, exist_ok=True)

OPENAI_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_KEY:
    raise RuntimeError("OPENAI_API_KEY is not set in your .env file")

MODEL_ANALYZE = os.getenv("OPENAI_MODEL_ANALYZE", "gpt-4o")
MODEL_SCHEMA  = os.getenv("OPENAI_MODEL_SCHEMA",  "gpt-4o")
MODEL_CONTENT = os.getenv("OPENAI_MODEL_CONTENT", "gpt-4o")
MODEL_VISION  = os.getenv("OPENAI_MODEL_VISION",  "gpt-4o")
MODEL_IMAGE   = os.getenv("OPENAI_MODEL_IMAGE",   "dall-e-3")

SLIDE_LIMIT     = int(os.getenv("MAX_SLIDES", 30))
AI_VISUAL_LIMIT = int(os.getenv("MAX_AI_VISUALS", 4))
CAPTION_WORKERS = int(os.getenv("IMAGE_CONCURRENT", 15))

SAVE_ARTIFACTS = os.getenv("SAVE_DEBUG_ARTIFACTS", "true").lower() == "true"
LOG_LEVEL      = os.getenv("LOG_LEVEL", "INFO")
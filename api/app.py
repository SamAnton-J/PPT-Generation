import shutil
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from config import TMP_DIR
from core.pipeline import run

app = FastAPI(title="Universal Deck Generator")


@app.post("/generate")
async def generate(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    upload_dir = TMP_DIR / uuid.uuid4().hex
    upload_dir.mkdir(parents=True, exist_ok=True)
    pdf_path   = upload_dir / file.filename

    try:
        with open(pdf_path, "wb") as f:
            shutil.copyfileobj(file.file, f)
        return await run(pdf_path)
    except Exception as exc:
        shutil.rmtree(upload_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/download/{run_id}")
async def download(run_id: str):
    from config import RUNS_DIR
    matches = list(RUNS_DIR.glob(f"{run_id}/deck_{run_id}.pptx"))
    if not matches:
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(
        path=str(matches[0]),
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        filename=matches[0].name,
    )


@app.get("/health")
async def health():
    return {"status": "ok"}
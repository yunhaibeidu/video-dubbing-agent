import shutil
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile

from api.tasks import create_task, get_task, start_task

app = FastAPI(title="video-dubbing-agent")

UPLOAD_DIR = Path("samples/uploads")   # 上传文件存放目录，已在 .gitignore 中
OUTPUT_ROOT = Path("outputs")          # 流水线输出根目录，与 run_asr 的 out_dir 一致
ALLOWED_SUFFIXES = {".mp4", ".mov", ".mkv"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/dub", status_code=202)
def dub(file: UploadFile = File(...)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"不支持的格式: {suffix}")

    # 1. 先登记任务，拿到 id，后面文件名要用
    task = create_task()

    # 2. 把上传的文件保存为 samples/uploads/<任务id><后缀>
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    video_path = UPLOAD_DIR / f"{task.id}{suffix}"
    with video_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    # 3. 文件写完之后才启动后台线程，避免线程读到不完整的文件
    start_task(task, video_path, OUTPUT_ROOT)

    return {"task_id": task.id, "status": task.status}


@app.get("/tasks/{task_id}")
def read_task(task_id: str):
    task = get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task
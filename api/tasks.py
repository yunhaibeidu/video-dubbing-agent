import json
import threading
from pathlib import Path

from api.schemas import TaskState
from pipeline.asr.transcribe import run_asr
from pipeline.translate.client import DEEPSEEK_MODEL
from pipeline.translate.translate import save_zh_json, translate_segments
from pipeline.tts.mix import mix_audio
from pipeline.tts.tts import synth_segments

# ---------- 任务存储：内存字典 + 锁 ----------

_tasks: dict[str, TaskState] = {}
_lock = threading.Lock()


def create_task() -> TaskState:
    """新建任务并登记到字典中，返回任务对象。"""
    task = TaskState()
    with _lock:
        _tasks[task.id] = task
    return task


def get_task(task_id: str) -> TaskState | None:
    """按 id 查询任务，找不到返回 None。"""
    with _lock:
        return _tasks.get(task_id)


def update_task(task_id: str, **fields) -> None:
    """用关键字参数批量更新任务字段，例如 stage="tts"。"""
    with _lock:
        task = _tasks[task_id]
        for key, value in fields.items():
            setattr(task, key, value)


# ---------- 流水线执行 ----------

def run_pipeline(task_id: str, video_path: Path, out_root: Path) -> None:
    """在后台线程中依次执行四个阶段，并更新任务状态。"""
    name = video_path.stem
    work = out_root / name          # 本次任务的输出目录，如 outputs/视频名/
    tts_dir = work / "tts"

    try:
        # 1. ASR：语音识别，返回值是一个 dict，其中 "json" 指向 ASR 结果文件
        update_task(task_id, stage="asr", status="running")
        asr = run_asr(video_path, out_dir=out_root)
        asr_data = json.loads(Path(asr["json"]).read_text(encoding="utf-8"))
        asr_segments = asr_data["segments"]
        asr_meta = asr_data["meta"]

        # 2. 翻译：逐段译成中文，时间戳不变
        update_task(task_id, stage="translate")
        zh_segments = translate_segments(asr_segments)

        # 保存中文 JSON。meta 保留 ASR 的识别参数，并加上翻译模型名
        zh_json = work / f"{name}.zh.json"
        meta = {**asr_meta, "translator": DEEPSEEK_MODEL}
        save_zh_json(zh_segments, meta, zh_json)

        # 3. TTS：按每段时间窗口合成配音，生成 tts.json
        update_task(task_id, stage="tts")
        synth_segments(zh_json, tts_dir)
        tts_json = tts_dir / "tts.json"

        # 4. 音轨合成：把配音混入视频，返回输出文件路径
        update_task(task_id, stage="mix")
        out_path = work / "dubbed.mp4"
        result_path = mix_audio(video_path, tts_json, out_path)

        update_task(task_id, status="done", stage="done", output_path=str(result_path))

    except Exception as e:
        # 任何阶段出错都记录下来，不让后台线程静默崩溃
        update_task(task_id, status="failed", error=str(e))


def start_task(task: TaskState, video_path: Path, out_root: Path) -> None:
    """在后台线程中启动流水线。任务对象由调用方先创建好。"""
    thread = threading.Thread(
        target=run_pipeline,
        args=(task.id, video_path, out_root),
        daemon=True,  # 主程序退出时线程随之结束
    )
    thread.start()
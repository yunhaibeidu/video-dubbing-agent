"""
pipeline/asr/transcribe.py
--------------------------
第一步：视频 -> 带时间戳的字幕。

流程：
  1. 用 FFmpeg 把视频里的音轨抽出来，转成 16kHz 单声道 wav（whisper 要求的格式）
  2. 用 faster-whisper 做语音识别，得到一段段带起止时间的文本
  3. 保存成两种格式：
       - .srt   给人看、也可以直接挂到播放器上验证效果
       - .json  给后面翻译 / TTS 模块用（结构化，带时间戳）
  4. 识别完立刻释放模型，把显存还出来（8GB 显存必须这么做）

用法：
  python -m pipeline.asr.transcribe samples/test.mp4
  python -m pipeline.asr.transcribe samples/test.mp4 --model small --lang en

依赖（都用 conda 装）：
  conda install faster-whisper
  conda install ffmpeg
"""

import argparse
import gc
import json
import subprocess
import time
from dataclasses import dataclass, asdict
from pathlib import Path


# ---------------------------------------------------------------------------
# 数据结构：一条字幕片段
# 整条流水线（ASR -> 翻译 -> TTS）都围绕这个结构流转，所以单独定义出来
# ---------------------------------------------------------------------------
@dataclass
class Segment:
    index: int        # 第几段，从 1 开始（和 SRT 的编号一致）
    start: float      # 开始时间，秒
    end: float        # 结束时间，秒
    text: str         # 识别出的原文


# ---------------------------------------------------------------------------
# 1. 抽音频
# ---------------------------------------------------------------------------
def extract_audio(video_path: Path, out_dir: Path) -> Path:
    """
    用 FFmpeg 从视频里抽出 16kHz 单声道 wav。
    -vn        : 不要视频流
    -ac 1      : 单声道
    -ar 16000  : 采样率 16k，whisper 内部就是按这个处理的
    -y         : 覆盖已有文件
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    wav_path = out_dir / f"{video_path.stem}.wav"

    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", "16000",
        "-loglevel", "error",   # 只打印报错，别刷屏
        str(wav_path),
    ]
    print(f"[ffmpeg] 抽取音频 -> {wav_path}")
    subprocess.run(cmd, check=True)
    return wav_path


# ---------------------------------------------------------------------------
# 2. 语音识别
# ---------------------------------------------------------------------------
def transcribe(
    wav_path: Path,
    model_size: str = "small",
    language: str | None = None,
    device: str = "cuda",
) -> tuple[list[Segment], dict]:
    """
    用 faster-whisper 识别音频。

    model_size 可选: tiny / base / small / medium / large-v3
      - 8GB 显存推荐 small 或 medium（int8 量化后 medium 大约 1.5GB）
      - large-v3 效果最好但要 ~4GB，先把 small 跑通再换
    language: 不传就让模型自动检测；明确知道是英文就传 "en"，更快更准
    device:   "cuda" 用显卡，没显卡或显存不够就改 "cpu"

    返回 (字幕片段列表, 元信息dict)
    """
    # 延迟导入：只有真正要识别时才 import，避免模块加载就占显存
    from faster_whisper import WhisperModel

    # compute_type:
    #   cuda 上用 int8_float16 ——权重 int8、计算 float16，显存最省且速度快
    #   cpu  上只能用 int8
    compute_type = "int8_float16" if device == "cuda" else "int8"

    print(f"[asr] 加载模型 {model_size} ({device}, {compute_type}) ...")
    t0 = time.time()
    model = WhisperModel(model_size, device=device, compute_type=compute_type)
    load_sec = time.time() - t0
    print(f"[asr] 模型加载耗时 {load_sec:.1f}s")

    print("[asr] 开始识别 ...")
    t0 = time.time()
    # beam_size=5 是精度/速度的常用平衡点
    # vad_filter=True 会先切掉静音段，减少幻觉（把背景音识别成文字）
    raw_segments, info = model.transcribe(
        str(wav_path),
        language=language,
        beam_size=5,
        vad_filter=True,
    )

    # raw_segments 是生成器，真正的识别发生在遍历的时候
    segments: list[Segment] = []
    for i, seg in enumerate(raw_segments, start=1):
        text = seg.text.strip()
        if not text:
            continue
        segments.append(Segment(index=i, start=seg.start, end=seg.end, text=text))
        # 边识别边打印，能看到进度
        print(f"  [{_fmt_time(seg.start)} -> {_fmt_time(seg.end)}] {text}")

    infer_sec = time.time() - t0
    print(f"[asr] 识别完成：{len(segments)} 段，耗时 {infer_sec:.1f}s")

    meta = {
        "model": model_size,
        "device": device,
        "compute_type": compute_type,
        "language": info.language,
        "language_probability": round(info.language_probability, 3),
        "audio_duration_sec": round(info.duration, 2),
        "load_sec": round(load_sec, 2),
        "infer_sec": round(infer_sec, 2),
        # 实时率：识别耗时 / 音频时长，<1 说明比实时快。这个数字以后写进 README
        "rtf": round(infer_sec / info.duration, 3) if info.duration else None,
    }

    # ---- 关键：用完立刻释放显存，给后面的翻译 / TTS 模型腾位置 ----
    del model
    gc.collect()
    if device == "cuda":
        try:
            import torch
            torch.cuda.empty_cache()
        except ImportError:
            pass  # faster-whisper 不强依赖 torch，没装也没关系
    print("[asr] 模型已释放")

    return segments, meta


# ---------------------------------------------------------------------------
# 3. 保存结果
# ---------------------------------------------------------------------------
def _fmt_time(sec: float) -> str:
    """秒 -> SRT 时间格式 00:01:02,345"""
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1_000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def save_srt(segments: list[Segment], path: Path) -> None:
    lines = []
    for seg in segments:
        lines.append(str(seg.index))
        lines.append(f"{_fmt_time(seg.start)} --> {_fmt_time(seg.end)}")
        lines.append(seg.text)
        lines.append("")  # 空行分隔
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[save] SRT  -> {path}")


def save_json(segments: list[Segment], meta: dict, path: Path) -> None:
    data = {"meta": meta, "segments": [asdict(s) for s in segments]}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[save] JSON -> {path}")


# ---------------------------------------------------------------------------
# 对外的一站式函数：后面服务层 / Agent 会直接调这个
# ---------------------------------------------------------------------------
def run_asr(
    video_path: str | Path,
    out_dir: str | Path = "outputs",
    model_size: str = "small",
    language: str | None = None,
    device: str = "cuda",
) -> dict:
    """
    视频 -> 字幕文件。返回一个 dict，包含输出路径和元信息。
    """
    video_path = Path(video_path)
    out_dir = Path(out_dir) / video_path.stem
    out_dir.mkdir(parents=True, exist_ok=True)

    wav = extract_audio(video_path, out_dir)
    segments, meta = transcribe(wav, model_size, language, device)

    srt_path = out_dir / f"{video_path.stem}.srt"
    json_path = out_dir / f"{video_path.stem}.asr.json"
    save_srt(segments, srt_path)
    save_json(segments, meta, json_path)

    return {
        "wav": str(wav),
        "srt": str(srt_path),
        "json": str(json_path),
        "num_segments": len(segments),
        **meta,
    }


# ---------------------------------------------------------------------------
# 命令行入口
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="视频 -> 字幕（faster-whisper）")
    parser.add_argument("video", help="输入视频路径，例如 samples/test.mp4")
    parser.add_argument("--out", default="outputs", help="输出目录，默认 outputs/")
    parser.add_argument("--model", default="small",
                        help="tiny/base/small/medium/large-v3，默认 small")
    parser.add_argument("--lang", default=None,
                        help="语言代码，如 en / zh / ja；不传则自动检测")
    parser.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    args = parser.parse_args()

    result = run_asr(args.video, args.out, args.model, args.lang, args.device)

    print("\n========== 结果 ==========")
    for k, v in result.items():
        print(f"{k:22s}: {v}")


if __name__ == "__main__":
    main()
import asyncio
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import edge_tts

from api.cache import get_cached_mp3, put_cached_mp3

DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"
MAX_SPEED_UP = 25


def probe_duration(path: Path) -> float:
    """用 ffprobe 读取音频时长（秒）。"""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


async def synth_one(text: str, voice: str, rate: str, path: Path) -> Path:
    # 1. 命中缓存：直接复制过去，跳过 edge-tts 调用
    cached = get_cached_mp3(text, voice, rate)
    if cached is not None:
        shutil.copyfile(cached, path)
        return path

    # 2. 未命中：调用 edge-tts 生成
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(str(path))

    # 3. 写入缓存（注意顺序：源文件在前，然后是 text, voice, rate）
    put_cached_mp3(path, text, voice, rate)
    return path


async def _synth_and_probe(text: str, voice: str, rate: str, path: Path) -> float:
    """合成一次并返回实际时长（秒，保留两位小数）。"""
    await synth_one(text, voice, rate, path)
    return round(probe_duration(path), 2)


def pick_rate(actual: float, window: float) -> int:
    """根据超出比例算出需要的加速百分比，上限 MAX_SPEED_UP。"""
    if actual <= window:
        return 0
    needed = math.ceil((actual / window - 1) * 100)
    return min(needed, MAX_SPEED_UP)


async def _synth_all(segments: list[dict], out_dir: Path, voice: str) -> list[dict]:
    report = []
    print(f"{'#':>3} {'窗口(s)':>8} {'首次(s)':>8} {'语速':>6} {'最终(s)':>8}  状态")
    for i, seg in enumerate(segments):
        text = seg["text"].strip()
        if not text:
            continue
        window = round(seg["end"] - seg["start"], 2)
        path = out_dir / f"seg_{i:03d}.mp3"

        # 第一遍：正常语速
        first = await _synth_and_probe(text, voice, "+0%", path)
        rate_pct = pick_rate(first, window)
        actual = first

        # 第二遍：超出则按需提速（只在超出时才重合成）
        if rate_pct > 0:
            actual = await _synth_and_probe(text, voice, f"+{rate_pct}%", path)

        over = actual > window
        report.append({
            "index": i,
            "start": seg["start"],
            "end": seg["end"],
            "window": window,
            "first_pass": first,
            "rate": f"+{rate_pct}%",
            "actual": actual,
            "over": over,
            "file": str(path),
            "text": text,
        })
        status = "溢出" if over else "正常"
        print(f"{i:>3} {window:>8.2f} {first:>8.2f} {'+' + str(rate_pct) + '%':>6} {actual:>8.2f}  {status}")
    return report


def synth_segments(zh_json: Path, out_dir: Path, voice: str = DEFAULT_VOICE) -> list[dict]:
    data = json.loads(zh_json.read_text(encoding="utf-8"))
    segments = data["segments"]
    out_dir.mkdir(parents=True, exist_ok=True)

    report = asyncio.run(_synth_all(segments, out_dir, voice))

    over_count = sum(r["over"] for r in report)
    print(f"\n共 {len(report)} 段，加速后仍超出窗口 {over_count} 段")

    (out_dir / "tts.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法：python -m pipeline.tts.tts <zh.json> <输出目录>")
        sys.exit(1)
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    synth_segments(src, dst)

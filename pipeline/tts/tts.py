import asyncio
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import edge_tts

DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"
MAX_SPEED_UP = 25  # 最多加速 25%，超出部分允许溢出到后面的空白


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


async def _save(text: str, path: Path, voice: str, rate: str) -> None:
    await edge_tts.Communicate(text, voice, rate=rate).save(str(path))


def synth_one(text: str, path: Path, voice: str = DEFAULT_VOICE,
              rate: str = "+0%", retries: int = 3) -> float:
    """合成单段语音，网络失败时重试（间隔递增），返回实际时长。"""
    for attempt in range(1, retries + 1):
        try:
            asyncio.run(_save(text, path, voice, rate))
            return probe_duration(path)
        except Exception as e:
            if attempt == retries:
                raise
            wait = 2 * attempt
            print(f"  第 {attempt} 次失败，{wait} 秒后重试: {e}")
            time.sleep(wait)
    raise RuntimeError("unreachable")


def pick_rate(actual: float, window: float) -> int:
    """根据超出比例算出需要的加速百分比，上限 MAX_SPEED_UP。"""
    if actual <= window:
        return 0
    needed = math.ceil((actual / window - 1) * 100)
    return min(needed, MAX_SPEED_UP)


def synth_segments(zh_json: Path, out_dir: Path, voice: str = DEFAULT_VOICE) -> list[dict]:
    data = json.loads(zh_json.read_text(encoding="utf-8"))
    segments = data["segments"]
    out_dir.mkdir(parents=True, exist_ok=True)

    report = []
    print(f"{'#':>3} {'窗口(s)':>8} {'首次(s)':>8} {'语速':>6} {'最终(s)':>8}  状态")
    for i, seg in enumerate(segments):
        text = seg["text"].strip()
        if not text:
            continue
        window = round(seg["end"] - seg["start"], 2)
        path = out_dir / f"seg_{i:03d}.mp3"

        # 第一遍：正常语速
        first = round(synth_one(text, path, voice, "+0%"), 2)
        rate_pct = pick_rate(first, window)
        actual = first

        # 第二遍：超出则按需提速（只在超出时才重合成）
        if rate_pct > 0:
            actual = round(synth_one(text, path, voice, f"+{rate_pct}%"), 2)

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

    over_count = sum(r["over"] for r in report)
    print(f"\n共 {len(report)} 段，加速后仍超出窗口 {over_count} 段")

    (out_dir / "tts.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    synth_segments(src, dst)
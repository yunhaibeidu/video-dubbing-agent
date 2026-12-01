import json                                   # 读取 tts.json
import subprocess                             # 调用 ffmpeg
from pathlib import Path

VIDEO = Path("samples/test.mp4")              # 原视频，只用它的画面
TOTAL = 60.117                                # 视频时长
TTS_JSON = Path("outputs/test/tts/tts.json")  # TTS 清单
OUT = Path("outputs/test/dubbed.mp4")         # 输出的新视频


def compute_positions(segs):
    # 和 check_layout.py 同样的规则：不早于理想 start，也不早于上段播完
    prev_end = 0.0
    for s in segs:
        pos = max(s["start"], prev_end)
        s["pos"] = pos
        prev_end = pos + s["actual"]
    return segs


def build_filter(segs):
    parts = [f"anullsrc=r=24000:cl=mono,atrim=duration={TOTAL}[base]"]  # 生成等长静音底轨
    labels = ["[base]"]
    for i, s in enumerate(segs):
        ms = round(s["pos"] * 1000)                 # adelay 单位是毫秒
        parts.append(f"[{i + 1}:a]adelay={ms}:all=1[a{i}]")  # 第 i 段 mp3 延迟到 pos
        labels.append(f"[a{i}]")
    n = len(labels)
    # amix：叠加所有输入；duration=first 保持底轨长度；normalize=0 防止音量被自动压低
    parts.append(f"{''.join(labels)}amix=inputs={n}:duration=first:dropout_transition=0:normalize=0[out]")
    return ";".join(parts)


def mix_audio(video_path, tts_json, out_path) -> Path:
    """把 TTS 段落按时间位置合成到原视频，返回输出文件路径。"""
    segs = json.loads(Path(tts_json).read_text(encoding="utf-8"))
    segs = compute_positions(segs)

    cmd = ["ffmpeg", "-y", "-i", str(video_path)]   # 输入 0：原视频
    for s in segs:
        cmd += ["-i", s["file"]]                    # 输入 1..N：每段 mp3
    cmd += [
        "-filter_complex", build_filter(segs),
        "-map", "0:v",
        "-map", "[out]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "128k",
        str(out_path),
    ]
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(cmd, check=True)
    return out_path


def main():
    mix_audio(VIDEO, TTS_JSON, OUT)
    print(f"已输出：{OUT}")


if __name__ == "__main__":
    main()

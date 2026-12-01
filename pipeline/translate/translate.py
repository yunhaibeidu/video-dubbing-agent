import json
from pathlib import Path

from openai import OpenAI

from pipeline.translate.client import DEEPSEEK_MODEL, get_client

SYSTEM_PROMPT = (
    "你是专业的视频字幕译员。把用户给出的英文句子翻译成自然流畅的简体中文，"
    "适合朗读配音。只输出译文，不要解释，不要加引号。"
)


def translate_text(client: OpenAI, text: str) -> str:
    resp = client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        temperature=0.3,
    )
    return resp.choices[0].message.content.strip()


def translate_segments(segments: list[dict]) -> list[dict]:
    """输入: [{"start": float, "end": float, "text": str}, ...]
    输出: 同样结构，text 为中文译文，时间戳保持不变。"""
    client = get_client()
    result = []
    for seg in segments:
        zh = translate_text(client, seg["text"].strip())
        result.append({"start": seg["start"], "end": seg["end"], "text": zh})
    return result


def save_zh_json(segments: list[dict], meta: dict, path: Path) -> None:
    """把译文连同 meta 写成 {"meta": ..., "segments": [...]} 结构的 JSON。
    segments 结构同 translate_segments 的输出，meta 由调用方传入。"""
    data = {"meta": meta, "segments": segments}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
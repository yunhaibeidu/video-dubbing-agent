import hashlib
import shutil
from pathlib import Path

CACHE_DIR = Path("cache") / "tts"


def _key(text: str, voice: str, rate: str) -> str:
    # 文本、音色、语速任一改变，哈希都会变化，旧缓存自动失效
    raw = f"{voice}|{rate}|{text}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def get_cached_mp3(text: str, voice: str, rate: str) -> Path | None:
    path = CACHE_DIR / f"{_key(text, voice, rate)}.mp3"
    return path if path.exists() else None


def put_cached_mp3(src: Path, text: str, voice: str, rate: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    dst = CACHE_DIR / f"{_key(text, voice, rate)}.mp3"
    shutil.copyfile(src, dst)
    return dst
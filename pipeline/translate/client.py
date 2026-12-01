import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-chat"


def get_client() -> OpenAI:
    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        raise RuntimeError("未找到 DEEPSEEK_API_KEY，请检查项目根目录的 .env 文件")
    return OpenAI(api_key=key, base_url=DEEPSEEK_BASE_URL)
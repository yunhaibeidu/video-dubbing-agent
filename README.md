# video-dubbing-agent

英文视频自动中文配音的 Agent 原型。流程为：抽取音频 → 语音识别（ASR）→ 翻译 → 语音合成（TTS）→ 按时间轴混音回写视频。通过 FastAPI 提供异步任务接口。

这是一个**本地单机 demo**，不是可批量生产的系统。

## 功能

- 上传视频，返回任务 id，后台异步处理
- 查询任务状态和当前阶段
- 输出 SRT 字幕、ASR 中间结果 JSON、配音音频和合成后的视频
- TTS 本地缓存：按音色、语速和文本哈希命中，重复文本无需再次请求 edge-tts

## 处理流程

| 阶段 | 模块 | 说明 |
|---|---|---|
| 抽取音频 | ffmpeg | 输出 WAV 供 ASR 使用 |
| 语音识别 | faster-whisper（small，cuda，int8_float16） | 输出带时间戳的分段结果，模块位于 `pipeline/asr` |
| 翻译 | DeepSeek API | 逐段翻译，模块位于 `pipeline/translate` |
| 语音合成 | edge-tts（`pipeline/tts/tts.py`） | 逐段生成 mp3，并写入 `tts.json`；结果按音色、语速和文本哈希缓存在本地 `cache/` 下 |
| 混音 | `pipeline/tts/mix.py`（ffmpeg adelay + amix） | 按时间戳放置各段音频，AAC 码率 128k |

### TTS 缓存实测

在 RTX 3070 Ti、Windows cmd 环境下，对 20 段测试字幕（`test.zh.json`）运行 TTS：

| 运行 | 缓存状态 | 耗时 |
|---|---|---|
| 首次运行 | 冷缓存（运行前清空） | 63.59 s |
| 再次运行 | 热缓存 | 1.96 s |

## 环境要求

- Windows 10/11，NVIDIA 显卡（开发环境为 RTX 3070 Ti，8 GB 显存）
- Anaconda 或 Miniconda
- ffmpeg 可在命令行直接调用
- DeepSeek API Key
- 语音合成使用 edge-tts，需要能访问其在线服务

## 安装

```cmd
git clone https://github.com/yunhaibeidu/video-dubbing-agent.git
cd video-dubbing-agent
conda env create -f environment.yml
conda activate dubbing
```

在项目根目录新建 `.env` 文件（不要提交到仓库）：

```
DEEPSEEK_API_KEY=你的密钥
```

程序从 `.env` 读取 `DEEPSEEK_API_KEY`。模型名不在 `.env` 中配置，而是在 `pipeline/translate/client.py` 中以常量 `DEEPSEEK_MODEL` 设定，默认值为 `deepseek-chat`。如需更换模型，修改该常量即可。

`.env` 含有密钥，已在 `.gitignore` 中排除，切勿提交。

## 运行

在项目根目录启动服务：

```cmd
uvicorn api.main:app
```

提交视频（测试视频需自行准备，放在 `samples/` 下，该目录不纳入版本控制）：

```cmd
curl.exe -F "file=@samples\test.mp4" http://127.0.0.1:8000/dub
```

返回示例：

```json
{"task_id":"<任务id>","status":"running"}
```

查询任务：

```cmd
curl.exe http://127.0.0.1:8000/tasks/<任务id>
```

测试视频版权归原作者所有，不随仓库分发。

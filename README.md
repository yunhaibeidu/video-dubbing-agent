# video-dubbing-agent

英文视频自动中文配音的 Agent 原型。流程为：抽取音频 → 语音识别（ASR）→ 翻译 → 语音合成（TTS）→ 按时间轴混音回写视频。通过 FastAPI 提供异步任务接口。

这是一个**本地单机 demo**，不是可批量生产的系统。

## 功能

- 上传视频，返回任务 id，后台异步处理
- 查询任务状态和当前阶段
- 输出 SRT 字幕、ASR 中间结果 JSON、配音音频和合成后的视频

## 处理流程

| 阶段 | 模块 | 说明 |
|---|---|---|
| 抽取音频 | ffmpeg | 输出 WAV 供 ASR 使用 |
| 语音识别 | faster-whisper（small，cuda，int8_float16） | 输出带时间戳的分段结果，模块位于 `pipeline/asr` |
| 翻译 | DeepSeek API | 逐段翻译，模块位于 `pipeline/translate` |
| 语音合成 | edge-tts（`pipeline/tts/tts.py`） | 逐段生成 mp3，并写入 `tts.json` |
| 混音 | `pipeline/tts/mix.py`（ffmpeg adelay + amix） | 按时间戳放置各段音频，AAC 码率 128k |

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

任务完成后，`status` 为 `done`，`output_path` 指向 `outputs\<任务id>\dubbed.mp4`。

一次只提交一个任务，见下方局限。

## 输出目录

```
outputs/<任务id>/
├── <任务id>.wav         抽取的音频
├── <任务id>.srt         字幕
├── <任务id>.asr.json    ASR 结果
├── tts/seg_*.mp3         逐段配音
├── tts.json              配音时间轴
└── dubbed.mp4            成品视频
```

## 测试数据

- 测试视频为 60 秒英文演讲片段，版权归原作者，仅用于非商业的本地测试。
- 仓库不包含该视频、生成的配音和成品视频。

## 实测性能（RTX 3070 Ti 环境）

| 指标 | 结果 |
|---|---|
| 输入 | 60 秒视频，识别为 20 段 |
| ASR（不含模型加载） | 约 5.1 秒，RTF ≈ 0.085 |
| 音轨合成 | 约 0.4 秒，RTF ≈ 0.007 |
| 超出字幕窗口 | 20 段中 14 段（语速上限 +25%） |

RTF = 处理耗时 / 视频时长。以上数据只在该硬件环境下测得，换机器结果会不同。

## 已知局限

1. **语速溢出**：即使语速加快到 +25%，仍有 14/20 段超出字幕窗口。系统通过顺延后续段对齐，累积偏移随段数增加，后半段配音会逐渐偏离画面。这是当前已接受的结果，尚未设计更好的对齐策略。
2. **翻译缺少上下文**：逐段翻译，第 4 段指代不清，第 9 段语序生硬。
3. **单机、单任务**：同时运行多个任务会争抢显存，请一次只提交一个。
4. **任务状态只在内存中**：服务重启后任务记录丢失，已生成的文件仍保留在 `outputs/`。
5. **测试覆盖少**：只在一段 60 秒样片上验证，未测试长视频和多人对话。

## 计划中，尚未实现

- 按文本哈希缓存 TTS 结果，避免重复合成
- 基于上下文的翻译（带前后段信息）
- 任务状态持久化，服务重启后可恢复查询
- 更智能的时长对齐策略，减少语速溢出

## 项目结构

```
api/            FastAPI 接口、任务状态与执行
pipeline/       ASR、翻译、TTS、混音各模块
outputs/        运行产物（不提交）
samples/        测试视频（不提交）
environment.yml conda 环境依赖
```

## 许可

代码采用 [Apache License 2.0](LICENSE) 许可。

测试视频版权归原作者所有，不随仓库分发。

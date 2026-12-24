# 本機 AI 安裝手冊（給終端機裡的 Claude 照做）

桌面版「環境檢查」缺什麼就按「請 Claude 安裝」，Claude 照這份手冊裝。全部指令 2026-11-02 在作者的 Windows（RTX 4060 Ti 16 GB）實測過。
原則：裝在工作區 `runtime\` 底下（不動系統），裝完更新 `tools.json` 的 `profiles.windows`，再跑冒煙測試。下載檔放各自的空資料夾，校驗後才解壓。

## 0. 前置檢查
- GPU：`nvidia-smi`（要 NVIDIA、驅動支援 CUDA 12；VRAM ≥ 8 GB）。沒有 NVIDIA → llama-server 改 Vulkan 版，Whisper 改 CPU（`device='cpu', compute_type='int8'`）。
- 磁碟：工作區所在磁碟剩 ≥ 15 GB；模型可放別的磁碟（作者慣用 `S:\LocalVLM`）。

## 1. ffmpeg（約 100 MB）
```
下載 https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip → 解壓到 runtime\ffmpeg\
tools.json：ffmpeg → runtime\ffmpeg\bin\ffmpeg.exe、ffprobe 同資料夾
測：ffmpeg -version
```

## 2. Python 環境（流程腳本）＋ Whisper（約 1.5 GB）
```
下載 python-build-standalone（cpython-3.11.x …x86_64-pc-windows-msvc-install_only_stripped.tar.gz，約 23 MB）
  https://github.com/astral-sh/python-build-standalone/releases/latest → 解壓到 runtime\python\
下載 uv（uv-x86_64-pc-windows-msvc.zip）https://github.com/astral-sh/uv/releases/latest → runtime\uv\
set UV_CACHE_DIR=runtime\uvcache
runtime\uv\uv.exe venv --python runtime\python\python.exe runtime\venv
runtime\uv\uv.exe pip install --python runtime\venv\Scripts\python.exe faster-whisper==1.2.1 nvidia-cublas-cu12==12.9.2.10 nvidia-cudnn-cu12==9.27.0.42 numpy Pillow
tools.json：python → runtime\venv\Scripts\python.exe；whisper.python → 同一個；whisper.dll_dir → llama-server 資料夾（見 3，cudart／cublas 在那裡）
測（8 秒音檔，GPU）：
  set PATH=runtime\llama;runtime\venv\Lib\site-packages\nvidia\cublas\bin;runtime\venv\Lib\site-packages\nvidia\cudnn\bin;%PATH%
  python -c "from faster_whisper import WhisperModel as W; m=W('large-v3',device='cuda',compute_type='float16'); print([s.text for s in m.transcribe('test.wav',language='zh')[0]])"
  第一次會從 Hugging Face 下載 large-v3（約 3 GB）到 %USERPROFILE%\.cache\huggingface
踩坑：ctranslate2 用 PATH 找 cublas64_12.dll／cudart64_12.dll，os.add_dll_directory 沒用；cudart 不在 pip 輪子裡，用 llama.cpp 的 cudart 包。
```

## 3. 影像辨識：llama-server（約 640 MB）＋ Qwen3-VL 模型（約 6 GB）
```
https://github.com/ggml-org/llama.cpp/releases/latest 下載兩個：
  llama-<build>-bin-win-cuda-12.4-x64.zip（約 266 MB）、cudart-llama-bin-win-cuda-12.4-x64.zip（約 373 MB）→ 都解壓到 runtime\llama\
模型（放 S:\LocalVLM\models 或 runtime\models）：
  https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct-GGUF → Qwen3VL-8B-Instruct-Q4_K_M.gguf、mmproj-Qwen3VL-8B-Instruct-F16.gguf
tools.json vlm.start_cmd：
  cd <runtime\llama 絕對路徑> && llama-server.exe -m <模型.gguf> --mmproj <mmproj.gguf> -ngl 99 -c 4096 --host 127.0.0.1 --port 8089 --alias qwen3-vl
測：啟動後 curl http://127.0.0.1:8089/health 回 {"status":"ok"}；再丟一張圖到 /v1/chat/completions（model qwen3-vl）看有沒有 JSON 回來。
沒有 NVIDIA：改下載 llama-<build>-bin-win-vulkan-x64.zip（AMD／Intel GPU 可用），不需要 cudart。
```

## 4. Claude Code（終端機）
```
PowerShell：irm https://claude.ai/install.ps1 | iex
裝好後在終端機執行 claude，照畫面登入你自己的 Claude 帳號（瀏覽器 OAuth）。
```

## Mac（Apple 晶片）
**2026-11-17 起先用 App 的「工具 > 安裝精靈」**（一鍵裝，venv 建在 `~/Library/Application Support/剪輯指令台/venv`，tools.json 寫 `@app/venv/bin/python`；舊的 `~/venvs/editdesk` 偵測到會繼續用）。精靈裝不起來時才照下面手動做。
2026-11-03 在 MacBook（M5、16 GB）全部實測。裝完更新 `tools.json` 的 `profiles.mac`（路徑可寫 `~/`）。安裝版 App 用的是 `~/Library/Application Support/剪輯指令台/workspace/tools.json`（第一次啟動從 App 複製，升級不會覆蓋）；開發模式用工作區根目錄的 tools.json。App 找不到 tools.json 指的 python 會改用 `python3`（沒裝 Xcode 指令列工具時 macOS 會跳安裝視窗），所以先做第 2 步再開 App。
```
1. Homebrew 套件：brew install ffmpeg mpv
   測：ffmpeg -version；mpv --version（預覽監視器用；ffmpeg 9 沒有 drawtext，產品不需要）
2. Python 環境（流程腳本＋語音辨識共用一個 venv）：
   python3.12 -m venv ~/venvs/editdesk        （3.12：tests 的 audioop 在 3.13 移除）
   ~/venvs/editdesk/bin/pip install numpy pillow mlx-whisper
   tools.json：python、whisper.python → ~/venvs/editdesk/bin/python；whisper.engine → mlx；whisper.mlx_model → mlx-community/whisper-large-v3-mlx
   測：~/venvs/editdesk/bin/python -c "import mlx_whisper, mlx.core as mx; print(mx.default_device())"   → Device(gpu, 0)
   第一次辨識會下載 large-v3（約 3 GB）到 ~/.cache/huggingface
   注意：mlx-whisper 沒有 beam search 與 VAD（core/asr.py 會忽略 beam_size／vad_filter）
3. 影像辨識：brew install llama.cpp（Metal 版，0.8.0）
   模型：~/venvs/editdesk/bin/python -c "from huggingface_hub import hf_hub_download as d; import os; [d('Qwen/Qwen3-VL-8B-Instruct-GGUF', f, local_dir=os.path.expanduser('~/LocalVLM/models')) for f in ['mmproj-Qwen3VL-8B-Instruct-F16.gguf', 'Qwen3VL-8B-Instruct-Q4_K_M.gguf']]"（共 6.2 GB）
   tools.json vlm.start_cmd：/opt/homebrew/bin/llama-server -m ~/LocalVLM/models/Qwen3VL-8B-Instruct-Q4_K_M.gguf --mmproj ~/LocalVLM/models/mmproj-Qwen3VL-8B-Instruct-F16.gguf -ngl 99 -c 4096 --host 127.0.0.1 --port 8089 --alias qwen3-vl
   測：curl http://127.0.0.1:8089/health → {"status":"ok"}（約 12 秒）；真實畫面每張 6～9 秒。16 GB 可跑但吃緊，太慢就換 4B。
4. Claude Code：curl -fsSL https://claude.ai/install.sh | bash（裝在 ~/.local/bin/claude）
```

## 5. 裝完
- 更新 `tools.json` → 桌面版「工具 > 環境檢查」重新檢查，全部「可用」。
- 在 `內部決定紀錄` 記一行裝了什麼、版本、放哪。

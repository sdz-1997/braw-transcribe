# braw-transcribe

Offline speech-to-text and footage logging for **Blackmagic RAW (`.braw`)** and regular video files, tuned for **Brazilian Portuguese**. Nothing leaves your machine.

Point it at a clip and get subtitles. Point it at a whole shoot folder and get a searchable logging sheet with thumbnails, camera metadata and a timecoded transcript of every clip.

![Searching a shoot for a spoken word, then filtering by speaker](docs/demo.gif)

<sub>The demo uses made-up clips and placeholder frames. Generate it yourself with `uv run python demo/gerar_demo.py` inside `programa/`.</sub>

> Docs inside `documentacao/` and the CLI messages are in Portuguese. Issues and PRs in English or Portuguese are welcome.

## Why

Editors who shoot on Blackmagic cameras end up with hours of `.braw` interviews and no quick way to find "the take where she talks about X". The usual options are paid (DaVinci Resolve Studio transcription) or cloud services. This tool runs locally on your GPU, in batch, and keeps the camera's timecode.

## Measured results

Measured on real footage, on an RTX 50-series GPU (details in [`documentacao/RESULTADOS.md`](documentacao/RESULTADOS.md)):

| Metric | Result |
|---|---|
| Word error rate, pt-BR, clean audio | **5.39%** (`faster-whisper large-v3`) |
| Speed | **33x real time** |
| Hallucinated text on silence | **0 segments** |
| Logging a 90 GB shoot | **0.2 s** metadata only, **1 min 05 s** with full transcription |
| Timecode | preserved from the camera file |
| Bad files in a batch | skipped with a clear error, batch keeps going |

## Features

- **Reads `.braw` directly.** A `.braw` file is a MOV container with standard PCM audio, so FFmpeg demuxes the audio without the Blackmagic SDK. The audio stream is picked by type, never by a fixed index.
- **Subtitles and transcripts:** `.srt`, `.vtt`, `.json`, `.txt`, `.md`, with line-length and duration rules for burned-in captions.
- **Logging sheet (`decupagem`):** one self-contained HTML page per shoot, with thumbnails (from Blackmagic proxies when present), scene, take, lens, camera, timecode, live search and click-to-seek transcript.
- **Speaker separation (optional):** "who said what" for interviews, with names kept consistent across clips.
- **Anti-hallucination post-processing:** VAD before the model, plus filters for repetition, low confidence and the classic Whisper phrases that show up in silence.
- **Glossary:** proper nouns and forced corrections (`black magic -> Blackmagic`) applied to the final text.
- **Excel export** in a logging-sheet layout.
- **`doctor` command** that checks Python, GPU, FFmpeg and models before you start.

## Requirements

- Windows 10/11 (the launchers are `.cmd`; the Python code itself is not Windows-specific but is only tested there)
- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- [FFmpeg](https://ffmpeg.org/) on `PATH` (or set `[tools].ffmpeg_path` in `config.toml`)
- An NVIDIA GPU with CUDA for real-time speeds. CPU works, slowly.

## Install

```powershell
git clone https://github.com/sdz-1997/braw-transcribe
cd braw-transcribe\programa
uv sync
uv pip install torch --index-url https://download.pytorch.org/whl/cu128
uv pip install -e ".[asr,excel]"
uv run braw-transcribe doctor
```

The Whisper model (~3 GB) downloads on first run. See [`documentacao/09-ambiente-windows.md`](documentacao/09-ambiente-windows.md) for GPU notes (RTX 50-series needs the `cu128` PyTorch build and `float16`, not `int8`).

## Use

Drag and drop:

- **`TRANSCREVER.cmd`**: drop a `.braw` file or folder on it to get subtitles in `saida\`.
- **`DECUPAR.cmd`**: drop a shoot folder on it to get the logging sheet, opened in your browser.

Command line:

```powershell
cd programa
uv run braw-transcribe run "D:\shoot\interview_01.braw" --format srt,json
uv run braw-transcribe indexar "D:\shoot\day_03" -o ..\saida\decupagem --abrir
uv run braw-transcribe indexar "D:\shoot\day_03" -o ..\saida\decupagem --locutores 2   # two speakers
uv run braw-transcribe buscar "championship" --indice ..\saida\decupagem\indice.json   # search
uv run braw-transcribe --help
```

Settings live in [`config.toml`](config.toml); every option can be overridden by a CLI flag. Copy `glossario.exemplo.txt` to `glossario.txt` to add your own names and corrections.

## Tests

```powershell
cd programa
uv run pytest -m "not gpu and not sample"
```

## License

MIT, see [LICENSE](LICENSE). Model weights (Whisper, speaker models) and FFmpeg keep their own licenses.

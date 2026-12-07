"""Inspecao de arquivos de entrada via ffprobe.

Selecao de stream por codec_type=audio, NUNCA por indice fixo: um .braw real traz o video
no indice 0 e tres streams de dados antes do audio (validado no Spike 0, ver docs/02).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .config import Config, resolve_tool
from .models import AudioStream, ProbeResult


class ProbeError(RuntimeError):
    """Falha ao inspecionar o arquivo, com mensagem acionavel."""


def _ffprobe_bin(cfg: Config) -> str:
    path = resolve_tool("ffprobe", cfg.tools.ffprobe_path)
    if not path:
        raise ProbeError(
            "ffprobe nao encontrado. Instale o FFmpeg e ponha no PATH, "
            'ou fixe [tools].ffprobe_path no config.toml. Rode "braw-transcribe doctor".'
        )
    return path


def _as_int(value: object, default: int | None = None) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return default


def probe(path: Path, cfg: Config) -> ProbeResult:
    """Inspeciona um arquivo de midia e devolve o que o pipeline precisa saber."""
    if not path.is_file():
        raise ProbeError(f"arquivo nao encontrado: {path}")

    cmd = [
        _ffprobe_bin(cfg),
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        str(path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ProbeError(f"ffprobe travou ao ler {path.name} (timeout de 300 s)") from exc

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip().splitlines()
        detail = stderr[-1] if stderr else f"codigo {proc.returncode}"
        raise ProbeError(f"ffprobe falhou em {path.name}: {detail}")

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ProbeError(f"saida do ffprobe ilegivel para {path.name}") from exc

    streams = data.get("streams", [])
    fmt = data.get("format", {})

    audio_streams: list[AudioStream] = []
    has_video = False
    for s in streams:
        codec_type = s.get("codec_type")
        if codec_type == "video":
            has_video = True
        elif codec_type == "audio":
            audio_streams.append(
                AudioStream(
                    index=_as_int(s.get("index"), 0) or 0,
                    codec_name=s.get("codec_name", "unknown"),
                    sample_rate=_as_int(s.get("sample_rate"), 0) or 0,
                    channels=_as_int(s.get("channels"), 0) or 0,
                    bits_per_raw_sample=_as_int(s.get("bits_per_raw_sample")),
                )
            )

    duration = 0.0
    for source in (fmt.get("duration"), *(s.get("duration") for s in streams)):
        try:
            duration = float(str(source))
            break
        except (TypeError, ValueError):
            continue

    timecode = (fmt.get("tags", {}) or {}).get("timecode")
    if not timecode:
        for s in streams:
            tc = (s.get("tags", {}) or {}).get("timecode")
            if tc:
                timecode = tc
                break

    return ProbeResult(
        source_path=path,
        has_audio=bool(audio_streams),
        audio_streams=audio_streams,
        duration=duration,
        container=fmt.get("format_name", "unknown"),
        timecode=timecode,
        has_video=has_video,
    )

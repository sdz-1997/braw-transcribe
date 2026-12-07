"""Extracao de audio para WAV mono 16 kHz.

NOTA DE ARQUITETURA — por que aqui nao ha Protocol AudioExtractor:
O plano original (docs/04) previa uma interface plugavel com dois caminhos, porque havia
incerteza real sobre o FFmpeg conseguir ler audio de .braw. O Spike 0 (02/08/2026) resolveu
essa incerteza: funciona, e o .braw e literalmente um container MOV com PCM padrao. Sem
incerteza nao ha o que abstrair, entao isto e um modulo concreto. Se algum dia surgir um
formato que o FFmpeg nao leia, reintroduzir a interface e barato.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from .config import Config, resolve_tool
from .models import ProbeResult

# O Whisper e a maioria dos modelos de ASR esperam exatamente isto.
TARGET_SAMPLE_RATE = 16000
TARGET_CHANNELS = 1


class ExtractError(RuntimeError):
    """Falha ao extrair audio, com mensagem acionavel."""


def _ffmpeg_bin(cfg: Config) -> str:
    path = resolve_tool("ffmpeg", cfg.tools.ffmpeg_path)
    if not path:
        raise ExtractError(
            "ffmpeg nao encontrado. Instale o FFmpeg e ponha no PATH, "
            'ou fixe [tools].ffmpeg_path no config.toml. Rode "braw-transcribe doctor".'
        )
    return path


def _resolve_map(probe: ProbeResult, audio_track: str | int) -> str:
    """Monta o argumento -map do FFmpeg.

    Nunca assume indice 0: no .braw validado, o audio esta no stream 4, atras do video e de
    tres streams de dados.
    """
    if isinstance(audio_track, int) or (isinstance(audio_track, str) and audio_track.isdigit()):
        idx = int(audio_track)
        valid = {s.index for s in probe.audio_streams}
        if idx not in valid:
            raise ExtractError(
                f"stream {idx} nao e uma trilha de audio de {probe.source_path.name}. "
                f"Trilhas disponiveis: {sorted(valid)}"
            )
        return f"0:{idx}"
    return "0:a:0"


def extract_audio(
    probe: ProbeResult,
    out_wav: Path,
    cfg: Config,
    *,
    audio_track: str | int | None = None,
    overwrite: bool = True,
) -> Path:
    """Extrai a trilha de audio para WAV mono 16 kHz PCM 16-bit.

    E demux puro: '-vn' faz o FFmpeg ignorar o stream de video, que no .braw aparece como
    'codec_name=unknown' por ser proprietario. Sem '-vn' o FFmpeg tenta decodifica-lo e falha.
    Por isso o custo independe do tamanho do arquivo — 10 GB extraem em ~0,3 s.
    """
    if not probe.has_audio:
        raise ExtractError(
            f"clipe nao possui trilha de audio: {probe.source_path.name} — nao ha o que transcrever"
        )

    if out_wav.exists() and not overwrite:
        return out_wav

    track = audio_track if audio_track is not None else cfg.input.audio_track
    map_arg = _resolve_map(probe, track)

    out_wav.parent.mkdir(parents=True, exist_ok=True)

    cmd = [
        _ffmpeg_bin(cfg),
        "-v",
        "error",
        "-y" if overwrite else "-n",
        "-i",
        str(probe.source_path),
        "-vn",  # NAO REMOVER: ignora o codec de video proprietario do BRAW
        "-map",
        map_arg,
        "-ac",
        str(TARGET_CHANNELS),
        "-ar",
        str(TARGET_SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ExtractError(f"ffmpeg travou ao extrair {probe.source_path.name}") from exc

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip().splitlines()
        detail = stderr[-1] if stderr else f"codigo {proc.returncode}"
        raise ExtractError(f"ffmpeg falhou ao extrair {probe.source_path.name}: {detail}")

    if not out_wav.is_file() or out_wav.stat().st_size == 0:
        raise ExtractError(f"ffmpeg nao gerou audio para {probe.source_path.name}")

    return out_wav

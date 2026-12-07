"""Pre-processamento do audio antes do ASR.

NOTA — sobre o VAD:
O plano (docs/04) previa um modulo de VAD proprio. Nao e necessario: o faster-whisper ja
embute o Silero VAD e o aplica ANTES do decoder quando vad_filter=True, que e exatamente a
mitigacao de alucinacao exigida em docs/03. Reimplementar seria duplicar. O VAD vive na
configuracao do backend; aqui fica so o que o FFmpeg faz melhor.
"""

from __future__ import annotations

import contextlib
import subprocess
from pathlib import Path

from .config import Config, resolve_tool
from .extract import TARGET_CHANNELS, TARGET_SAMPLE_RATE, ExtractError, _ffmpeg_bin

# Alvos EBU R128. -16 LUFS e o padrao de streaming; o headroom evita clipping apos o ganho.
TARGET_LUFS = -16.0
TARGET_TRUE_PEAK = -1.5
TARGET_LRA = 11.0


def normalize_loudness(in_wav: Path, out_wav: Path, cfg: Config) -> Path:
    """Normaliza loudness com loudnorm (EBU R128).

    Nao e cosmetico: o clipe validado no Spike 0 tinha mean_volume de -41,6 dB. Audio muito
    baixo degrada o ASR e piora a deteccao de fala do VAD.
    """
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        _ffmpeg_bin(cfg),
        "-v",
        "error",
        "-y",
        "-i",
        str(in_wav),
        "-af",
        f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TRUE_PEAK}:LRA={TARGET_LRA}",
        "-ac",
        str(TARGET_CHANNELS),
        "-ar",
        str(TARGET_SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        str(out_wav),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600, check=False)
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip().splitlines()
        detail = stderr[-1] if stderr else f"codigo {proc.returncode}"
        raise ExtractError(f"loudnorm falhou em {in_wav.name}: {detail}")
    return out_wav


def measure_loudness(wav: Path, cfg: Config) -> dict[str, float]:
    """Mede niveis com volumedetect. Util para diagnostico e para os testes."""
    ffmpeg = resolve_tool("ffmpeg", cfg.tools.ffmpeg_path)
    if not ffmpeg:
        raise ExtractError("ffmpeg nao encontrado")
    proc = subprocess.run(
        [ffmpeg, "-v", "info", "-i", str(wav), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    result: dict[str, float] = {}
    for line in (proc.stderr or "").splitlines():
        for key in ("mean_volume", "max_volume"):
            if key in line:
                with contextlib.suppress(ValueError, IndexError):
                    result[key] = float(line.split(":")[-1].strip().split(" ")[0])
    return result

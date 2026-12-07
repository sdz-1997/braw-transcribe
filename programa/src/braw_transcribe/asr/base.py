"""Contrato dos backends de ASR."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from ..config import Config
from ..models import Transcript


@runtime_checkable
class ASRBackend(Protocol):
    name: str

    def load(self, cfg: Config) -> None:
        """Carrega o modelo na memoria/VRAM."""
        ...

    def transcribe(
        self,
        wav: Path,
        cfg: Config,
        *,
        initial_prompt: str | None = None,
    ) -> Transcript:
        """Transcreve o WAV mono 16 kHz e devolve o Transcript."""
        ...

    def unload(self) -> None:
        """Libera a VRAM.

        Nao e enfeite: o bake-off da Fase 4 carrega 4 modelos em sequencia em 16 GB. Sem
        liberar entre um e outro, estoura.
        """
        ...


def get_backend(name: str) -> ASRBackend:
    """Instancia um backend pelo nome. Import tardio: NeMo e pesado e nem sempre esta instalado."""
    key = name.strip().lower()
    if key in ("faster-whisper", "faster_whisper", "fw"):
        from .faster_whisper_backend import FasterWhisperBackend

        return FasterWhisperBackend()
    if key == "parakeet":
        from .parakeet_backend import ParakeetBackend

        return ParakeetBackend()
    raise ValueError(
        f"backend desconhecido: {name}. Disponiveis: faster-whisper, parakeet (Fase 4)"
    )

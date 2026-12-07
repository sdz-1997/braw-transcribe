"""Modelo de dados compartilhado entre as etapas do pipeline.

Este e o contrato entre etapas. Mudar qualquer dataclass aqui invalida o cache em disco,
entao incremente SCHEMA_VERSION junto com a mudanca.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Word:
    """Uma palavra com timestamp, conforme devolvido pelo backend de ASR."""

    start: float  # segundos desde o inicio do audio
    end: float
    text: str
    probability: float = 1.0  # confianca 0..1


@dataclass
class Segment:
    """Um trecho continuo de fala."""

    start: float
    end: float
    text: str
    words: list[Word] = field(default_factory=list)
    speaker: str | None = None  # preenchido apenas com --diarize
    # Metricas usadas pelo filtro anti-alucinacao (ver docs/07)
    no_speech_prob: float = 0.0
    avg_logprob: float = 0.0
    compression_ratio: float = 0.0

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class AudioStream:
    """Um stream de audio encontrado dentro do container."""

    index: int
    codec_name: str
    sample_rate: int
    channels: int
    bits_per_raw_sample: int | None = None


@dataclass
class ProbeResult:
    """Resultado da inspecao do arquivo de entrada via ffprobe."""

    source_path: Path
    has_audio: bool
    audio_streams: list[AudioStream]
    duration: float
    container: str
    timecode: str | None = None
    has_video: bool = False

    @property
    def primary_audio(self) -> AudioStream | None:
        """O primeiro stream de audio.

        Selecionar por codec_type=audio e nao por indice fixo: um .braw real traz o video
        no indice 0 e tres streams de dados antes do audio (validado no Spike 0).
        """
        return self.audio_streams[0] if self.audio_streams else None


@dataclass
class Transcript:
    """Transcricao completa de um arquivo."""

    segments: list[Segment]
    language: str
    duration: float
    source_path: Path
    source_timecode: str | None = None
    backend: str = ""  # rastreabilidade: qual engine gerou isto
    model: str = ""
    schema_version: int = SCHEMA_VERSION

    @property
    def text(self) -> str:
        return " ".join(s.text.strip() for s in self.segments).strip()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["source_path"] = str(self.source_path)
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Transcript:
        segments = [
            Segment(
                **{
                    **s,
                    "words": [Word(**w) for w in s.get("words", [])],
                }
            )
            for s in d["segments"]
        ]
        return cls(
            segments=segments,
            language=d["language"],
            duration=d["duration"],
            source_path=Path(d["source_path"]),
            source_timecode=d.get("source_timecode"),
            backend=d.get("backend", ""),
            model=d.get("model", ""),
            schema_version=d.get("schema_version", SCHEMA_VERSION),
        )

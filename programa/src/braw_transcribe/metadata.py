"""Leitura dos metadados de producao que a camera grava dentro do .braw.

Isto e o achado que torna a decupagem barata: o ffprobe le so o CABECALHO do arquivo, sem
tocar nos gigabytes de video. Um clipe de 10 GB responde em milissegundos, e a camera ja
gravou cena, take, good_take, lente, interior/exterior e dia/noite la dentro.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .config import Config, resolve_tool


class MetadataError(RuntimeError):
    """Falha ao ler metadados, com mensagem acionavel."""


def _to_float(value: Any) -> float | None:
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return default


def _parse_fps(rate: str | None) -> float:
    """r_frame_rate vem como fracao, tipo '30/1' ou '30000/1001'."""
    if not rate or "/" not in rate:
        return _to_float(rate) or 0.0
    num, _, den = rate.partition("/")
    n, d = _to_float(num), _to_float(den)
    if not n or not d:
        return 0.0
    return round(n / d, 3)


def _clean(value: Any) -> str:
    """A camera grava campos vazios como string vazia; normaliza para ''."""
    text = str(value or "").strip()
    return "" if text.lower() in ("", "none", "null") else text


def _parse_good_take(value: Any) -> bool | None:
    text = _clean(value).lower()
    if text in ("true", "1", "yes", "sim"):
        return True
    if text in ("false", "0", "no", "nao"):
        return False
    return None


@dataclass
class ClipMetadata:
    """Tudo que da para saber de um clipe sem decodificar um unico frame."""

    path: Path
    filename: str
    size_bytes: int
    duration: float

    # Tecnico
    width: int = 0
    height: int = 0
    fps: float = 0.0
    timecode: str | None = None
    compression: str = ""
    has_audio: bool = False
    audio_channels: int = 0
    video_codec: str = ""

    # Producao — o que a camera anotou
    clip_number: str = ""
    production: str = ""
    director: str = ""
    scene: str = ""
    take: str = ""
    good_take: bool | None = None
    shot_type: str = ""
    reel: str = ""
    camera_type: str = ""
    camera_number: str = ""
    camera_operator: str = ""
    lens: str = ""
    environment: str = ""
    day_night: str = ""
    date_recorded: str = ""
    location: str = ""
    analog_gain: float | None = None

    @property
    def resolution(self) -> str:
        return f"{self.width}x{self.height}" if self.width else "—"

    @property
    def video_is_decodable(self) -> bool:
        """O ffmpeg consegue gerar imagem deste arquivo?

        Em .braw o codec de video aparece como 'unknown' (e proprietario), entao a resposta
        e nao — miniaturas so saem de um proxy. Em .mov/.mp4 comuns, sai do proprio arquivo.
        """
        return bool(self.video_codec) and self.video_codec != "unknown"

    @property
    def size_gb(self) -> float:
        return self.size_bytes / 1024**3

    @property
    def duration_str(self) -> str:
        """MM:SS.d, ou H:MM:SS quando passa de uma hora.

        Sem o caso de hora, uma entrevista de 1h30 aparecia como "90:00.0".
        """
        horas, resto = divmod(self.duration, 3600)
        mins, secs = divmod(resto, 60)
        if horas >= 1:
            return f"{int(horas)}:{int(mins):02d}:{int(secs):02d}"
        return f"{int(mins)}:{secs:04.1f}"

    @property
    def iso_hint(self) -> str:
        """analog_gain e o multiplicador sobre o ISO base. Util para achar cenas escuras."""
        if self.analog_gain is None:
            return ""
        return f"{self.analog_gain:.1f}x"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["path"] = str(self.path)
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ClipMetadata:
        d = dict(d)
        d["path"] = Path(d["path"])
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})


# Mapa tag do ffprobe -> campo do dataclass. Campos ausentes viram "" sem quebrar:
# nem toda camera grava tudo, e nem todo arquivo e .braw.
_TAG_MAP = {
    "clip_number": "clip_number",
    "production_name": "production",
    "director": "director",
    "scene": "scene",
    "take": "take",
    "shot_type": "shot_type",
    "reel_name": "reel",
    "camera_type": "camera_type",
    "camera_number": "camera_number",
    "camera_operator": "camera_operator",
    "lens_type": "lens",
    "environment": "environment",
    "day_night": "day_night",
    "date_recorded": "date_recorded",
    "location": "location",
    "braw_compression_ratio": "compression",
}


def read_metadata(path: Path, cfg: Config) -> ClipMetadata:
    """Le metadados de um arquivo de midia. Rapido: so o cabecalho."""
    if not path.is_file():
        raise MetadataError(f"arquivo nao encontrado: {path}")

    ffprobe = resolve_tool("ffprobe", cfg.tools.ffprobe_path)
    if not ffprobe:
        raise MetadataError(
            'ffprobe nao encontrado. Rode "braw-transcribe doctor" para diagnosticar.'
        )

    cmd = [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", "--", str(path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    except subprocess.TimeoutExpired as exc:
        raise MetadataError(f"ffprobe travou lendo {path.name}") from exc

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip().splitlines()
        raise MetadataError(f"ffprobe falhou em {path.name}: {stderr[-1] if stderr else '?'}")

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise MetadataError(f"saida do ffprobe ilegivel para {path.name}") from exc

    fmt = data.get("format", {})
    tags = fmt.get("tags", {}) or {}
    streams = data.get("streams", [])

    meta = ClipMetadata(
        path=path,
        filename=path.name,
        size_bytes=path.stat().st_size,
        duration=_to_float(fmt.get("duration")) or 0.0,
    )

    for tag, attr in _TAG_MAP.items():
        setattr(meta, attr, _clean(tags.get(tag)))
    meta.good_take = _parse_good_take(tags.get("good_take"))
    meta.analog_gain = _to_float(tags.get("analog_gain"))
    if not meta.clip_number:
        meta.clip_number = path.stem

    # Streams: video para resolucao/fps, audio para saber se da para transcrever.
    # Seleciona por codec_type, nunca por indice — no .braw o audio fica no indice 4.
    for s in streams:
        kind = s.get("codec_type")
        if kind == "video" and not meta.width:
            meta.width = _to_int(s.get("width"))
            meta.height = _to_int(s.get("height"))
            meta.fps = _parse_fps(s.get("r_frame_rate"))
            meta.video_codec = _clean(s.get("codec_name"))
        elif kind == "audio" and not meta.has_audio:
            meta.has_audio = True
            meta.audio_channels = _to_int(s.get("channels"))
        if not meta.timecode:
            meta.timecode = _clean((s.get("tags", {}) or {}).get("timecode")) or None

    if not meta.timecode:
        meta.timecode = _clean(tags.get("timecode")) or None
    if meta.duration <= 0:
        meta.duration = _to_float((streams[0] if streams else {}).get("duration")) or 0.0

    return meta


@dataclass
class MetadataSummary:
    """Numeros agregados de uma captacao — o cabecalho da folha de decupagem."""

    total_clips: int = 0
    total_duration: float = 0.0
    total_bytes: int = 0
    good_takes: int = 0
    bad_takes: int = 0
    unmarked_takes: int = 0
    without_audio: int = 0
    cameras: dict[str, int] = field(default_factory=dict)
    lenses: dict[str, int] = field(default_factory=dict)

    @property
    def total_gb(self) -> float:
        return self.total_bytes / 1024**3

    @property
    def duration_str(self) -> str:
        hours, rest = divmod(int(self.total_duration), 3600)
        mins, secs = divmod(rest, 60)
        return f"{hours}h {mins:02d}m {secs:02d}s"


def summarize(clips: list[ClipMetadata]) -> MetadataSummary:
    s = MetadataSummary()
    for c in clips:
        s.total_clips += 1
        s.total_duration += c.duration
        s.total_bytes += c.size_bytes
        if c.good_take is True:
            s.good_takes += 1
        elif c.good_take is False:
            s.bad_takes += 1
        else:
            s.unmarked_takes += 1
        if not c.has_audio:
            s.without_audio += 1
        if c.camera_type:
            key = f"{c.camera_type}{f' ({c.camera_number})' if c.camera_number else ''}"
            s.cameras[key] = s.cameras.get(key, 0) + 1
        if c.lens:
            s.lenses[c.lens] = s.lenses.get(c.lens, 0) + 1
    return s

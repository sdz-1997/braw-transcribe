"""Indice de decupagem: varre uma captacao e junta metadados, transcricao e miniaturas.

Desenhado em tres camadas de custo crescente, para que sempre exista algo util mesmo quando
falta insumo:

1. **Metadados** — instantaneo. So le cabecalho, funciona ate com os arquivos num drive de
   rede. Da cena, take, good_take, lente, timecode, duracao.
2. **Transcricao** — ~33x tempo real, usa o cache. Le so a trilha de audio (~0,4% do arquivo).
3. **Miniaturas** — precisa de proxy. Se nao houver, o indice sai sem imagem em vez de falhar.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import Config
from .metadata import ClipMetadata, MetadataSummary, read_metadata, summarize
from .models import Transcript
from .pipeline import find_media
from .thumbnails import extract_thumbnails, thumbnail_time

INDEX_FILENAME = "indice.json"
INDEX_VERSION = 1


@dataclass
class IndexSegment:
    """Trecho de fala reduzido ao essencial para busca e navegacao."""

    start: float
    end: float
    text: str
    speaker: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = {"start": self.start, "end": self.end, "text": self.text}
        if self.speaker:
            d["speaker"] = self.speaker
        return d


@dataclass
class ClipEntry:
    metadata: ClipMetadata
    segments: list[IndexSegment] = field(default_factory=list)
    thumbnails: list[str] = field(default_factory=list)  # caminhos relativos ao indice
    thumbnail_interval: float = 10.0
    thumbnail_note: str = ""
    transcript_note: str = ""
    diarization_note: str = ""

    @property
    def text(self) -> str:
        return " ".join(s.text.strip() for s in self.segments).strip()

    @property
    def has_transcript(self) -> bool:
        return bool(self.segments)

    @property
    def speakers(self) -> list[str]:
        """Locutores deste clipe, na ordem em que aparecem."""
        vistos: list[str] = []
        for s in self.segments:
            if s.speaker and s.speaker not in vistos:
                vistos.append(s.speaker)
        return vistos

    def to_dict(self) -> dict[str, Any]:
        return {
            "metadata": self.metadata.to_dict(),
            "segments": [s.to_dict() for s in self.segments],
            "thumbnails": self.thumbnails,
            "thumbnail_interval": self.thumbnail_interval,
            "thumbnail_note": self.thumbnail_note,
            "transcript_note": self.transcript_note,
            "diarization_note": self.diarization_note,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ClipEntry:
        return cls(
            metadata=ClipMetadata.from_dict(d["metadata"]),
            segments=[IndexSegment(**s) for s in d.get("segments", [])],
            thumbnails=d.get("thumbnails", []),
            thumbnail_interval=d.get("thumbnail_interval", 10.0),
            thumbnail_note=d.get("thumbnail_note", ""),
            transcript_note=d.get("transcript_note", ""),
            diarization_note=d.get("diarization_note", ""),
        )

    def thumbnail_seconds(self) -> list[float]:
        return [
            thumbnail_time(i, self.thumbnail_interval) for i in range(1, len(self.thumbnails) + 1)
        ]


@dataclass
class DecupagemIndex:
    root: Path
    created_at: str
    clips: list[ClipEntry] = field(default_factory=list)
    version: int = INDEX_VERSION
    # Rotulos na ORDEM DO INDICE global — que e a ordem posicional que o --nomes consome.
    # Diferente de all_speakers, que sai na ordem de aparicao.
    speaker_labels: list[str] = field(default_factory=list)

    @property
    def summary(self) -> MetadataSummary:
        return summarize([c.metadata for c in self.clips])

    @property
    def good_take_in_use(self) -> bool:
        """O campo good_take esta realmente sendo usado nesta captacao?

        A camera grava good_take=false por padrao, entao um clipe marcado como false so
        significa "descartado" se ALGUM clipe da captacao estiver marcado como true. Sem
        isso, exibiriamos a captacao inteira em vermelho — informacao falsa.
        """
        return any(c.metadata.good_take is True for c in self.clips)

    @property
    def all_speakers(self) -> list[str]:
        """Locutores de toda a captacao, na ordem de aparicao. Vazio = sem diarizacao."""
        vistos: list[str] = []
        for clip in self.clips:
            for nome in clip.speakers:
                if nome not in vistos:
                    vistos.append(nome)
        return vistos

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "root": str(self.root),
            "created_at": self.created_at,
            "speaker_labels": self.speaker_labels,
            "clips": [c.to_dict() for c in self.clips],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> DecupagemIndex:
        return cls(
            root=Path(d["root"]),
            created_at=d.get("created_at", ""),
            clips=[ClipEntry.from_dict(c) for c in d.get("clips", [])],
            version=d.get("version", INDEX_VERSION),
            speaker_labels=d.get("speaker_labels", []),
        )

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> DecupagemIndex:
        if not path.is_file():
            raise FileNotFoundError(
                f"indice nao encontrado: {path}\n"
                'Rode "braw-transcribe indexar <pasta>" antes de buscar.'
            )
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


def excluded(path: Path, padroes: list[str] | None) -> bool:
    """O clipe foi marcado para ficar de fora da decupagem?

    Casa por PEDACO do nome, sem caixa: "C236" pega C021_07250542_C236.braw. O usuario pensa
    nos clipes pelo numero final, nao pelo nome inteiro que a camera gera.

    Serve para bastidor, teste de camera e barriga de gravacao — material que existe no cartao
    mas nao faz parte da decupagem. Nada e apagado do disco: so nao entra no indice.
    """
    if not padroes:
        return False
    nome = path.stem.lower()
    return any(p.strip().lower() in nome for p in padroes if p.strip())


def _segments_from_transcript(transcript: Transcript) -> list[IndexSegment]:
    return [
        IndexSegment(
            start=s.start,
            end=s.end,
            text=s.text.replace("\n", " ").strip(),
            speaker=s.speaker,
        )
        for s in transcript.segments
        if s.text.strip()
    ]


@dataclass
class IndexProgress:
    """Evento de progresso, para a CLI desenhar sem acoplar ao terminal aqui."""

    current: int
    total: int
    clip: Path
    stage: str
    note: str = ""


def build_index(
    root: Path,
    cfg: Config,
    *,
    recursive: bool = True,
    transcribe: bool = True,
    thumbnails: bool = True,
    thumbnail_interval: float = 10.0,
    thumbnail_width: int = 960,
    max_thumbnails: int = 24,
    proxy_dirs: list[Path] | None = None,
    out_dir: Path,
    force_from: str | None = None,
    excluir: list[str] | None = None,
    on_progress=None,
) -> DecupagemIndex:
    """Monta o indice de uma captacao inteira.

    Um clipe problematico nunca derruba o indice: o erro vira anotacao na entrada dele.
    """
    from .asr import get_backend
    from .diarize import GlobalSpeakers

    files = find_media(root, recursive) if root.is_dir() else [root]
    files = [f for f in files if not excluded(f, excluir)]
    index = DecupagemIndex(
        root=root, created_at=datetime.now().astimezone().isoformat(timespec="seconds")
    )
    thumbs_dir = out_dir / "miniaturas"
    # Uma so identidade de voz para a captacao inteira: e o que faz "Locutor 1" significar a
    # mesma pessoa em todos os clipes, e portanto o que faz o filtro por voz do HTML valer.
    speakers = GlobalSpeakers(cfg) if cfg.diarize.enabled else None

    def report(i: int, path: Path, stage: str, note: str = "") -> None:
        """Funcao livre, com os valores do loop passados explicitamente.

        Um closure capturando `i`/`path` do loop os leria por referencia — funcionaria hoje,
        mas quebraria em silencio se o relato virasse assincrono.
        """
        if on_progress:
            on_progress(IndexProgress(i, len(files), path, stage, note))

    backend = None
    try:
        for i, path in enumerate(files, start=1):
            report(i, path, "metadados")
            try:
                meta = read_metadata(path, cfg)
            except Exception as exc:  # noqa: BLE001 — um clipe ruim nao para a indexacao
                report(i, path, "erro", str(exc))
                continue

            entry = ClipEntry(metadata=meta, thumbnail_interval=thumbnail_interval)

            if transcribe:
                if not meta.has_audio:
                    entry.transcript_note = "clipe sem trilha de audio"
                else:
                    report(i, path, "transcrevendo")
                    try:
                        if backend is None:
                            backend = get_backend(cfg.asr.backend)
                            backend.load(cfg)
                        from .pipeline import transcribe_cached

                        transcript, _, _, diar = transcribe_cached(
                            path,
                            cfg,
                            force_from=force_from,
                            backend_instance=backend,
                            speakers=speakers,
                        )
                        entry.segments = _segments_from_transcript(transcript)
                        if cfg.diarize.enabled and not diar.available:
                            entry.diarization_note = diar.note
                    except Exception as exc:  # noqa: BLE001
                        entry.transcript_note = f"falhou: {exc}"

            if thumbnails:
                report(i, path, "miniaturas")
                try:
                    result = extract_thumbnails(
                        meta,
                        thumbs_dir,
                        cfg,
                        interval=thumbnail_interval,
                        width=thumbnail_width,
                        max_frames=max_thumbnails,
                        proxy_dirs=proxy_dirs,
                    )
                    entry.thumbnails = [
                        img.relative_to(out_dir).as_posix() for img in result.images
                    ]
                    entry.thumbnail_note = result.reason
                except Exception as exc:  # noqa: BLE001
                    entry.thumbnail_note = f"falhou: {exc}"

            index.clips.append(entry)
            report(i, path, "pronto")
    finally:
        if backend is not None:
            backend.unload()

    if speakers is not None:
        index.speaker_labels = speakers.labels
    return index


def search(
    index: DecupagemIndex, query: str, *, only_good: bool = False
) -> list[tuple[ClipEntry, IndexSegment]]:
    """Busca texto na transcricao de toda a captacao.

    Devolve pares (clipe, trecho) para que a CLI possa mostrar arquivo + timecode.
    """
    needle = query.strip().lower()
    if not needle:
        return []
    hits: list[tuple[ClipEntry, IndexSegment]] = []
    for clip in index.clips:
        if only_good and clip.metadata.good_take is not True:
            continue
        for seg in clip.segments:
            if needle in seg.text.lower():
                hits.append((clip, seg))
    return hits


def timecode_at(meta: ClipMetadata, seconds: float) -> str:
    """Converte um offset em segundos para o timecode absoluto do clipe (HH:MM:SS:FF).

    Timecode conta na taxa NOMINAL (24, 30), nao na real (23,976, 29,97) — e por isso que
    non-drop timecode desvia do relogio de parede. Usar a taxa real para converter o
    timecode base fazia 01:00:00:00 a 23,976 virar 00:59:56:10, quase 4 s de erro. O offset,
    esse sim, usa a taxa real: sao quadros que passaram de verdade.
    """
    fps = meta.fps or 24.0
    nominal = int(round(fps)) or 24

    total_frames = int(round(seconds * fps))  # quadros reais decorridos
    base = meta.timecode
    if base and len(base.split(":")) == 4:
        try:
            h, m, s, f = (int(x) for x in base.split(":"))
            total_frames += (h * 3600 + m * 60 + s) * nominal + f
        except ValueError:
            pass  # timecode malformado: trata como se nao houvesse

    quadro = total_frames % nominal
    total_seconds = total_frames // nominal
    h = total_seconds // 3600
    m = (total_seconds // 60) % 60
    s = total_seconds % 60
    return f"{h:02d}:{m:02d}:{s:02d}:{quadro:02d}"


def elapsed_str(started: float) -> str:
    delta = time.perf_counter() - started
    mins, secs = divmod(delta, 60)
    return f"{int(mins)}m {secs:04.1f}s" if mins else f"{secs:.1f}s"

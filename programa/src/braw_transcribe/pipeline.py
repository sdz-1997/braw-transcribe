"""Orquestracao do pipeline, com cache por etapa.

Cada etapa grava seu resultado em .cache/<hash>/. Isso da de graca: retomada apos falha,
re-render de legendas sem re-transcrever, e testabilidade por etapa.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path

from .asr import get_backend
from .config import Config
from .diarize import DiarizationResult, GlobalSpeakers, assign_speakers, cached_diarization
from .extract import ExtractError, extract_audio
from .models import ProbeResult, Transcript
from .postprocess import filter_hallucinations, load_glossary, split_for_subtitles
from .postprocess.hallucination import DroppedSegment
from .preprocess import normalize_loudness
from .probe import ProbeError
from .probe import probe as probe_file

MEDIA_EXTENSIONS = {
    ".braw",
    ".mov",
    ".mp4",
    ".mxf",
    ".mkv",
    ".avi",
    ".wav",
    ".mp3",
    ".m4a",
    ".flac",
}

STAGES = ("extract", "preprocess", "asr", "post")


@dataclass
class Result:
    source: Path
    ok: bool
    outputs: list[Path]
    duration_audio: float = 0.0
    elapsed: float = 0.0
    dropped: list[DroppedSegment] = None  # type: ignore[assignment]
    error: str = ""
    skipped_reason: str = ""
    num_speakers: int = 0
    diarization_note: str = ""  # preenchido so quando a diarizacao foi pedida e nao saiu

    @property
    def speed_factor(self) -> float:
        return self.duration_audio / self.elapsed if self.elapsed > 0 else 0.0


def cache_key(path: Path, cfg: Config) -> str:
    """Hash do arquivo + config que afeta o resultado.

    So entra o que muda a transcricao. Trocar o formato de saida NAO pode invalidar o
    transcript — e a diferenca entre um cache util e um cache decorativo.
    """
    stat = path.stat()
    relevant = {
        "path": str(path.resolve()),
        "size": stat.st_size,
        "mtime": int(stat.st_mtime),
        "asr": cfg.asr.model_dump(),
        "vad": cfg.vad.model_dump(),
        "track": cfg.input.audio_track,
        # O glossario vira initial_prompt e ENVIESA o decoder, entao muda a transcricao.
        # Sem ele na chave, editar o glossario nao invalidava nada e os termos novos eram
        # ignorados em silencio — o usuario acharia que estavam valendo.
        "glossary": _glossary_stamp(cfg.postprocess.glossary_file),
    }
    blob = json.dumps(relevant, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


def _glossary_stamp(glossary_file: str) -> str:
    """Identidade do glossario: caminho + tamanho + mtime. Vazio quando nao ha glossario."""
    if not glossary_file:
        return ""
    p = Path(glossary_file).expanduser()
    try:
        st = p.stat()
    except OSError:
        return f"{p}:ausente"
    return f"{p}:{st.st_size}:{int(st.st_mtime)}"


def find_media(entrada: Path, recursive: bool) -> list[Path]:
    """Arquivos de midia de uma pasta. Pastas de PROXY sao puladas.

    O proxy e uma copia leve de um clipe que JA esta na lista. Sem esta excecao a captacao
    sai duplicada: medido no material real, 18 clipes viraram 36 assim que os proxies foram
    gerados — cada fala aparecendo duas vezes na folha, e a GPU transcrevendo o mesmo audio
    de novo. O Blackmagic Proxy Generator grava exatamente dentro da pasta que o
    `find_proxy` procura, entao os dois lados precisam conhecer a mesma lista de nomes.

    Arquivo apontado EXPLICITAMENTE continua valendo: ali o usuario sabe o que pediu.
    """
    from .thumbnails import PROXY_DIR_NAMES

    if entrada.is_file():
        return [entrada]
    pattern = "**/*" if recursive else "*"
    proxies = {n.lower() for n in PROXY_DIR_NAMES}
    return sorted(
        p
        for p in entrada.glob(pattern)
        if p.is_file()
        and p.suffix.lower() in MEDIA_EXTENSIONS
        and not any(parte.lower() in proxies for parte in p.relative_to(entrada).parts[:-1])
    )


def transcribe_cached(
    source: Path,
    cfg: Config,
    *,
    audio_from: Path | None = None,
    force_from: str | None = None,
    backend_instance=None,
    probe_result: ProbeResult | None = None,
    speakers: GlobalSpeakers | None = None,
) -> tuple[Transcript, list[DroppedSegment], ProbeResult, DiarizationResult]:
    """Transcreve um arquivo e devolve o resultado, SEM escrever saidas.

    Usada tanto pelo `run` quanto pelo `indexar`. Cada etapa consulta o cache em disco, entao
    reindexar uma captacao ja transcrita nao paga o custo do ASR de novo.

    O DiarizationResult vem junto para o chamador poder AVISAR quando a diarizacao foi pedida
    e nao aconteceu (modelo ausente, por exemplo). Falhar calado aqui faria o usuario achar
    que o material so tem uma voz.
    """
    probe_result = probe_result or probe_file(source, cfg)

    key = cache_key(source, cfg)
    cache_dir = cfg.performance.resolved_cache_dir() / key
    cache_dir.mkdir(parents=True, exist_ok=True)

    force_idx = STAGES.index(force_from) if force_from in STAGES else len(STAGES)

    def stale(stage: str) -> bool:
        return STAGES.index(stage) >= force_idx

    # --- extract ---
    raw_wav = cache_dir / "audio.wav"
    if audio_from is not None:
        audio_probe = probe_file(audio_from, cfg)
        extract_audio(audio_probe, raw_wav, cfg, overwrite=True)
    elif stale("extract") or not raw_wav.is_file():
        extract_audio(probe_result, raw_wav, cfg, overwrite=True)

    # --- preprocess ---
    norm_wav = cache_dir / "audio_norm.wav"
    if stale("preprocess") or not norm_wav.is_file():
        normalize_loudness(raw_wav, norm_wav, cfg)

    # --- asr ---
    transcript_path = cache_dir / "transcript.json"
    if stale("asr") or not transcript_path.is_file():
        glossary = load_glossary(cfg.postprocess.glossary_file or None)
        prompt = glossary.as_prompt() or None
        backend = backend_instance or get_backend(cfg.asr.backend)
        transcript = backend.transcribe(norm_wav, cfg, initial_prompt=prompt)
        transcript.source_path = source
        transcript.source_timecode = probe_result.timecode
        if transcript.duration <= 0:
            transcript.duration = probe_result.duration
        transcript_path.write_text(
            json.dumps(transcript.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
    else:
        transcript = Transcript.from_dict(json.loads(transcript_path.read_text(encoding="utf-8")))

    # --- postprocess ---
    glossary = load_glossary(cfg.postprocess.glossary_file or None)
    transcript, dropped = filter_hallucinations(transcript, cfg)
    transcript = glossary.apply(transcript)

    # --- diarizacao (opcional) ---
    # Depois do filtro de alucinacao de proposito: nao vale gastar CPU rotulando trecho que
    # vai ser descartado. Tem cache proprio, fora da cache_key — ligar ou desligar o recurso
    # NAO pode invalidar a transcricao, senao ativar isto re-transcreveria a captacao inteira.
    diar = DiarizationResult(note="diarizacao desligada")
    if cfg.diarize.enabled:
        diar = cached_diarization(norm_wav, cache_dir, cfg, force=stale("asr"))
        # `speakers` so existe quando ha mais de um clipe. Nele, o mesmo locutor recebe o
        # mesmo numero em toda a captacao; sem ele, a numeracao vale so dentro deste clipe.
        mapa = speakers.resolve(diar.signatures) if speakers else None
        transcript, _ = assign_speakers(transcript, diar, cfg, mapa)

    return transcript, dropped, probe_result, diar


def process_one(
    source: Path,
    cfg: Config,
    *,
    out_dir: Path | None = None,
    formats: list[str] | None = None,
    audio_from: Path | None = None,
    force_from: str | None = None,
    backend_instance=None,
    speakers: GlobalSpeakers | None = None,
) -> Result:
    """Processa um arquivo. Excecoes viram Result(ok=False) — um clipe ruim nao derruba o lote."""
    from .outputs import write_all

    started = time.perf_counter()
    formats = formats or cfg.output.formats
    # -o > [output].directory > ao lado do arquivo original
    if out_dir is None:
        out_dir = Path(cfg.output.directory) if cfg.output.directory else source.parent

    try:
        probe_result = probe_file(source, cfg)
    except ProbeError as exc:
        return Result(source, False, [], error=str(exc))

    if not probe_result.has_audio and audio_from is None:
        return Result(
            source,
            True,
            [],
            skipped_reason="sem trilha de audio",
            duration_audio=probe_result.duration,
        )

    try:
        transcript, dropped, probe_result, diar = transcribe_cached(
            source,
            cfg,
            audio_from=audio_from,
            force_from=force_from,
            backend_instance=backend_instance,
            probe_result=probe_result,
            speakers=speakers,
        )
        transcript = split_for_subtitles(transcript, cfg.subtitle)
        written = write_all(
            transcript,
            out_dir,
            source.stem,
            formats,
            organize_by_type=cfg.output.organize_by_type,
            speaker_prefix=cfg.diarize.speaker_in_subtitles,
        )
    except (ExtractError, ProbeError, RuntimeError, ValueError, OSError) as exc:
        return Result(source, False, [], error=str(exc), elapsed=time.perf_counter() - started)

    return Result(
        source=source,
        ok=True,
        outputs=written,
        duration_audio=probe_result.duration,
        elapsed=time.perf_counter() - started,
        dropped=dropped,
        num_speakers=diar.num_speakers,
        diarization_note="" if diar.available else diar.note if cfg.diarize.enabled else "",
    )

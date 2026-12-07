"""Escrita dos formatos de saida.

TODOS os arquivos sao gravados em UTF-8 explicito. No Windows o padrao seria o codepage ANSI,
e acento em SRT gravado em ANSI vira lixo no player. Ver docs/09.
"""

from __future__ import annotations

import json
from pathlib import Path

from .models import Transcript

ENCODING = "utf-8"


def _srt_time(seconds: float) -> str:
    """HH:MM:SS,mmm — virgula, conforme a especificacao do SRT."""
    if seconds < 0:
        seconds = 0.0
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _vtt_time(seconds: float) -> str:
    """HH:MM:SS.mmm — ponto, conforme a especificacao do WebVTT."""
    return _srt_time(seconds).replace(",", ".")


def _cue_text(seg, speaker_prefix: bool) -> str:
    """Texto de uma legenda, com ou sem o nome de quem fala.

    Prefixo DESLIGADO por padrao: legenda vai queimada na tela, e o `.srt` existente do
    usuario ja entra no Premiere assim. Ligar isto muda o que aparece no video — e escolha
    dele, nao efeito colateral de ativar a diarizacao.
    """
    texto = seg.text.strip()
    if speaker_prefix and seg.speaker:
        return f"[{seg.speaker}] {texto}"
    return texto


def write_srt(transcript: Transcript, path: Path, *, speaker_prefix: bool = False) -> Path:
    lines: list[str] = []
    for i, seg in enumerate(transcript.segments, start=1):
        lines.append(str(i))
        lines.append(f"{_srt_time(seg.start)} --> {_srt_time(seg.end)}")
        lines.append(_cue_text(seg, speaker_prefix))
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding=ENCODING)
    return path


def write_vtt(transcript: Transcript, path: Path, *, speaker_prefix: bool = False) -> Path:
    lines: list[str] = ["WEBVTT", ""]
    for seg in transcript.segments:
        lines.append(f"{_vtt_time(seg.start)} --> {_vtt_time(seg.end)}")
        lines.append(_cue_text(seg, speaker_prefix))
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding=ENCODING)
    return path


def write_json(transcript: Transcript, path: Path, *, speaker_prefix: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(transcript.to_dict(), ensure_ascii=False, indent=2),
        encoding=ENCODING,
    )
    return path


def write_txt(transcript: Transcript, path: Path, *, speaker_prefix: bool = False) -> Path:
    """Texto corrido. Com diarizacao, vira falas rotuladas — que e como se le um roteiro."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not any(s.speaker for s in transcript.segments):
        path.write_text(transcript.text + "\n", encoding=ENCODING)
        return path

    linhas: list[str] = []
    atual: str | None = None
    bloco: list[str] = []
    for seg in transcript.segments:
        if seg.speaker != atual and bloco:
            linhas.append(f"{atual}: {' '.join(bloco)}".strip())
            bloco = []
        atual = seg.speaker
        # As quebras vem da divisao em linhas de LEGENDA. Aqui e texto para ler: mante-las
        # picotaria a fala no meio da frase, do jeito errado.
        texto = " ".join(seg.text.split())
        if texto:
            bloco.append(texto)
    if bloco:
        linhas.append(f"{atual}: {' '.join(bloco)}".strip())
    path.write_text("\n\n".join(linhas) + "\n", encoding=ENCODING)
    return path


def write_markdown(transcript: Transcript, path: Path, *, speaker_prefix: bool = False) -> Path:
    src = transcript.source_path.name
    lines = [f"# Transcricao — {src}", ""]
    mins, secs = divmod(transcript.duration, 60)
    lines.append(f"- **Duracao:** {int(mins)}:{secs:05.2f}")
    lines.append(f"- **Idioma:** {transcript.language}")
    lines.append(f"- **Modelo:** {transcript.backend} / {transcript.model}")
    if transcript.source_timecode:
        lines.append(f"- **Timecode de origem:** {transcript.source_timecode}")
    lines.append("")

    current: str | None = None
    for seg in transcript.segments:
        if seg.speaker and seg.speaker != current:
            current = seg.speaker
            lines.append(f"\n**{seg.speaker}:**\n")
        stamp = _srt_time(seg.start)[:8]
        lines.append(f"`[{stamp}]` {seg.text.strip()}")
        lines.append("")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding=ENCODING)
    return path


WRITERS = {
    "srt": write_srt,
    "vtt": write_vtt,
    "json": write_json,
    "txt": write_txt,
    "md": write_markdown,
}

# Em que subpasta cada formato cai quando organize_by_type esta ligado.
# Legenda vai para o editor de video; transcricao e para ler ou processar.
SUBFOLDERS = {
    "srt": "legendas",
    "vtt": "legendas",
    "txt": "transcricoes",
    "md": "transcricoes",
    "json": "transcricoes",
}


def write_all(
    transcript: Transcript,
    out_dir: Path,
    stem: str,
    formats: list[str],
    *,
    organize_by_type: bool = False,
    speaker_prefix: bool = False,
) -> list[Path]:
    written: list[Path] = []
    for fmt in formats:
        key = fmt.strip().lower()
        writer = WRITERS.get(key)
        if writer is None:
            raise ValueError(f"formato desconhecido: {fmt}. Disponiveis: {', '.join(WRITERS)}")
        target = out_dir / SUBFOLDERS[key] if organize_by_type else out_dir
        written.append(writer(transcript, target / f"{stem}.{key}", speaker_prefix=speaker_prefix))
    return written

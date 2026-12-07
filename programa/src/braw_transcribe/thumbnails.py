"""Miniaturas para a folha de decupagem.

O ffmpeg NAO decodifica o video do .braw — o codec e proprietario. Entao as miniaturas saem
de um proxy H.264/H.265, tipicamente gerado pelo Blackmagic Proxy Generator (gratuito, vem
com o Resolve, trabalha por watch folder e grava numa subpasta "Proxy").

Se nao houver proxy, a folha de decupagem continua funcionando — so sem imagem. Metadados e
transcricao nao dependem disto.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from .config import Config, resolve_tool
from .metadata import ClipMetadata

# Onde o Blackmagic Proxy Generator e os fluxos comuns costumam deixar os proxies.
PROXY_DIR_NAMES = ("Proxy", "Proxies", "proxy", "proxies")
PROXY_EXTENSIONS = (".mov", ".mp4", ".mxf", ".mkv")
# O Proxy Generator anexa sufixos ao nome do arquivo original.
PROXY_SUFFIXES = ("", "_proxy", "_Proxy", "_PROXY")


@dataclass
class ThumbnailSet:
    clip: Path
    images: list[Path]
    source: Path | None  # de onde as imagens sairam (proxy ou o proprio arquivo)
    reason: str = ""  # preenchido quando nao deu para gerar


def find_proxy(clip: Path, extra_dirs: list[Path] | None = None) -> Path | None:
    """Procura um proxy correspondente ao clipe.

    Ordem: subpasta Proxy/ ao lado do clipe, depois pasta irma, depois pastas extras
    passadas pelo usuario.
    """
    candidates_dirs: list[Path] = []
    for name in PROXY_DIR_NAMES:
        candidates_dirs.append(clip.parent / name)
        candidates_dirs.append(clip.parent.parent / name)
    if extra_dirs:
        candidates_dirs.extend(extra_dirs)

    for directory in candidates_dirs:
        if not directory.is_dir():
            continue
        for suffix in PROXY_SUFFIXES:
            for ext in PROXY_EXTENSIONS:
                candidate = directory / f"{clip.stem}{suffix}{ext}"
                if candidate.is_file():
                    return candidate
        # Busca recursiva rasa: o Proxy Generator espelha a arvore de pastas
        for ext in PROXY_EXTENSIONS:
            matches = sorted(directory.rglob(f"{clip.stem}*{ext}"))
            if matches:
                return matches[0]
    return None


def _ffmpeg_bin(cfg: Config) -> str:
    path = resolve_tool("ffmpeg", cfg.tools.ffmpeg_path)
    if not path:
        raise RuntimeError('ffmpeg nao encontrado. Rode "braw-transcribe doctor".')
    return path


def extract_thumbnails(
    meta: ClipMetadata,
    out_dir: Path,
    cfg: Config,
    *,
    interval: float = 10.0,
    width: int = 320,
    max_frames: int = 24,
    proxy_dirs: list[Path] | None = None,
    overwrite: bool = False,
) -> ThumbnailSet:
    """Gera miniaturas de um clipe, a cada `interval` segundos.

    Usa o proxy quando existe. Se o proprio arquivo for decodificavel (mov/mp4 comum), usa
    ele direto. Em .braw sem proxy, devolve o motivo em vez de falhar — a folha de
    decupagem tem que sair de qualquer jeito.
    """
    source = find_proxy(meta.path, proxy_dirs)
    if source is None:
        if meta.video_is_decodable:
            source = meta.path
        else:
            return ThumbnailSet(
                clip=meta.path,
                images=[],
                source=None,
                reason="sem proxy (o ffmpeg nao decodifica video BRAW)",
            )

    clip_dir = out_dir / meta.path.stem
    existing = sorted(clip_dir.glob("*.jpg"))
    if existing and not overwrite:
        return ThumbnailSet(clip=meta.path, images=existing, source=source)

    clip_dir.mkdir(parents=True, exist_ok=True)
    for old in existing:
        old.unlink()

    # fps=1/interval extrai um frame a cada `interval` segundos.
    fps_expr = f"fps=1/{interval:g}" if interval > 0 else "fps=1"
    cmd = [
        _ffmpeg_bin(cfg),
        "-v",
        "error",
        "-y" if overwrite else "-n",
        "-i",
        str(source),
        "-vf",
        f"{fps_expr},scale={width}:-2",
        "-frames:v",
        str(max_frames),
        "-q:v",
        "5",
        str(clip_dir / "%03d.jpg"),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, check=False)
    except subprocess.TimeoutExpired:
        return ThumbnailSet(meta.path, [], source, reason="ffmpeg travou gerando miniaturas")

    images = sorted(clip_dir.glob("*.jpg"))
    if proc.returncode != 0 and not images:
        stderr = (proc.stderr or "").strip().splitlines()
        return ThumbnailSet(
            meta.path, [], source, reason=f"ffmpeg falhou: {stderr[-1] if stderr else '?'}"
        )
    return ThumbnailSet(clip=meta.path, images=images, source=source)


def thumbnail_time(index: int, interval: float) -> float:
    """Segundo aproximado que a miniatura de indice `index` (base 1) representa."""
    return max(0.0, (index - 1) * interval)

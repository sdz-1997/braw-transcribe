"""Validacao de ambiente.

Existe por causa do campo minado documentado em docs/09-ambiente-windows.md: Python novo
demais, GPU Blackwell (sm_120) e FFmpeg em caminho fragil. Quando algo quebrar, este e o
primeiro comando a rodar.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .config import Config, resolve_tool

# Minimos para RTX 50 (Blackwell / sm_120) — ver docs/09
MIN_CTRANSLATE2 = (4, 5, 0)
MIN_TORCH = (2, 7, 1)
BLACKWELL_CAPABILITY = (12, 0)

OK = "ok"
WARN = "warn"
FAIL = "fail"


@dataclass
class Check:
    name: str
    status: str
    detail: str
    hint: str = ""


def _version_tuple(v: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in v.split("+")[0].split("."):
        if chunk.isdigit():
            parts.append(int(chunk))
        else:
            break
    return tuple(parts)


def check_python() -> Check:
    v = sys.version_info
    got = f"{v.major}.{v.minor}.{v.micro}"
    if (v.major, v.minor) == (3, 12):
        return Check("Python", OK, got)
    if (v.major, v.minor) > (3, 12):
        return Check(
            "Python",
            FAIL,
            got,
            "Novo demais: PyTorch/CTranslate2 nao publicam wheels. Use 'uv run' com Python 3.12.",
        )
    return Check("Python", WARN, got, "Projeto foi desenhado para 3.12.")


def check_ffmpeg(cfg: Config) -> list[Check]:
    checks: list[Check] = []
    for tool, configured in (
        ("ffmpeg", cfg.tools.ffmpeg_path),
        ("ffprobe", cfg.tools.ffprobe_path),
    ):
        path = resolve_tool(tool, configured)
        if not path:
            checks.append(
                Check(
                    tool,
                    FAIL,
                    "nao encontrado",
                    f"Instale o FFmpeg e ponha no PATH, ou fixe [tools].{tool}_path no config.toml",
                )
            )
            continue
        try:
            out = subprocess.run(
                [path, "-version"], capture_output=True, text=True, timeout=15, check=False
            )
            first = out.stdout.splitlines()[0] if out.stdout else "?"
            version = first.split(" ")[2] if len(first.split(" ")) > 2 else "?"
        except (OSError, subprocess.SubprocessError) as exc:
            checks.append(Check(tool, FAIL, f"falhou ao executar: {exc}"))
            continue

        hint = ""
        status = OK
        if "Downloads" in path:
            status = WARN
            hint = (
                "Esta em Downloads (caminho fragil). "
                "Mova para C:\\tools\\ffmpeg ou fixe no config.toml"
            )
        checks.append(Check(tool, status, f"{version} em {path}", hint))
    return checks


def check_torch() -> list[Check]:
    try:
        import torch
    except ImportError:
        return [
            Check(
                "PyTorch",
                WARN,
                "nao instalado",
                "Fase 2. Instale com: uv pip install torch --index-url "
                "https://download.pytorch.org/whl/cu128",
            )
        ]

    checks: list[Check] = []
    tv = _version_tuple(torch.__version__)
    if tv < MIN_TORCH:
        checks.append(
            Check(
                "PyTorch",
                FAIL,
                torch.__version__,
                f"Minimo {'.'.join(map(str, MIN_TORCH))} para sm_120 (Blackwell)",
            )
        )
    elif "cu12" not in torch.__version__:
        checks.append(
            Check("PyTorch", WARN, torch.__version__, "Build sem CUDA 12 aparente; esperado cu128")
        )
    else:
        checks.append(Check("PyTorch", OK, torch.__version__))

    if not torch.cuda.is_available():
        checks.append(
            Check(
                "CUDA",
                FAIL,
                "indisponivel",
                "GPU nao acessivel. Confira driver e o build cu128 do torch.",
            )
        )
        return checks

    name = torch.cuda.get_device_name(0)
    cap = torch.cuda.get_device_capability(0)
    total = torch.cuda.get_device_properties(0).total_memory / 1024**3
    free = torch.cuda.mem_get_info()[0] / 1024**3
    checks.append(Check("GPU", OK, f"{name} — cap {cap[0]}.{cap[1]}, {total:.1f} GB"))
    checks.append(Check("VRAM livre", OK if free > 5 else WARN, f"{free:.1f} GB"))
    return checks


def check_ctranslate2() -> Check:
    try:
        import ctranslate2
    except ImportError:
        return Check(
            "CTranslate2",
            WARN,
            "nao instalado",
            "Fase 2. Instale com: uv pip install 'ctranslate2>=4.5.0' faster-whisper",
        )
    v = _version_tuple(ctranslate2.__version__)
    if v < MIN_CTRANSLATE2:
        return Check(
            "CTranslate2",
            FAIL,
            ctranslate2.__version__,
            f"Minimo {'.'.join(map(str, MIN_CTRANSLATE2))} para sm_120 (Blackwell)",
        )
    return Check("CTranslate2", OK, ctranslate2.__version__)


def check_compute_type(cfg: Config) -> Check:
    """A armadilha mais cara desta maquina.

    int8 quebra com 'cuBLAS NOT_SUPPORTED' em Blackwell. Com 16 GB de VRAM, float16 nao
    custa nada. Ver docs/09-ambiente-windows.md.
    """
    ct = cfg.asr.compute_type
    if ct != "int8":
        return Check("compute_type", OK, ct)

    is_blackwell = False
    try:
        import torch

        if torch.cuda.is_available():
            is_blackwell = torch.cuda.get_device_capability(0) >= BLACKWELL_CAPABILITY
    except ImportError:
        pass

    if is_blackwell and cfg.asr.device == "cuda":
        return Check(
            "compute_type",
            FAIL,
            "int8 em GPU Blackwell",
            "int8 quebra com 'cuBLAS NOT_SUPPORTED' em sm_120. Use compute_type = \"float16\".",
        )
    return Check("compute_type", WARN, ct, "Preferir float16 nesta maquina.")


def check_model_cache() -> Check:
    hf_home = os.environ.get("HF_HOME")
    root = Path(hf_home) if hf_home else Path.home() / ".cache" / "huggingface"
    if not root.exists():
        return Check(
            "Cache de modelos",
            WARN,
            f"{root} (ainda nao existe)",
            "Considere HF_HOME em S:\\models\\huggingface — os modelos somam varios GB.",
        )
    try:
        free = shutil.disk_usage(root).free / 1024**3
    except OSError:
        free = -1.0
    status = OK if free < 0 or free > 20 else WARN
    return Check("Cache de modelos", status, f"{root} — {free:.0f} GB livres")


def check_diarizacao(cfg: Config) -> Check:
    """Recurso opcional: ausencia e OK, nao falha.

    So vira WARN quando o usuario LIGOU a diarizacao e o modelo nao esta la — ai o silencio
    seria pior, porque a transcricao sairia sem locutor nenhum e parecendo normal.
    """
    from .diarize import model_paths, models_present

    try:
        import sherpa_onnx  # noqa: F401
    except ImportError:
        status = WARN if cfg.diarize.enabled else OK
        return Check(
            "Diarizacao",
            status,
            "sherpa-onnx nao instalado",
            "uv pip install sherpa-onnx" if cfg.diarize.enabled else "",
        )

    if not models_present(cfg):
        status = WARN if cfg.diarize.enabled else OK
        return Check(
            "Diarizacao",
            status,
            "modelos nao baixados",
            "braw-transcribe models --baixar-diarizacao (~33 MB)",
        )

    tamanho = sum(p.stat().st_size for p in model_paths(cfg)) / 1024**2
    quantos = cfg.diarize.num_speakers
    detalhe = "automatico" if quantos < 0 else f"{quantos} locutores"
    return Check("Diarizacao", OK, f"pronta ({tamanho:.0f} MB, {detalhe})")


def run_all(cfg: Config) -> list[Check]:
    checks: list[Check] = [check_python()]
    checks.extend(check_ffmpeg(cfg))
    checks.extend(check_torch())
    checks.append(check_ctranslate2())
    checks.append(check_compute_type(cfg))
    checks.append(check_model_cache())
    checks.append(check_diarizacao(cfg))
    return checks

"""Carregamento de configuracao.

Precedencia: flag de CLI > ./config.toml > ~/.braw-transcribe/config.toml > padroes.
"""

from __future__ import annotations

import shutil
import tomllib
from pathlib import Path  # noqa: TC003 — usado em runtime por resolved_cache_dir

from pydantic import BaseModel, Field


class ToolsConfig(BaseModel):
    ffmpeg_path: str = ""
    ffprobe_path: str = ""


class InputConfig(BaseModel):
    audio_track: str | int = "downmix"
    recursive: bool = False


class OutputConfig(BaseModel):
    formats: list[str] = Field(default_factory=lambda: ["srt", "json"])
    directory: str = ""
    overwrite: bool = False
    # Separa legendas de transcricoes em subpastas, para nao virar sopa de arquivos
    organize_by_type: bool = True


class ASRConfig(BaseModel):
    backend: str = "faster-whisper"
    model: str = "large-v3"
    device: str = "cuda"
    compute_type: str = "float16"
    language: str = "pt"
    batch_size: int = 8
    beam_size: int = 5
    condition_on_previous_text: bool = False


class VADConfig(BaseModel):
    enabled: bool = True
    min_silence_duration_ms: int = 500
    speech_pad_ms: int = 200


class PostprocessConfig(BaseModel):
    glossary_file: str = ""
    drop_hallucinations: bool = True
    max_compression_ratio: float = 2.4
    min_avg_logprob: float = -1.0
    max_no_speech_prob: float = 0.6


class SubtitleConfig(BaseModel):
    max_line_length: int = 42
    max_lines: int = 2
    max_cps: int = 17
    min_duration: float = 0.833
    max_duration: float = 7.0


class DecupagemConfig(BaseModel):
    """Folha de decupagem: indice navegavel da captacao."""

    # Vazio = <pasta de saida>/decupagem
    directory: str = ""
    recursive: bool = True
    transcribe: bool = True
    thumbnails: bool = True
    thumbnail_interval: float = 10.0  # segundos entre miniaturas
    # 960 e nao 320: na folha de decupagem a miniatura e exibida em ~250 px, mas ela AMPLIA
    # com um clique — e o motivo de existir e o usuario precisar ver a imagem. Com 320 px de
    # origem a ampliacao saia borrada, que e o mesmo que nao ter. Custo: ~200 KB por quadro.
    thumbnail_width: int = 960
    max_thumbnails: int = 24
    # Pastas extras onde procurar proxies, alem de Proxy/ ao lado do clipe
    proxy_dirs: list[str] = Field(default_factory=list)
    # Clipes que NAO entram na decupagem: bastidor, teste de camera, barriga de gravacao.
    # Casa por pedaco do nome, entao "C236" pega C021_07250542_C236.braw.
    excluir: list[str] = Field(default_factory=list)


class DiarizeConfig(BaseModel):
    """Diarizacao: descobrir QUEM fala em cada trecho.

    Desligada por padrao. Custa ~5x tempo real em CPU e so faz sentido quando ha mais de uma
    voz na trilha — que e o caso de entrevista e de gravacao com deixa por voz, nao o de
    narracao.
    """

    enabled: bool = False
    # -1 = descobrir sozinho. Medido no material do usuario: o automatico estilhaca (14 a 16
    # locutores num clipe de duas vozes), porque o microfone da camera pega a sala inteira.
    # Quando voce sabe quantas pessoas falam, DIGA — a qualidade muda de figura.
    num_speakers: int = -1
    # So vale quando num_speakers = -1. Maior = agrupa mais.
    threshold: float = 0.5
    # Semelhanca minima para considerar que a voz de um clipe e a MESMA de outro clipe.
    # 0,7 NAO e chute: medida a matriz de semelhanca entre os 8 locutores de 4 clipes reais
    # da captacao do usuario, aparece um vao vazio no meio da escala —
    #     mesma pessoa:      0,854 a 0,897   (o diretor, reconhecido em 3 clipes diferentes)
    #     pessoas distintas: 0,115 a 0,562
    # Nada caiu entre 0,562 e 0,854. O limiar mora nesse vao. O padrao anterior, 0,5, ficava
    # encostado em pares de 0,500 e 0,562 — a decisao virava cara ou coroa.
    match_threshold: float = 0.7
    # Vazio = ~/.braw-transcribe/modelos
    models_dir: str = ""
    segmentation_model: str = "sherpa-onnx-pyannote-segmentation-3-0/model.onnx"
    embedding_model: str = "campplus_zh_en.onnx"
    # Fala continua mais curta que isto nao vira turno.
    min_duration_on: float = 0.3
    min_duration_off: float = 0.5
    # Roda no onnxruntime em CPU. NAO aumentar sem medir: o grafo e pequeno e passa a perder
    # tempo em sincronizacao. Medido nesta maquina (24 nucleos), 110 s de audio:
    #    1 thread  24,3 s (4,5x)      8 threads 13,0 s (8,5x)
    #    2 threads 18,6 s (5,9x)     12 threads 30,2 s (3,6x)  <- pior que 1 thread
    #    4 threads 13,1 s (8,4x)     16 threads 44,8 s (2,5x)
    # Usar "todos os nucleos" deixaria 3,4x MAIS LENTO que este padrao.
    num_threads: int = 4
    # Rotulos amigaveis, na ordem em que os locutores aparecem. Sobra vira "Locutor 3".
    labels: list[str] = Field(default_factory=list)
    # Prefixar a legenda com o nome de quem fala. Desligado: legenda vai queimada na tela, e
    # ativar diarizacao nao pode mudar o que aparece no video sem o usuario pedir.
    speaker_in_subtitles: bool = False

    def resolved_models_dir(self) -> Path:
        if self.models_dir:
            return Path(self.models_dir).expanduser()
        return Path.home() / ".braw-transcribe" / "modelos"


class PerformanceConfig(BaseModel):
    # Vazio = ~/.braw-transcribe/cache. NAO usar caminho relativo por padrao: seria relativo
    # ao diretorio de onde o comando foi chamado, espalhando .cache pelas pastas de footage.
    jobs: int = 4
    cache_dir: str = ""

    def resolved_cache_dir(self) -> Path:
        if self.cache_dir:
            return Path(self.cache_dir).expanduser()
        return Path.home() / ".braw-transcribe" / "cache"


class Config(BaseModel):
    tools: ToolsConfig = Field(default_factory=ToolsConfig)
    input: InputConfig = Field(default_factory=InputConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    asr: ASRConfig = Field(default_factory=ASRConfig)
    vad: VADConfig = Field(default_factory=VADConfig)
    postprocess: PostprocessConfig = Field(default_factory=PostprocessConfig)
    subtitle: SubtitleConfig = Field(default_factory=SubtitleConfig)
    decupagem: DecupagemConfig = Field(default_factory=DecupagemConfig)
    diarize: DiarizeConfig = Field(default_factory=DiarizeConfig)
    performance: PerformanceConfig = Field(default_factory=PerformanceConfig)

    def resolved_decupagem_dir(self) -> Path:
        if self.decupagem.directory:
            return Path(self.decupagem.directory).expanduser()
        if self.output.directory:
            return Path(self.output.directory).expanduser() / "decupagem"
        return Path.cwd() / "decupagem"


def _load_toml(path: Path) -> dict:
    if not path.is_file():
        return {}
    with path.open("rb") as f:
        return tomllib.load(f)


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def project_root() -> Path:
    """Raiz do projeto: .../braw-transcribe/ (acima de programa/src/braw_transcribe/).

    O config.toml mora la, e nao dentro de programa/, para ficar a vista do usuario.
    """
    return Path(__file__).resolve().parents[3]


def load_config(explicit: Path | None = None) -> Config:
    """Carrega a configuracao.

    Precedencia (do mais fraco ao mais forte): raiz do projeto < ~/.braw-transcribe <
    ./config.toml < --config. As flags de CLI sobrescrevem tudo isso depois.
    """
    data: dict = {}

    data = _deep_merge(data, _load_toml(project_root() / "config.toml"))
    data = _deep_merge(data, _load_toml(Path.home() / ".braw-transcribe" / "config.toml"))

    if explicit is not None:
        if not explicit.is_file():
            raise FileNotFoundError(f"arquivo de configuracao nao encontrado: {explicit}")
        data = _deep_merge(data, _load_toml(explicit))
    else:
        cwd_cfg = Path.cwd() / "config.toml"
        if cwd_cfg.resolve() != (project_root() / "config.toml").resolve():
            data = _deep_merge(data, _load_toml(cwd_cfg))

    return Config.model_validate(data)


def resolve_tool(name: str, configured: str = "") -> str | None:
    """Localiza um executavel (ffmpeg/ffprobe).

    Primeiro o caminho explicito da config, depois o PATH. Devolve None se nao achar —
    o chamador decide se isso e fatal.
    """
    if configured:
        p = Path(configured)
        if p.is_file():
            return str(p)
        # Config pode apontar so para a pasta bin
        candidate = p / f"{name}.exe"
        if candidate.is_file():
            return str(candidate)
        return None
    return shutil.which(name)

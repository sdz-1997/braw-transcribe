"""Diarizacao: descobrir QUEM fala em cada trecho.

Por que sherpa-onnx e nao pyannote.audio, que e a referencia da area: o pyannote exige
torchaudio e modelos com termo de aceite na HuggingFace. Instalar torchaudio aqui arrisca o
torch cu128 que sustenta o suporte a Blackwell (sm_120) — o mesmo risco que fez o bench do
FLEURS evitar o torchcodec. O sherpa-onnx roda no onnxruntime que ja estava instalado, e traz
os modelos convertidos do proprio pyannote. Custo de instalacao medido: 2 pacotes, zero
mudanca em torch, numpy ou ctranslate2.

ESCOLHA DO EMBEDDING — decidida com medicao, nao com bula. Testados no material real do
usuario (gravacao de CTA, onde a direcao fala a deixa e o apresentador repete, entao a
alternancia correta e conhecida):

    campplus_zh_en (28 MB)   separa as duas vozes            <- escolhido
    cam++_voxceleb (29 MB)   colapsa tudo em um locutor so
    eres2netv2     (71 MB)   colapsa tudo em um locutor so

Os dois "mais fortes" falharam. Microfone de camera pega a sala inteira, e modelos treinados
em audio de perto perdem a diferenca de timbre nessa condicao. Se um dia trocar o modelo,
refaca essa medicao — o ranking publicado em benchmark nao previu este resultado.
"""

from __future__ import annotations

import json
import wave
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .config import Config
from .models import Segment, Transcript, Word

SAMPLE_RATE = 16000

# Silencio a partir do qual uma troca de locutor e crivel. Abaixo disso, a troca caiu no meio
# da frase e e quase sempre jitter da fronteira, nao revezamento de verdade.
PAUSE_SECONDS = 0.24
# Trecho atribuido a um locutor que nao chega a isto, e nao esta cercado de silencio, e ruido.
MIN_RUN_WORDS = 3
MIN_RUN_SECONDS = 0.7


class DiarizeError(RuntimeError):
    pass


@dataclass
class SpeakerTurn:
    """Um intervalo continuo atribuido a um locutor."""

    start: float
    end: float
    speaker: int

    def overlap(self, a: float, b: float) -> float:
        return max(0.0, min(self.end, b) - max(self.start, a))


@dataclass
class DiarizationResult:
    turns: list[SpeakerTurn] = field(default_factory=list)
    note: str = ""  # motivo, quando nao houve diarizacao
    # Assinatura de voz de cada locutor DESTE clipe, para reconhece-lo nos outros.
    signatures: dict[int, list[float]] = field(default_factory=dict)

    @property
    def available(self) -> bool:
        return bool(self.turns)

    @property
    def num_speakers(self) -> int:
        return len({t.speaker for t in self.turns})

    def to_dict(self) -> dict[str, Any]:
        return {
            "turns": [asdict(t) for t in self.turns],
            "note": self.note,
            "signatures": {str(k): v for k, v in self.signatures.items()},
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> DiarizationResult:
        return cls(
            turns=[SpeakerTurn(**t) for t in d.get("turns", [])],
            note=d.get("note", ""),
            signatures={int(k): v for k, v in (d.get("signatures") or {}).items()},
        )


def model_paths(cfg: Config) -> tuple[Path, Path]:
    base = cfg.diarize.resolved_models_dir()
    return base / cfg.diarize.segmentation_model, base / cfg.diarize.embedding_model


def models_present(cfg: Config) -> bool:
    return all(p.is_file() for p in model_paths(cfg))


def missing_models_note(cfg: Config) -> str:
    faltando = [p.name for p in model_paths(cfg) if not p.is_file()]
    return (
        f"modelo de diarizacao ausente ({', '.join(faltando)}) — "
        "rode: braw-transcribe models --baixar-diarizacao"
    )


# Releases publicos do sherpa-onnx. "recongition" esta escrito errado no repositorio deles:
# e o nome real da tag, nao um typo daqui.
_RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
SEGMENTATION_URL = (
    f"{_RELEASES}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
)
EMBEDDING_URL = (
    f"{_RELEASES}/speaker-recongition-models/"
    "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"
)


def download_models(cfg: Config, *, on_status=None) -> Path:
    """Baixa os dois modelos de diarizacao (~33 MB no total) e devolve a pasta.

    Sem token e sem termo de aceite, ao contrario dos pesos originais do pyannote na
    HuggingFace. Depois disto, tudo roda offline.
    """
    import tarfile
    import tempfile
    import urllib.request

    destino = cfg.diarize.resolved_models_dir()
    destino.mkdir(parents=True, exist_ok=True)

    def aviso(msg: str) -> None:
        if on_status:
            on_status(msg)

    seg_path, emb_path = model_paths(cfg)

    if seg_path.is_file():
        aviso(f"segmentacao ja presente ({seg_path.name})")
    else:
        aviso("baixando modelo de segmentacao (~7 MB)...")
        with tempfile.TemporaryDirectory() as tmp:
            pacote = Path(tmp) / "seg.tar.bz2"
            urllib.request.urlretrieve(SEGMENTATION_URL, pacote)  # noqa: S310 — URL fixa acima
            with tarfile.open(pacote, "r:bz2") as tf:
                # filter="data" barra caminho absoluto e ".." dentro do pacote
                tf.extractall(destino, filter="data")

    if emb_path.is_file():
        aviso(f"embedding ja presente ({emb_path.name})")
    else:
        aviso("baixando modelo de locutor (~28 MB)...")
        parcial = emb_path.with_suffix(".parcial")
        urllib.request.urlretrieve(EMBEDDING_URL, parcial)  # noqa: S310 — URL fixa acima
        parcial.replace(emb_path)  # so vira o nome final quando o download termina inteiro

    return destino


def _load_wav_mono16k(path: Path) -> Any:  # numpy.ndarray; numpy so e importado aqui dentro
    """Le o WAV ja normalizado do cache.

    O pipeline entrega audio mono 16 kHz PCM16 (mesmo alvo do ASR), entao aqui nao ha
    reamostragem: se o formato divergir, e bug de outra etapa e deve estourar alto.
    """
    import numpy as np

    with wave.open(str(path), "rb") as w:
        if w.getnchannels() != 1 or w.getframerate() != SAMPLE_RATE or w.getsampwidth() != 2:
            raise DiarizeError(
                f"{path.name}: esperado mono/{SAMPLE_RATE}Hz/16bit, veio "
                f"{w.getnchannels()}ch/{w.getframerate()}Hz/{8 * w.getsampwidth()}bit"
            )
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def diarize_audio(wav: Path, cfg: Config, *, on_progress=None) -> DiarizationResult:
    """Roda a diarizacao sobre o WAV normalizado.

    Falha suave por desenho: sem modelo ou sem a lib, devolve resultado vazio com o motivo.
    Uma captacao inteira nao pode parar porque um recurso opcional nao esta instalado.
    """
    if not cfg.diarize.enabled:
        return DiarizationResult(note="diarizacao desligada")
    if not models_present(cfg):
        return DiarizationResult(note=missing_models_note(cfg))
    try:
        import sherpa_onnx as so
    except ImportError:
        return DiarizationResult(note="sherpa-onnx nao instalado (uv pip install sherpa-onnx)")

    seg_model, emb_model = model_paths(cfg)
    config = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(seg_model)),
            num_threads=cfg.diarize.num_threads,
        ),
        embedding=so.SpeakerEmbeddingExtractorConfig(
            model=str(emb_model), num_threads=cfg.diarize.num_threads
        ),
        clustering=so.FastClusteringConfig(
            num_clusters=cfg.diarize.num_speakers,
            threshold=cfg.diarize.threshold,
        ),
        min_duration_on=cfg.diarize.min_duration_on,
        min_duration_off=cfg.diarize.min_duration_off,
    )
    if not config.validate():
        raise DiarizeError("configuracao de diarizacao invalida (confira os caminhos dos modelos)")

    samples = _load_wav_mono16k(wav)
    sd = so.OfflineSpeakerDiarization(config)

    if on_progress is not None:
        result = sd.process(samples, callback=on_progress)
    else:
        result = sd.process(samples)

    turns = [
        SpeakerTurn(start=s.start, end=s.end, speaker=s.speaker)
        for s in result.sort_by_start_time()
    ]
    if not turns:
        return DiarizationResult(note="nenhuma fala detectada")
    # Calcula as assinaturas AQUI, com o audio ja em memoria: fazer noutra funcao custaria
    # reler e reconverter o WAV inteiro.
    assinaturas = _signatures(samples, turns, emb_model, cfg)
    return DiarizationResult(turns=turns, signatures=assinaturas)


# Audio por locutor usado para montar a assinatura. Mais que isto nao melhora o
# reconhecimento e so custa tempo.
MAX_SIGNATURE_SECONDS = 30.0
# Fala curta demais nao caracteriza uma voz.
MIN_SIGNATURE_SECONDS = 1.5


def _signatures(samples, turns: list[SpeakerTurn], emb_model: Path, cfg: Config) -> dict:
    """Uma assinatura de voz por locutor, a partir dos trechos mais longos que ele falou.

    Trechos longos primeiro de proposito: turno curto tem mais chance de estar contaminado
    pela fala do vizinho, e assinatura contaminada faz o mesmo locutor virar duas pessoas
    diferentes na hora de cruzar os clipes.
    """
    import numpy as np
    import sherpa_onnx as so

    extractor = so.SpeakerEmbeddingExtractor(
        so.SpeakerEmbeddingExtractorConfig(
            model=str(emb_model), num_threads=cfg.diarize.num_threads
        )
    )
    por_locutor: dict[int, list[SpeakerTurn]] = {}
    for t in turns:
        por_locutor.setdefault(t.speaker, []).append(t)

    saida: dict[int, list[float]] = {}
    for locutor, seus in por_locutor.items():
        pedacos, total = [], 0.0
        for t in sorted(seus, key=lambda x: x.end - x.start, reverse=True):
            a, b = int(t.start * SAMPLE_RATE), int(t.end * SAMPLE_RATE)
            if b - a <= 0:
                continue
            pedacos.append(samples[a:b])
            total += t.end - t.start
            if total >= MAX_SIGNATURE_SECONDS:
                break
        if total < MIN_SIGNATURE_SECONDS or not pedacos:
            continue
        stream = extractor.create_stream()
        stream.accept_waveform(sample_rate=SAMPLE_RATE, waveform=np.concatenate(pedacos))
        stream.input_finished()
        saida[locutor] = list(extractor.compute(stream))
    return saida


class GlobalSpeakers:
    """Da identidade estavel aos locutores ATRAVES dos clipes.

    Sem isto, "Locutor 1" do clipe A nao e a mesma pessoa que "Locutor 1" do clipe B: o
    agrupamento roda de novo em cada arquivo e a ordem que sai dele e arbitraria. Numa folha
    de decupagem que cobre a captacao inteira, um filtro por voz com rotulo local MENTIRIA —
    pareceria estar seguindo uma pessoa e estaria misturando duas.
    """

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._manager = None
        self._proximo = 0

    @property
    def labels(self) -> list[str]:
        """Rotulos na ORDEM DO INDICE global, que e a ordem que o --nomes consome.

        Nao confundir com a ordem de aparicao na captacao: o primeiro clipe pode comecar
        pelo locutor 2. Emitir a ordem errada faria o usuario colar um --nomes que troca as
        pessoas de lugar.
        """
        return [_label_for(i, self.cfg) for i in range(self._proximo)]

    def _garante(self, dim: int) -> None:
        if self._manager is None:
            import sherpa_onnx as so

            self._manager = so.SpeakerEmbeddingManager(dim)

    def resolve(self, signatures: dict[int, list[float]]) -> dict[int, int]:
        """Traduz os indices locais do clipe para indices globais da captacao.

        Duas vozes do MESMO clipe nunca recebem o mesmo indice global. O diarizador ja as
        separou: sao pessoas diferentes por construcao, e junta-las e erro garantido.

        Sem essa trava o casamento entre clipes colapsa as duas. Medido no C242 do material
        real: as duas vozes do clipe tinham semelhanca 0,667 entre si (abaixo do limiar de
        0,7, portanto pessoas distintas), mas cada uma passou dos 0,7 contra a MESMA voz
        guardada de outro clipe. As duas viraram "Locutor 16", 849 palavras de duas pessoas
        atribuidas a uma so, e a planilha saiu sem nenhuma pergunta naquele clipe.
        """
        if not signatures:
            return {}
        mapa: dict[int, int] = {}
        usados: set[int] = set()
        for local, vetor in sorted(signatures.items()):
            self._garante(len(vetor))
            achado = self._manager.search(vetor, threshold=self.cfg.diarize.match_threshold)
            if achado:
                global_id = int(achado.split("#")[-1])
                if global_id not in usados:
                    mapa[local] = global_id
                    usados.add(global_id)
                    continue
                # Ja tomado por outra voz DESTE clipe: registra como pessoa nova.
            novo = self._proximo
            self._proximo += 1
            self._manager.add(f"g#{novo}", vetor)
            mapa[local] = novo
            usados.add(novo)
        return mapa


def _speaker_of_word(word: Word, turns: list[SpeakerTurn]) -> int | None:
    """Locutor com MAIOR sobreposicao com a palavra.

    Nao usar o ponto medio: numa troca de locutor o meio da palavra cai do lado errado com
    frequencia, e o erro aparece como palavra solta trocada de dono no meio da frase.
    """
    melhor, melhor_ov = None, 0.0
    for t in turns:
        ov = t.overlap(word.start, word.end)
        if ov > melhor_ov:
            melhor, melhor_ov = t.speaker, ov
    return melhor


def _fill_gaps(rotulos: list[int | None]) -> list[int | None]:
    """Palavra sem sobreposicao herda do vizinho anterior; no comeco, do proximo."""
    ultimo: int | None = None
    for i, r in enumerate(rotulos):
        if r is None:
            rotulos[i] = ultimo
        else:
            ultimo = r
    proximo: int | None = None
    for i in range(len(rotulos) - 1, -1, -1):
        if rotulos[i] is None:
            rotulos[i] = proximo
        else:
            proximo = rotulos[i]
    return rotulos


def _gaps(words: list[Word]) -> list[float]:
    """Silencio ANTES de cada palavra. A posicao 0 nao tem antecessor."""
    return [0.0] + [words[i].start - words[i - 1].end for i in range(1, len(words))]


SENTENCE_END = (".", "?", "!", "...", "…")


def _ends_sentence(word: Word) -> bool:
    return word.text.rstrip().endswith(SENTENCE_END)


def _boundary_score(words: list[Word], gaps: list[float], k: int) -> float:
    """Quao crivel e uma troca de locutor imediatamente ANTES da palavra k.

    Fim de frase pesa mais que pausa, e a medicao explica por que: nesta gravacao o
    apresentador emenda a repeticao da deixa SEM pausa nenhuma, mas sempre em frase completa.
    Um criterio so de silencio empurra a fronteira para dentro da frase seguinte — foi o que
    aconteceu na primeira versao desta funcao, que melhorou a metrica e piorou o texto.
    """
    if k <= 0 or k >= len(words):
        return 0.0
    pontua = 2.0 if _ends_sentence(words[k - 1]) else 0.0
    return pontua + min(gaps[k], 1.0)


# Abaixo disto a posicao nao e fronteira crivel: sem fim de frase e sem silencio relevante.
MIN_BOUNDARY_SCORE = 0.6


def _snap_to_boundaries(
    words: list[Word], rotulos: list[int | None], janela: int = 4
) -> list[int | None]:
    """Empurra a troca de locutor para a fronteira linguistica mais proxima.

    O modelo acerta QUEM fala e erra ONDE a troca acontece, por uma ou duas palavras. Sem
    isto, sai no material real:
        [B] E os esportes conquistarem seu espaco na nossa
        [A] cultura. O
        [B] trofeu reconhece um momento. O
    "cultura" fecha a frase do B; o "O" solto abre a repeticao do A. Nos dois casos existe um
    fim de frase a poucas palavras de distancia, e e la que a fronteira deveria estar.
    """
    n = len(words)
    if n < 2:
        return rotulos
    gaps = _gaps(words)
    transicoes = [i for i in range(1, n) if rotulos[i] != rotulos[i - 1]]
    if not transicoes:
        return rotulos
    outras = set(transicoes)

    for i in transicoes:
        atual = _boundary_score(words, gaps, i)
        if atual >= 2.0:
            continue  # ja esta em fim de frase: nada a fazer
        lo, hi = max(1, i - janela), min(n, i + janela + 1)
        # nao atravessar outra troca, senao uma correcao desfaz a vizinha
        for k in sorted(outras - {i}):
            if lo <= k < i:
                lo = k + 1
            elif i < k < hi:
                hi = k
        if lo >= hi:
            continue
        # empate resolve pela posicao mais proxima da original: mover menos e mais seguro
        j = max(range(lo, hi), key=lambda k: (_boundary_score(words, gaps, k), -abs(k - i)))
        if j == i or _boundary_score(words, gaps, j) < max(MIN_BOUNDARY_SCORE, atual + 0.5):
            continue  # nada claramente melhor por perto: nao mexe
        if j < i:  # fronteira adiantada: as palavras entre j e i sao do locutor novo
            for k in range(j, i):
                rotulos[k] = rotulos[i]
        else:  # atrasada: as palavras entre i e j ainda sao do locutor anterior
            anterior = rotulos[i - 1]
            for k in range(i, j):
                rotulos[k] = anterior
        outras.discard(i)
        outras.add(j)
    return rotulos


def boundary_quality(words: list[Word], rotulos: list[int | None]) -> tuple[int, int]:
    """(trocas em fronteira crivel, total de trocas).

    Crivel = fim de frase ou silencio. Metrica usada pelos testes e pelo `verificar`.
    """
    if len(words) < 2:
        return (0, 0)
    gaps = _gaps(words)
    trocas = [i for i in range(1, len(words)) if rotulos[i] != rotulos[i - 1]]
    boas = sum(1 for i in trocas if _ends_sentence(words[i - 1]) or gaps[i] >= PAUSE_SECONDS)
    return (boas, len(trocas))


def _smooth(words: list[Word], rotulos: list[int | None]) -> list[int | None]:
    """Remove trocas de locutor curtas que nao estao cercadas de silencio.

    Troca de locutor de verdade acontece na pausa. Uma ou duas palavras atribuidas a outra
    pessoa NO MEIO de uma frase corrida sao artefato da fronteira do modelo, nao revezamento.
    Medido no material real: sem isto, sai "E os esportes conquistarem seu espaco na nossa /
    cultura. O / trofeu reconhece um momento" — tres locutores dentro de uma frase so.

    Interjeicao curta legitima ("Nao.", "Isso.") SOBREVIVE, porque tem silencio dos dois lados.
    """
    if not words:
        return rotulos

    # trechos contiguos de mesmo rotulo: (inicio, fim_exclusivo, rotulo)
    runs: list[tuple[int, int, int | None]] = []
    ini = 0
    for i in range(1, len(rotulos) + 1):
        if i == len(rotulos) or rotulos[i] != rotulos[ini]:
            runs.append((ini, i, rotulos[ini]))
            ini = i

    for idx, (a, b, _) in enumerate(runs):
        if idx == 0 or idx == len(runs) - 1:
            continue  # sem os dois vizinhos nao da para julgar
        # Ler os vizinhos de `rotulos`, NAO de `runs`: quando um trecho e absorvido, a lista
        # `runs` guarda o rotulo antigo dele. Com jitter alternado (A B A B A), o segundo
        # passo compararia contra um "B" que ja virou "A" e absorveria o trecho errado.
        rot = rotulos[a]
        anterior = rotulos[a - 1]
        seguinte = rotulos[b] if b < len(rotulos) else None
        if anterior != seguinte or rot == anterior:
            continue  # so trata o caso "X y X", que e a assinatura do jitter

        curto = (b - a) < MIN_RUN_WORDS and (words[b - 1].end - words[a].start) < MIN_RUN_SECONDS
        if not curto:
            continue
        pausa_antes = words[a].start - words[a - 1].end
        pausa_depois = words[b].start - words[b - 1].end
        if pausa_antes >= PAUSE_SECONDS and pausa_depois >= PAUSE_SECONDS:
            continue  # cercado de silencio: e fala curta de verdade, preserva

        for i in range(a, b):
            rotulos[i] = anterior
    return rotulos


def _label_for(speaker: int, cfg: Config) -> str:
    rotulos = cfg.diarize.labels
    if 0 <= speaker < len(rotulos) and rotulos[speaker].strip():
        return rotulos[speaker].strip()
    return f"Locutor {speaker + 1}"


def _novo_pedaco(
    palavras: list[Word], quem: int | None, modelo: Segment, cfg: Config
) -> Segment:
    """Monta um segmento a partir de um bloco de palavras do mesmo locutor.

    Funcao livre, com o segmento de origem passado explicitamente: um closure aqui leria
    `seg` do laco por REFERENCIA. E a mesma armadilha ja documentada no indexer.py.
    """
    return Segment(
        start=palavras[0].start,
        end=palavras[-1].end,
        text="".join(w.text for w in palavras).strip(),
        words=list(palavras),
        speaker=_label_for(quem, cfg) if quem is not None else None,
        no_speech_prob=modelo.no_speech_prob,
        avg_logprob=modelo.avg_logprob,
        compression_ratio=modelo.compression_ratio,
    )


def assign_speakers(
    transcript: Transcript,
    diar: DiarizationResult,
    cfg: Config,
    speaker_map: dict[int, int] | None = None,
) -> tuple[Transcript, int]:
    """Atribui locutor e PARTE os segmentos onde a pessoa muda.

    Partir e obrigatorio, nao enfeite: os segmentos crus do Whisper chegam com ate 33 s e
    contem varios revezamentos dentro. Um rotulo por segmento inteiro seria uma etiqueta
    errada na maior parte do texto.

    `speaker_map` traduz os indices locais do clipe para os globais da captacao (ver
    GlobalSpeakers). Aplicado LOGO NA ENTRADA para que todo o resto do fluxo trabalhe com um
    unico sistema de numeracao.

    Devolve (transcricao, quantidade de segmentos partidos).
    """
    if not diar.available:
        return transcript, 0

    turns = (
        [SpeakerTurn(t.start, t.end, speaker_map.get(t.speaker, t.speaker)) for t in diar.turns]
        if speaker_map
        else diar.turns
    )
    novos: list[Segment] = []
    partidos = 0

    for seg in transcript.segments:
        if not seg.words:
            # Sem tempo por palavra (backend que nao os fornece): rotula o segmento inteiro
            # pela maior sobreposicao. Grosseiro, mas honesto — e nao inventa fronteira.
            melhor, melhor_ov = None, 0.0
            for t in turns:
                ov = t.overlap(seg.start, seg.end)
                if ov > melhor_ov:
                    melhor, melhor_ov = t.speaker, ov
            seg.speaker = _label_for(melhor, cfg) if melhor is not None else None
            novos.append(seg)
            continue

        # A ordem importa: primeiro conserta a fronteira deslocada, depois mata o que sobrou
        # de jitter. Amortecer antes de encaixar nas pausas apagaria trechos legitimos.
        rotulos = _fill_gaps([_speaker_of_word(w, turns) for w in seg.words])
        rotulos = _snap_to_boundaries(seg.words, rotulos)
        rotulos = _smooth(seg.words, rotulos)

        bloco: list[Word] = []
        atual: int | None = rotulos[0] if rotulos else None
        pedacos: list[Segment] = []

        for w, r in zip(seg.words, rotulos, strict=True):
            if r != atual and bloco:
                pedacos.append(_novo_pedaco(bloco, atual, seg, cfg))
                bloco = []
            atual = r
            bloco.append(w)
        if bloco:
            pedacos.append(_novo_pedaco(bloco, atual, seg, cfg))

        if len(pedacos) > 1:
            partidos += 1
        novos.extend(pedacos or [seg])

    transcript.segments = novos
    return transcript, partidos


# Versao do FORMATO do arquivo de diarizacao em cache. Incrementar sempre que o conteudo
# gravado mudar, mesmo que os ajustes nao mudem.
#   2 = passou a guardar as assinaturas de voz (identidade entre clipes)
# Sem isto, um cache da versao anterior e reaproveitado em silencio, vem sem assinatura, e a
# identidade global simplesmente nao acontece naquele clipe — sem erro nenhum na tela. Foi
# medido: o C230 saiu sem locutor enquanto os vizinhos saiam certos.
DIARIZATION_SCHEMA = 2


def cache_stamp(cfg: Config) -> str:
    """Identidade dos ajustes que mudam o resultado da diarizacao.

    Fica FORA da cache_key do pipeline de proposito: diarizacao nao altera a transcricao, e
    misturar as duas faria ligar o recurso re-transcrever a captacao inteira.
    """
    d = cfg.diarize
    return json.dumps(
        {
            "v": DIARIZATION_SCHEMA,
            "n": d.num_speakers,
            "th": d.threshold,
            "on": d.min_duration_on,
            "off": d.min_duration_off,
            "emb": d.embedding_model,
            "seg": d.segmentation_model,
        },
        sort_keys=True,
    )


def cached_diarization(
    wav: Path, cache_dir: Path, cfg: Config, *, force: bool = False, on_progress=None
) -> DiarizationResult:
    """Diarizacao com cache em disco, chaveada pelos ajustes que a afetam."""
    import hashlib

    marca = hashlib.sha256(cache_stamp(cfg).encode()).hexdigest()[:12]
    destino = cache_dir / f"diarizacao-{marca}.json"

    if not force and destino.is_file():
        try:
            return DiarizationResult.from_dict(json.loads(destino.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, KeyError, TypeError):
            pass  # cache corrompido: refaz

    result = diarize_audio(wav, cfg, on_progress=on_progress)
    if result.available:
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(
            json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return result

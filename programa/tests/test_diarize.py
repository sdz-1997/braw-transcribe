"""Testes da diarizacao.

Nenhum deles carrega modelo: tudo aqui e a logica que casa os turnos com o texto, que e onde
os erros de verdade aconteceram durante a construcao. A qualidade do modelo em si foi medida
no material real e esta registrada em documentacao/12-diarizacao.md.
"""

from __future__ import annotations

import json

import pytest

from braw_transcribe.config import Config
from braw_transcribe.diarize import (
    DIARIZATION_SCHEMA,
    DiarizationResult,
    GlobalSpeakers,
    SpeakerTurn,
    assign_speakers,
    boundary_quality,
    cache_stamp,
)
from braw_transcribe.models import Segment, Transcript, Word


def cfg_com_locutores(*nomes: str) -> Config:
    c = Config()
    c.diarize.enabled = True
    c.diarize.labels = list(nomes)
    return c


def palavras(*specs) -> list[Word]:
    """specs = (texto, inicio, fim)."""
    return [Word(start=a, end=b, text=t) for t, a, b in specs]


def transcricao(words: list[Word]) -> Transcript:
    seg = Segment(
        start=words[0].start,
        end=words[-1].end,
        text="".join(w.text for w in words).strip(),
        words=words,
    )
    return Transcript(segments=[seg], language="pt", duration=words[-1].end, source_path="x.braw")


def test_segmento_e_partido_onde_o_locutor_muda():
    """Um segmento cru do Whisper chega com ate 33 s e varios revezamentos dentro."""
    tr = transcricao(
        palavras(
            (" Qual", 0.0, 0.4), (" momento?", 0.4, 1.0), (" O", 2.0, 2.2), (" meu.", 2.2, 3.0)
        )
    )
    diar = DiarizationResult(turns=[SpeakerTurn(0.0, 1.2, 0), SpeakerTurn(1.9, 3.0, 1)])
    tr, partidos = assign_speakers(tr, diar, cfg_com_locutores("Direcao", "Convidado"))

    assert partidos == 1
    assert [s.speaker for s in tr.segments] == ["Direcao", "Convidado"]
    assert tr.segments[0].text == "Qual momento?"
    assert tr.segments[1].text == "O meu."


def test_troca_de_locutor_e_empurrada_para_o_fim_da_frase():
    """A fronteira caindo no meio da frase foi o defeito mais visivel no material real.

    Sem correcao saia: "[B] ...na nossa" / "[A] cultura. O" / "[B] trofeu..." — "cultura"
    fecha a frase do B e o "O" solto abre a fala do A.
    """
    ws = palavras(
        (" na", 0.0, 0.2),
        (" nossa", 0.2, 0.6),
        (" cultura.", 0.6, 1.2),  # fecha a frase do locutor 0
        (" O", 2.5, 2.7),  # ja e o locutor 1, depois de uma pausa longa
        (" trofeu", 2.7, 3.2),
    )
    # o modelo poe a fronteira uma palavra cedo demais, no meio da frase
    diar = DiarizationResult(turns=[SpeakerTurn(0.0, 0.6, 0), SpeakerTurn(0.6, 3.2, 1)])
    tr, _ = assign_speakers(transcricao(ws), diar, cfg_com_locutores("A", "B"))

    assert tr.segments[0].text == "na nossa cultura."
    assert tr.segments[0].speaker == "A"
    assert tr.segments[1].text == "O trofeu"
    assert tr.segments[1].speaker == "B"


def test_palavra_solta_no_meio_da_frase_nao_vira_locutor():
    """Uma palavra atribuida a outra pessoa DENTRO de uma frase corrida e jitter, nao fala."""
    ws = palavras(
        (" eu", 0.0, 0.2),
        (" acho", 0.2, 0.4),
        (" que", 0.4, 0.6),  # o modelo erra so esta
        (" sim", 0.6, 0.9),
        (" mesmo", 0.9, 1.2),
    )
    diar = DiarizationResult(
        turns=[SpeakerTurn(0.0, 0.4, 0), SpeakerTurn(0.4, 0.6, 1), SpeakerTurn(0.6, 1.2, 0)]
    )
    tr, partidos = assign_speakers(transcricao(ws), diar, cfg_com_locutores("A", "B"))

    assert partidos == 0
    assert [s.speaker for s in tr.segments] == ["A"]


def test_fala_curta_cercada_de_silencio_sobrevive():
    """Interjeicao real ("Nao.") tem pausa dos dois lados — o amortecedor nao pode come-la."""
    ws = palavras(
        (" entao", 0.0, 0.5),
        (" veja", 0.5, 1.0),
        (" Nao.", 2.0, 2.4),  # cercada de silencio dos dois lados
        (" continuando", 3.4, 4.2),
        (" aqui", 4.2, 4.6),
    )
    diar = DiarizationResult(
        turns=[SpeakerTurn(0.0, 1.0, 0), SpeakerTurn(2.0, 2.4, 1), SpeakerTurn(3.4, 4.6, 0)]
    )
    tr, _ = assign_speakers(transcricao(ws), diar, cfg_com_locutores("A", "B"))

    assert [s.speaker for s in tr.segments] == ["A", "B", "A"]
    assert tr.segments[1].text == "Nao."


def test_segmento_sem_palavras_recebe_o_locutor_de_maior_sobreposicao():
    """Backend sem tempo por palavra: rotula o segmento inteiro em vez de falhar."""
    seg = Segment(start=0.0, end=10.0, text="bloco inteiro sem palavras", words=[])
    tr = Transcript(segments=[seg], language="pt", duration=10.0, source_path="x.braw")
    diar = DiarizationResult(turns=[SpeakerTurn(0.0, 2.0, 0), SpeakerTurn(2.0, 10.0, 1)])
    tr, partidos = assign_speakers(tr, diar, cfg_com_locutores("A", "B"))

    assert partidos == 0
    assert tr.segments[0].speaker == "B"  # 8 s contra 2 s


def test_sem_diarizacao_a_transcricao_passa_intacta():
    tr = transcricao(palavras((" oi", 0.0, 0.5), (" tudo bem", 0.5, 1.2)))
    original = tr.segments[0].text
    tr, partidos = assign_speakers(tr, DiarizationResult(note="desligada"), Config())

    assert partidos == 0
    assert len(tr.segments) == 1
    assert tr.segments[0].speaker is None
    assert tr.segments[0].text == original


def test_rotulo_extra_vira_locutor_numerado():
    """Mais vozes que nomes fornecidos nao pode quebrar nem repetir rotulo."""
    ws = palavras((" a", 0.0, 0.5), (" b", 1.0, 1.5), (" c", 2.0, 2.5))
    diar = DiarizationResult(
        turns=[SpeakerTurn(0.0, 0.5, 0), SpeakerTurn(1.0, 1.5, 1), SpeakerTurn(2.0, 2.5, 2)]
    )
    tr, _ = assign_speakers(transcricao(ws), diar, cfg_com_locutores("Direcao"))

    assert [s.speaker for s in tr.segments] == ["Direcao", "Locutor 2", "Locutor 3"]


def test_versao_do_formato_entra_na_chave_de_cache():
    """Bug medido: o cache antigo veio sem assinatura de voz e a identidade global sumiu.

    Mudar o CONTEUDO gravado sem mudar a chave faz o cache velho ser reusado em silencio.
    """
    assert f'"v": {DIARIZATION_SCHEMA}' in cache_stamp(Config())


def test_ajuste_de_diarizacao_muda_a_chave_de_cache():
    a = Config()
    b = Config()
    b.diarize.num_speakers = 2
    assert cache_stamp(a) != cache_stamp(b)


def test_assinaturas_sobrevivem_ao_disco():
    diar = DiarizationResult(
        turns=[SpeakerTurn(0.0, 1.0, 0)], signatures={0: [0.1, 0.2], 1: [0.3, 0.4]}
    )
    volta = DiarizationResult.from_dict(json.loads(json.dumps(diar.to_dict())))
    # as chaves viram texto no JSON; se voltarem como str, o casamento entre clipes quebra
    assert volta.signatures == {0: [0.1, 0.2], 1: [0.3, 0.4]}
    assert all(isinstance(k, int) for k in volta.signatures)


def test_identidade_global_reconhece_a_mesma_voz_em_outro_clipe():
    """O mesmo locutor precisa receber o mesmo numero em toda a captacao.

    Os indices que saem do agrupamento sao arbitrarios por clipe: aqui o locutor 0 do
    segundo clipe e a mesma pessoa que o locutor 1 do primeiro.
    """
    pytest.importorskip("sherpa_onnx")
    cfg = Config()
    cfg.diarize.match_threshold = 0.7
    vozes = GlobalSpeakers(cfg)

    ana = [1.0, 0.0, 0.0]
    beto = [0.0, 1.0, 0.0]

    primeiro = vozes.resolve({0: ana, 1: beto})
    segundo = vozes.resolve({0: beto, 1: ana})  # ordem invertida neste clipe

    assert primeiro == {0: 0, 1: 1}
    assert segundo == {0: 1, 1: 0}


def test_identidade_global_nao_funde_vozes_distintas():
    pytest.importorskip("sherpa_onnx")
    cfg = Config()
    cfg.diarize.match_threshold = 0.7
    vozes = GlobalSpeakers(cfg)

    vozes.resolve({0: [1.0, 0.0, 0.0]})
    mapa = vozes.resolve({0: [0.0, 0.0, 1.0]})  # ortogonal: nao pode casar

    assert mapa == {0: 1}


def test_boundary_quality_conta_trocas_em_fronteira_crivel():
    ws = palavras(
        (" frase.", 0.0, 0.5),  # fim de frase: fronteira boa
        (" outra", 0.6, 1.0),
        (" coisa", 1.0, 1.4),  # meio de frase, sem pausa: fronteira ruim
    )
    boas, total = boundary_quality(ws, [0, 1, 0])
    assert (boas, total) == (1, 2)


def test_jitter_alternado_nao_absorve_o_trecho_errado():
    """Bug encontrado na revisao: `runs` guarda o rotulo ANTIGO do trecho ja absorvido.

    Com A B A B A de trechos curtos, o segundo passo comparava contra um "B" que ja tinha
    virado "A" e engolia o trecho de A no lugar do de B. Os vizinhos precisam ser lidos do
    estado atual, nao da lista montada no inicio.
    """
    ws = palavras(
        (" um", 0.0, 0.2),
        (" dois", 0.2, 0.4),
        (" tres", 0.4, 0.6),
        (" quatro", 0.6, 0.8),
        (" cinco", 0.8, 1.0),
        (" seis", 1.0, 1.2),
        (" sete", 1.2, 1.4),
    )
    # fala corrida, sem pausa nenhuma: toda troca aqui e artefato
    diar = DiarizationResult(
        turns=[
            SpeakerTurn(0.0, 0.4, 0),
            SpeakerTurn(0.4, 0.6, 1),
            SpeakerTurn(0.6, 0.8, 0),
            SpeakerTurn(0.8, 1.0, 1),
            SpeakerTurn(1.0, 1.4, 0),
        ]
    )
    tr, partidos = assign_speakers(transcricao(ws), diar, cfg_com_locutores("A", "B"))

    assert partidos == 0
    assert [s.speaker for s in tr.segments] == ["A"]
    assert tr.segments[0].text == "um dois tres quatro cinco seis sete"


def test_labels_globais_saem_na_ordem_do_indice():
    """O --nomes e POSICIONAL: a lista tem de sair na ordem do indice, nao de aparicao.

    Bug encontrado testando o botao "copiar nomes" no navegador: a pagina emitia a ordem em
    que os locutores APARECEM na captacao. Colar aquele comando na proxima indexacao trocaria
    as pessoas de lugar em silencio.
    """
    pytest.importorskip("sherpa_onnx")
    cfg = Config()
    cfg.diarize.match_threshold = 0.7
    cfg.diarize.labels = ["Direcao", "Convidado"]
    vozes = GlobalSpeakers(cfg)

    # o primeiro clipe comeca pelo locutor que virara o indice 0
    vozes.resolve({0: [1.0, 0.0, 0.0], 1: [0.0, 1.0, 0.0]})

    assert vozes.labels == ["Direcao", "Convidado"]

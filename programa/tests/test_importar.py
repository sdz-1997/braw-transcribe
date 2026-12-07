"""Testes da importacao do JSON da ElevenLabs.

O usuario passou a transcrever la porque o modelo saiu melhor em pt-BR e, sobretudo, porque a
diarizacao deles acerta os clipes onde a nossa colapsava as vozes. Este modulo so converte o
texto deles para a planilha; nao ha ASR aqui.
"""

from __future__ import annotations

import json

import pytest

from braw_transcribe.importar import (
    Transcricao,
    Turno,
    carregar,
    limpar,
    linhas_para_planilha,
)


def escrever_json(tmp_path, *segmentos):
    """segmentos = (texto, speaker_id)."""
    dados = {
        "language_code": "por",
        "segments": [
            {
                "text": texto,
                "speaker": {"id": quem, "name": quem},
                "words": [{"text": w} for w in texto.split()],
            }
            for texto, quem in segmentos
        ],
    }
    caminho = tmp_path / "C230_por.json"
    caminho.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    return caminho


# --- limpeza ----------------------------------------------------------------


def test_etiqueta_de_som_sai():
    """[risada], [pigarro], [ruido de objeto] nao sao fala — a planilha do usuario nao as tem."""
    assert limpar("[risada] Tudo bom? [estalo] Agora sim.") == "Tudo bom? Agora sim."


def test_alongamento_de_letra_vira_a_palavra_normal():
    """Fala arrastada: "queee" e a mesma palavra que "que", nao outra."""
    assert limpar("eu acho queee sim") == "eu acho que sim"
    assert limpar("ééé isso") == "é isso"


def test_reticencias_sobrevivem():
    """Bug real: a regex casava QUALQUER caractere e "...lembranca" virava ".lembranca".

    O Scribe usa "..." para marcar fala retomada depois de interrupcao — e informacao sobre a
    entrevista, nao ruido de transcricao.
    """
    assert limpar("...lembrança da premiação?") == "...lembrança da premiação?"
    assert limpar("vamo pro intervalo...") == "vamo pro intervalo..."


def test_travessao_de_interrupcao_sobrevive():
    """"sua maior-" marca a pergunta cortada no meio. Apagar perderia o corte."""
    assert limpar("qual foi o seu primeiro torneio e sua maior-") .endswith("maior-")
    assert limpar("é, trazendo-- elas trazendo") == "é, trazendo-- elas trazendo"


def test_palavra_com_letra_dobrada_de_verdade_nao_e_mexida():
    """Duplicada legitima nao pode virar simples: so 3 ou mais e alongamento."""
    assert limpar("carro passou correndo") == "carro passou correndo"
    assert limpar("nossa equipe") == "nossa equipe"


# --- leitura ----------------------------------------------------------------


def test_trechos_seguidos_da_mesma_voz_viram_um_turno(tmp_path):
    caminho = escrever_json(
        tmp_path,
        ("Primeira parte.", "speaker_0"),
        ("Segunda parte.", "speaker_0"),
        ("Pergunta?", "speaker_1"),
    )
    tr = carregar(caminho)

    assert [t.speaker for t in tr.turnos] == ["speaker_0", "speaker_1"]
    assert tr.turnos[0].texto == "Primeira parte. Segunda parte."


def test_principal_e_quem_mais_fala(tmp_path):
    caminho = escrever_json(
        tmp_path,
        ("uma palavra so", "speaker_1"),
        ("bem mais texto do que o outro locutor falou aqui agora", "speaker_0"),
    )
    assert carregar(caminho).principal == "speaker_0"


def test_segmento_que_vira_vazio_apos_limpeza_nao_entra(tmp_path):
    """Um segmento que so tem [risada] nao e fala e nao pode virar linha da planilha."""
    caminho = escrever_json(tmp_path, ("[risada]", "speaker_0"), ("Falando.", "speaker_0"))
    tr = carregar(caminho)

    assert len(tr.turnos) == 1
    assert tr.turnos[0].texto == "Falando."


# --- planilha ---------------------------------------------------------------


def turnos(*pares) -> Transcricao:
    return Transcricao(arquivo="C230", turnos=[Turno(q, t) for t, q in pares])


def test_tudo_que_nao_e_o_entrevistado_vira_pergunta():
    """O Scribe achou QUATRO vozes no C230: a entrevistada, a direcao e duas da equipe.

    Na planilha do usuario so existe P e R, entao equipe e direcao caem juntas em P.
    """
    tr = turnos(
        ("Resposta dela", "speaker_0"),
        ("Pergunta da direcao", "speaker_1"),
        ("Piada da equipe", "speaker_2"),
    )
    linhas = linhas_para_planilha(tr, "speaker_0", "C230")

    assert [t for _, t, _ in linhas] == ["R", "P"]


def test_producao_seguida_e_juntada_numa_linha_so():
    """Sem juntar por TIPO, a conversa da equipe picota a resposta.

    Medido no material real: 130 linhas num clipe onde a planilha de referencia tem 13.
    """
    tr = turnos(
        ("Resposta", "speaker_0"),
        ("Direcao fala", "speaker_1"),
        ("Equipe responde", "speaker_2"),
        ("Direcao de novo", "speaker_3"),
        ("Volta a resposta", "speaker_0"),
    )
    linhas = linhas_para_planilha(tr, "speaker_0", "C230")

    assert [t for _, t, _ in linhas] == ["R", "P", "R"]
    assert linhas[1][2] == "Direcao fala Equipe responde Direcao de novo"


def test_nome_do_arquivo_so_na_primeira_linha():
    """Como na planilha que o usuario ja usa."""
    # Falas de tamanho de verdade: com uma palavra so, a do meio vira interjeicao e a
    # condensacao junta as tres numa linha — o que este teste nao esta medindo.
    tr = turnos(
        ("Comecei a jogar em 2015, com os amigos da escola.", "speaker_0"),
        ("E como foi que o time te encontrou depois disso?", "speaker_1"),
        ("Mandaram mensagem me chamando para fazer teste.", "speaker_0"),
    )
    linhas = linhas_para_planilha(tr, "speaker_0", "C021_07250322_C230")

    assert linhas[0][0] == "C021_07250322_C230"
    assert [linha[0] for linha in linhas[1:]] == [None, None]


def test_correcoes_do_glossario_sao_aplicadas_e_contadas(tmp_path):
    from braw_transcribe.postprocess.glossary import load_glossary

    regras = tmp_path / "corr.txt"
    regras.write_text("Camelota -> Camilota\n", encoding="utf-8")
    caminho = escrever_json(tmp_path, ("a Camelota no palco", "speaker_0"))

    tr = carregar(caminho, load_glossary(regras))

    assert tr.turnos[0].texto == "a Camilota no palco"
    assert tr.correcoes_aplicadas["Camelota -> Camilota"] == 1


def test_planilha_acumula_clipes_da_mesma_pessoa(tmp_path):
    """O usuario manda um arquivo por vez; reescrever a aba apagaria os clipes anteriores."""
    pytest.importorskip("openpyxl")
    import openpyxl

    from braw_transcribe.importar import escrever

    destino = tmp_path / "planilha.xlsx"
    escrever(destino, "NYVI ESTEPHAN", "C230", [("C230", "R", "primeiro clipe")])
    _, nova = escrever(destino, "NYVI ESTEPHAN", "C245", [("C245", "R", "segundo clipe")])

    assert nova is False
    ws = openpyxl.load_workbook(destino)["NYVI ESTEPHAN"]
    textos = [c.value for c in ws["C"] if c.value]
    assert "primeiro clipe" in textos
    assert "segundo clipe" in textos


# --- deixa de CTA -----------------------------------------------------------


def test_deixa_ditada_some_e_sobra_so_a_fala_dela():
    """Na gravacao de chamada a direcao dita e a pessoa repete.

    A deixa e instrucao de gravacao, nao conteudo — o usuario quer so a versao dela.
    """
    tr = turnos(
        ("Nesta decada, teve gente que mudou o jogo.", "DIRETOR"),
        ("Nessa decada, teve gente que mudou o jogo.", "BELLE"),
    )
    linhas = linhas_para_planilha(tr, "BELLE", "C233")

    assert [t for _, t, _ in linhas] == ["R"]
    assert linhas[0][2].startswith("Nessa decada")
    assert tr.deixas_removidas == 1


def test_pergunta_de_entrevista_nao_e_confundida_com_deixa():
    """A pessoa costuma repetir o comeco da pergunta antes de responder.

    Isso NAO e deixa de CTA: so parte da pergunta reaparece, e a resposta segue por conta.
    """
    tr = turnos(
        ("Se voce pudesse reviver um momento do torneio, qual seria?", "DIRETOR"),
        (
            "Reviver um momento do torneio? Meu Deus do ceu, todos. Momentos emocionantes que eu "
            "chorei muito, mas nao tem como nao falar de quando eu fui homenageada no palco.",
            "BELLE",
        ),
    )
    linhas = linhas_para_planilha(tr, "BELLE", "C230")

    assert [t for _, t, _ in linhas] == ["P", "R"]
    assert tr.deixas_removidas == 0


def test_deixa_com_gagueira_no_meio_ainda_e_detectada():
    """"Creator short fo-- eita, pera la! E, creator short form."

    A resposta fica bem mais longa que a deixa. Semelhanca simples despencaria; o criterio e
    COBERTURA — a deixa inteira esta la dentro.
    """
    tr = turnos(
        ("Creator short form.", "DIRETOR"),
        ("Creator short fo-- eita, pera la! E, creator short form.", "BELLE"),
    )
    linhas_para_planilha(tr, "BELLE", "C233")
    assert tr.deixas_removidas == 1


def test_instrucao_de_gravacao_continua_como_pergunta():
    """"Vou frase por frase, parando em virgula" e direcao de verdade, nao deixa."""
    tr = turnos(
        ("Vamo la, vou frase por frase, parando em virgula tambem, ta?", "DIRETOR"),
        ("Hum.", "BELLE"),
    )
    linhas = linhas_para_planilha(tr, "BELLE", "C233")

    assert [t for _, t, _ in linhas] == ["P", "R"]


def test_interjeicao_curta_da_direcao_nao_vira_deixa():
    """"Ta." casaria com qualquer coisa por acidente."""
    tr = turnos(("Ta.", "DIRETOR"), ("Ta, vamo la. Olha, os criterios que eu uso.", "BELLE"))
    linhas_para_planilha(tr, "BELLE", "C232")
    assert tr.deixas_removidas == 0


def test_manter_deixas_desliga_o_filtro():
    tr = turnos(("Comenta aqui.", "DIRETOR"), ("Comenta aqui embaixo.", "BELLE"))
    linhas = linhas_para_planilha(tr, "BELLE", "C233", manter_deixas=True)

    assert [t for _, t, _ in linhas] == ["P", "R"]
    assert tr.deixas_removidas == 0


def test_arquivo_vai_na_primeira_linha_que_sobrou():
    """Se a deixa removida era a primeira do bloco, o clipe ficaria sem identificacao."""
    tr = turnos(
        ("Comenta aqui.", "DIRETOR"),
        ("Comenta aqui embaixo.", "BELLE"),
        ("E depois?", "DIRETOR"),
    )
    linhas = linhas_para_planilha(tr, "BELLE", "C233")

    assert linhas[0][0] == "C233"
    assert linhas[0][1] == "R"

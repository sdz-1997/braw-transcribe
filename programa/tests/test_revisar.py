"""A trava que impede a revisao de texto de inventar fala.

Uma decupagem vira corte de video: se o texto da planilha nao casar com o audio, o editor
procura um trecho que nao existe. Por isso a revisao so pode APAGAR palavra.
"""

import pytest

from braw_transcribe.revisar import (
    RevisaoInvalida,
    aplicar,
    carregar_revisao,
    palavra_inventada,
)

ORIGINAL = "Ah, é, o meu primeiro torneio? O primeiro torneio foi em 2017, com muito orgulho."


def test_apagar_palavra_passa():
    assert palavra_inventada(ORIGINAL, "O meu primeiro torneio? Foi em 2017.") is None


def test_trocar_palavra_nao_passa():
    """"esportes" -> "esports" e correcao de transcricao. O lugar dela e o glossario."""
    assert palavra_inventada("os esportes brasileiros", "os esports brasileiros") == "esports"


def test_acrescentar_palavra_nao_passa():
    """Aponta a PRIMEIRA palavra que nao cabe, que aqui e "no" e nao "Rio"."""
    assert palavra_inventada(ORIGINAL, "O meu primeiro torneio foi em 2017, no Rio.") == "no"


def test_reordenar_nao_passa():
    """Subsequencia respeita a ORDEM: inverter frase muda o que a pessoa disse."""
    assert palavra_inventada("primeiro o torneio", "o torneio primeiro") == "primeiro"


def test_pontuacao_e_acento_sao_livres():
    """Fechar aspas, tirar traco de interrupcao e trocar reticencias por virgula pode."""
    assert palavra_inventada("o time-- o time da Kabum!, é...", "O time da Kabum, é:") is None


def test_texto_igual_passa():
    assert palavra_inventada(ORIGINAL, ORIGINAL) is None


def test_aplicar_troca_reescreve_e_remove():
    linhas = [("C230", "P", "Perfeito. Qual foi o seu primeiro torneio?"), (None, "R", ORIGINAL)]
    revisao = {"C230#000": "Qual foi o seu primeiro torneio?", "C230#001": None}

    saida, reescritas, removidas = aplicar(linhas, "C230", revisao)

    assert saida == [("C230", "P", "Qual foi o seu primeiro torneio?")]
    assert (reescritas, removidas) == (1, 1)


def test_aplicar_recoloca_o_nome_do_clipe_na_primeira_linha_que_sobrou():
    """Se a revisao tira a linha de abertura, o bloco ficaria sem identificacao na planilha."""
    linhas = [("C230", "R", "frase solta sem contexto"), (None, "P", "Qual foi o seu torneio?")]

    saida, _, _ = aplicar(linhas, "C230", {"C230#000": None})

    assert saida == [("C230", "P", "Qual foi o seu torneio?")]


def test_aplicar_recusa_fala_inventada():
    linhas = [("C230", "R", "eu acho que foi em 2017")]

    with pytest.raises(RevisaoInvalida) as erro:
        aplicar(linhas, "C230", {"C230#000": "eu acho que foi em 2018"})

    assert "C230#000" in str(erro.value)
    assert "2018" in str(erro.value)


def test_lista_parte_a_fala_em_varias_linhas():
    """Tres chamadas emendadas numa fala so viram tres linhas — uma por chamada."""
    linhas = [("C241", "R", "Vote agora em torneio.gg. Faltam 3 dias. torneio 10 anos.")]

    saida, reescritas, _ = aplicar(
        linhas, "C241", {"C241#000": ["Vote agora em torneio.gg.", "Faltam 3 dias.", "torneio 10 anos."]}
    )

    assert [c for _, _, c in saida] == ["Vote agora em torneio.gg.", "Faltam 3 dias.", "torneio 10 anos."]
    assert [t for _, t, _ in saida] == ["R", "R", "R"]
    assert reescritas == 1


def test_lista_fora_de_ordem_nao_passa():
    """A trava vale para a lista inteira: separar em linhas nao autoriza reordenar."""
    linhas = [("C241", "R", "Vote agora. Faltam 3 dias.")]

    with pytest.raises(RevisaoInvalida):
        aplicar(linhas, "C241", {"C241#000": ["Faltam 3 dias.", "Vote agora."]})


def test_linha_sem_entrada_na_revisao_fica_intacta():
    linhas = [("C230", "R", ORIGINAL)]
    saida, reescritas, removidas = aplicar(linhas, "C230", {})
    assert saida == linhas
    assert (reescritas, removidas) == (0, 0)


def test_comentario_no_arquivo_de_revisao_e_ignorado(tmp_path):
    arquivo = tmp_path / "rev.json"
    arquivo.write_text(
        '{"_leia-me": ["nota pro humano"], "C230#000": null}', encoding="utf-8"
    )
    assert carregar_revisao(arquivo) == {"C230#000": None}


def test_revisao_ausente_nao_quebra(tmp_path):
    assert carregar_revisao(tmp_path / "nao-existe.json") == {}

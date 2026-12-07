"""Condensacao da decupagem: uma pergunta por linha, uma resposta por linha.

Cada teste aqui sai de um caso real de 14 clipes de uma captacao real. O usuario abriu a planilha,
achou a estrutura picada e mandou o print — e o print virou o primeiro teste.
"""

from pathlib import Path

from braw_transcribe.condensar import (
    Bloco,
    Relatorio,
    condensar,
    costurar,
    emendar,
    juntar_iguais,
    remover_ditados,
    remover_ecos,
)
from braw_transcribe.roteiro import Roteiro, carregar_roteiro

ROTEIRO = Roteiro(
    perguntas=[
        "Qual foi seu primeiro torneio?",
        "Qual sua maior lembrança da premiação?",
        "Sobre o cenário feminino e inclusivo, qual foi o grande momento do torneio?",
    ],
    ctas=[
        "Nesta década, teve gente que mudou o jogo. Quem você acha que não pode ficar de fora"
        " dessa celebração? Comenta aqui.",
        "Começou! Agora depende de você e da sua comunidade colocar seus ídolos entre os"
        " indicados do Torneio de Games.",
    ],
)


def texto(blocos) -> list[tuple[str, str]]:
    return [(b.tipo, b.texto) for b in blocos]


# --- o caso que o usuario mandou por print ---------------------------------------------


def test_pergunta_partida_por_interjeicao_vira_uma_linha():
    """P "...sua maior-" / R "Ai!" / P "...lembranca da premiacao?" era tres linhas."""
    blocos = [
        Bloco("P", "Perfeito. Então, qual foi o seu primeiro torneio e sua maior-"),
        Bloco("R", "Ai!"),
        Bloco("P", "...lembrança da premiação?"),
        Bloco("R", "O meu primeiro torneio? Foi em 2017."),
    ]
    saida, rel = condensar(blocos, ROTEIRO)
    assert texto(saida) == [
        ("P", "Perfeito. Então, qual foi o seu primeiro torneio e sua maior lembrança da premiação?"),
        ("R", "O meu primeiro torneio? Foi em 2017."),
    ]
    assert rel.costuras == 1


def test_emendar_tira_traco_e_reticencias():
    """Sem tirar as duas marcas a linha sairia "sua maior- ...lembranca"."""
    assert emendar("e sua maior-", "...lembrança da premiação?") == (
        "e sua maior lembrança da premiação?"
    )
    assert emendar("frase inteira.", "Outra frase.") == "frase inteira. Outra frase."


def test_backchannel_da_direcao_no_meio_da_resposta_sai():
    """"Isso." no meio da resposta partia a fala da pessoa em duas linhas."""
    blocos = [
        Bloco("R", "Eu comecei a acompanhar em 2019,"),
        Bloco("P", "Isso."),
        Bloco("R", "e desde então não perdi nenhum."),
    ]
    saida, _ = condensar(blocos, ROTEIRO)
    assert texto(saida) == [
        ("R", "Eu comecei a acompanhar em 2019, e desde então não perdi nenhum.")
    ]


def test_resposta_curta_de_verdade_sobrevive():
    """"Nao." respondendo uma pergunta nao forma sanduiche — a proxima fala e do outro lado."""
    blocos = [
        Bloco("P", "Você acompanhava esports antes de 2017?"),
        Bloco("R", "Não."),
        Bloco("R", "Quer dizer, só via de longe."),
    ]
    saida, rel = condensar(blocos, ROTEIRO)
    assert texto(saida) == [
        ("P", "Você acompanhava esports antes de 2017?"),
        ("R", "Não. Quer dizer, só via de longe."),
    ]
    assert rel.costuras == 0


def test_pergunta_do_roteiro_nunca_e_tratada_como_interjeicao():
    """Pergunta padrao e curta ("Qual foi seu primeiro torneio?") e cairia no limite de palavras."""
    blocos = [
        Bloco("R", "Beleza, pode perguntar."),
        Bloco("P", "Qual foi seu primeiro torneio?"),
        Bloco("R", "Foi o de 2019."),
    ]
    saida, rel = condensar(blocos, ROTEIRO)
    assert len(saida) == 3
    assert rel.costuras == 0


# --- gravacao de chamada ----------------------------------------------------------------


def test_direcao_lendo_o_roteiro_sai_da_planilha():
    """O usuario pediu: "quando for CTA nao precisa colocar o P, coloca so a frase"."""
    blocos = [
        Bloco("P", "Começou! Agora depende de você e da sua comunidade colocar os seus ídolos"),
        Bloco("R", "Começou! Agora depende de você e da sua comunidade colocar os seus ídolos"),
    ]
    saida, rel = condensar(blocos, ROTEIRO)
    assert texto(saida) == [
        ("R", "Começou! Agora depende de você e da sua comunidade colocar os seus ídolos")
    ]
    assert rel.ditados == 1


def test_pergunta_de_entrevista_nao_e_confundida_com_leitura_de_roteiro():
    """A conta e "quanto da fala cabe no roteiro" — pergunta improvisada usa palavra de fora."""
    rel = Relatorio()
    pergunta = Bloco(
        "P",
        "Perfeito, e me conta uma coisa: você lembra qual foi a sensação de subir naquele"
        " palco pela primeira vez, com a sua família na plateia?",
    )
    assert remover_ditados([pergunta], ROTEIRO, rel) == [pergunta]
    assert rel.ditados == 0


def test_eco_de_ditado_curto_deixa_a_voz_de_quem_esta_sendo_gravado():
    """A direcao dita palavra por palavra; sem esta regra a planilha ficava com a voz dela."""
    blocos = [
        Bloco("P", "Narradores."),
        Bloco("R", "Narradores."),
        Bloco("P", "Creators."),
        Bloco("R", "Creators."),
    ]
    saida, rel = condensar(blocos, ROTEIRO)
    assert texto(saida) == [("R", "Narradores. Creators.")]
    assert rel.ecos == 2


def test_eco_nao_come_pergunta_do_roteiro_repetida_antes_de_responder():
    """Muita gente repete a pergunta para ganhar tempo; a pergunta tem que ficar."""
    blocos = [
        Bloco("P", "Qual foi seu primeiro torneio?"),
        Bloco("R", "Qual foi meu primeiro torneio? Foi o de 2019, eu acho."),
    ]
    rel = Relatorio()
    assert len(remover_ecos(blocos, rel, ROTEIRO)) == 2
    assert rel.ecos == 0


# --- mecanica ---------------------------------------------------------------------------


def test_juntar_iguais_nao_atravessa_troca_de_tipo():
    blocos = [Bloco("P", "Um."), Bloco("P", "Dois."), Bloco("R", "Três."), Bloco("P", "Quatro.")]
    assert texto(juntar_iguais(blocos)) == [("P", "Um. Dois."), ("R", "Três."), ("P", "Quatro.")]


def test_costura_encadeada_junta_a_pergunta_toda():
    """Duas interrupcoes seguidas na mesma pergunta — a costura tem que rodar ate parar."""
    blocos = [
        Bloco("P", "Qual foi o seu primeiro torneio, o primeiro torneio-"),
        Bloco("R", "Aham."),
        Bloco("P", "Que você participou-"),
        Bloco("R", "Tá."),
        Bloco("P", "...presencialmente?"),
    ]
    saida = costurar(blocos, Relatorio(), ROTEIRO)
    assert texto(saida) == [
        ("P", "Qual foi o seu primeiro torneio, o primeiro torneio Que você participou presencialmente?")
    ]


def test_sem_roteiro_a_condensacao_ainda_costura():
    """O roteiro e opcional: quem nao tem so perde as regras de chamada."""
    blocos = [Bloco("P", "E aí, cara-"), Bloco("R", "Oi."), Bloco("P", "...tudo bem?")]
    saida, rel = condensar(blocos, None)
    assert texto(saida) == [("P", "E aí, cara tudo bem?")]
    assert rel.ditados == 0


# --- leitura do roteiro de captacao -------------------------------------------------------


def test_roteiro_separa_pergunta_de_chamada(tmp_path: Path):
    arquivo = tmp_path / "roteiro.md"
    arquivo.write_text(
        '**LEMBRANÇA DO TORNEIO**\n\n"Qual foi seu primeiro torneio?"\n\n'
        '* "Faltam só 3 dias para encerrar a votação\\! Essa é a reta final para colocar seus'
        ' favoritos na disputa das categorias populares." Quem gravou: Camilota\n',
        encoding="utf-8",
    )
    r = carregar_roteiro(arquivo)
    assert r.perguntas == ["Qual foi seu primeiro torneio?"]
    assert len(r.ctas) == 1
    assert r.ctas[0].startswith("Faltam só 3 dias para encerrar a votação!")
    assert "Quem gravou" not in r.ctas[0]


def test_quem_gravou_no_meio_nao_engole_o_resto_da_chamada(tmp_path: Path):
    """No roteiro real "Quem gravou:" cai DENTRO das aspas, na primeira linha da chamada.

    Comendo dali ate o fim, a chamada perdia as duas frases finais — justamente as que a
    pessoa mais repete gravando, e sem elas o take nao casa com o roteiro.
    """
    arquivo = tmp_path / "roteiro.md"
    arquivo.write_text(
        '* "Começou\\! Agora depende de você e da sua comunidade. Quem gravou: Belle e Maria  \n'
        '  Acesse torneio.gg, escolha seus favoritos e vote agora."\n',
        encoding="utf-8",
    )
    (cta,) = carregar_roteiro(arquivo).ctas
    assert cta.startswith("Começou! Agora depende")
    assert cta.endswith("vote agora.")
    assert "Belle" not in cta


def test_roteiro_ausente_nao_quebra(tmp_path: Path):
    r = carregar_roteiro(tmp_path / "nao-existe.md")
    assert len(r) == 0

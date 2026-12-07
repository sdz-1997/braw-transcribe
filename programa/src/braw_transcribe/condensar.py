"""Condensa a decupagem: uma pergunta por linha, uma resposta por linha.

POR QUE ISTO EXISTE: o Scribe corta a fala em cada respiro, e a planilha saia com a estrutura
da GRAVACAO, nao da ENTREVISTA. O usuario mostrou o caso exato:

    P  Perfeito. Entao, qual foi o seu primeiro torneio e sua maior-
    R  Ai!
    P  ...lembranca da premiacao?
    R  Ah, desculpa, assim, sabe, eu fiquei pensando: e se eu botar pra gravar um TikTok?
    R  O meu primeiro torneio? O primeiro torneio. 2017, divulgo todas as edicoes...

Uma pergunta so, partida em duas linhas por um "Ai!" no meio. Na planilha de referencia dele
isso e UMA linha P e UMA linha R — ele junta na mao. Aqui sao quatro passes:

    1. ditado  — fala da direcao que e leitura do roteiro de captacao sai da planilha; o
                 usuario pediu "quando for CTA nao precisa colocar o P".
    2. eco     — ditado curto que a pessoa repete em seguida sai, para sobrar a versao dela.
    3. costura — (P, interjeicao curta, P) vira um P so. Idem para (R, interjeicao, R).
    4. juncao  — linhas seguidas do mesmo tipo viram uma.

O QUE ESTE MODULO NAO FAZ: apagar fala longa. Conversa paralela, negociacao do que dizer e
tangente ficam na planilha, dentro da celula da resposta. Escolher o que vale a pena cortar
e do usuario; o que da pra automatizar sem risco e a ESTRUTURA.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .importar import _achatar, cobertura
from .roteiro import Roteiro

# Ate quantas palavras uma fala pode ter para ser tratada como interjeicao que interrompeu a
# outra pessoa. Medido nos 14 clipes: as interrupcoes reais tem 1 a 5 palavras ("Ai!", "Hum.",
# "Uhum", "Nao?", "E, tá. Depende de voce colocar..."), e a partir de 7 ja aparece resposta de
# verdade ("Sim, a Thai. A Ju ja ganhou tambem.").
LIMITE_INTERJEICAO = 6

# Quanto da fala da direcao precisa caber dentro de uma chamada do roteiro para ela ser
# considerada leitura do texto oficial. Alto de proposito: quem le so usa palavra que esta
# escrita, enquanto pergunta de entrevista feita com as mesmas palavras comuns fica na casa
# dos 0,7 — medido nos 14 clipes, a maior pergunta de verdade deu 0,80.
FILIACAO_DITADO = 0.85
# Abaixo disso a fala e curta demais para o teste significar alguma coisa: "Comenta aqui" cabe
# inteiro em qualquer roteiro por acaso.
MIN_PALAVRAS_DITADO = 5
# Ate quantas palavras a direcao pode ditar de uma vez para valer a regra de eco. Acima
# disso quem manda e a regra de deixa, que ja olha a resposta inteira.
LIMITE_ECO = 6
# Quanto do ditado precisa reaparecer na fala seguinte para ela ser considerada eco.
ECO_MINIMO = 0.8
# Uma pergunta do roteiro nunca e descartada como interjeicao, por curta que seja.
FILIACAO_PERGUNTA = 0.7

# Marca interna de troca de chamada. Nunca chega na planilha: sai no fim da condensacao.
TIPO_BARREIRA = chr(124)

FIM_CORTADO = re.compile(r"[-–—]+$")
INICIO_RETOMADO = re.compile(r"^(?:\.{2,}|…)\s*")
PONTO_FINAL = (".", "!", "?", "…", ":", ";", ",")


@dataclass
class Bloco:
    tipo: str  # "P" ou "R"
    texto: str


@dataclass
class Relatorio:
    """O que foi mexido, para o usuario conferir sem ter que abrir o video."""

    costuras: int = 0
    descartados: list[tuple[str, str, str]] = field(default_factory=list)  # (motivo, tipo, texto)
    ditados: int = 0
    ecos: int = 0

    @property
    def descartes(self) -> int:
        return len(self.descartados)


def _palavras(texto: str) -> Counter:
    return Counter(_achatar(texto).split())


def _filiacao(alvo: str, texto: str) -> float:
    """Fracao das palavras do ALVO que aparecem no TEXTO. Barato, serve de peneira."""
    a = _palavras(alvo)
    if not a:
        return 0.0
    comuns = sum((a & _palavras(texto)).values())
    return comuns / sum(a.values())


def emendar(esquerda: str, direita: str) -> str:
    """Junta duas metades de uma fala partida no meio.

    O Scribe marca a interrupcao com traco no fim ("sua maior-") e a retomada com reticencias
    no comeco ("...lembranca da premiacao?"). Emendar sem tirar as duas marcas deixaria
    "sua maior- ...lembranca" na planilha, que e pior que o problema original.
    """
    esq = esquerda.rstrip()
    dir_ = INICIO_RETOMADO.sub("", direita.lstrip())
    cortada = bool(FIM_CORTADO.search(esq))
    if cortada:
        esq = FIM_CORTADO.sub("", esq).rstrip()
    if not esq:
        return dir_
    if not dir_:
        return esq
    return f"{esq} {dir_}"


def juntar_iguais(blocos: list[Bloco]) -> list[Bloco]:
    """Linhas seguidas do mesmo tipo viram uma. Roda depois de cada passe que remove linhas."""
    juntos: list[Bloco] = []
    for b in blocos:
        if juntos and juntos[-1].tipo == b.tipo:
            juntos[-1].texto = emendar(juntos[-1].texto, b.texto)
        else:
            juntos.append(Bloco(b.tipo, b.texto))
    return juntos


def _e_pergunta_do_roteiro(texto: str, roteiro: Roteiro | None) -> bool:
    if roteiro is None:
        return False
    return any(_filiacao(p, texto) >= FILIACAO_PERGUNTA for p in roteiro.perguntas)


def remover_ecos(
    blocos: list[Bloco], rel: Relatorio, roteiro: Roteiro | None = None
) -> list[Bloco]:
    """Fala curta da direcao que a pessoa repete em seguida: fica so a versao dela.

    Na gravacao de chamada a direcao dita ate palavra solta — "Narradores." / "Creators." /
    "Tecnicos." — e a pessoa repete uma a uma. A regra de deixa que ja existia exige duas
    palavras (senao "Ta." casaria com qualquer coisa), entao esse ditado picado sobrava; pior,
    o eco dela ficava espremido entre dois ditados e era ele que a costura jogava fora,
    deixando na planilha a voz da direcao no lugar da voz de quem esta sendo gravado.

    Aqui o criterio nao e tamanho, e ser ECO: a fala seguinte reproduz a anterior quase
    inteira. Pergunta do roteiro nunca sai, mesmo quando a pessoa a repete antes de responder.
    """
    saida: list[Bloco] = []
    for i, b in enumerate(blocos):
        proximo = blocos[i + 1] if i + 1 < len(blocos) else None
        ecoada = (
            b.tipo == "P"
            and proximo is not None
            and proximo.tipo == "R"
            and len(b.texto.split()) <= LIMITE_ECO
            and cobertura(b.texto, proximo.texto) >= ECO_MINIMO
            and not _e_pergunta_do_roteiro(b.texto, roteiro)
        )
        if ecoada:
            rel.descartados.append(("direcao ditando, ela repete", b.tipo, b.texto))
            rel.ecos += 1
            continue
        saida.append(b)
    return saida


def costurar(blocos: list[Bloco], rel: Relatorio, roteiro: Roteiro | None = None) -> list[Bloco]:
    """(X, curta, X) -> um X so. A fala curta do meio interrompeu, nao respondeu.

    O sanduiche e o que da seguranca. Uma fala curta cercada dos dois lados por falas do
    OUTRO lado nao fechou turno nenhum: quem estava com a palavra continuou logo depois. Ja
    um "Nao." que responde de verdade e seguido pela proxima PERGUNTA, nao pela continuacao
    da resposta — nao forma sanduiche e fica na planilha.
    """
    mudou = True
    while mudou:
        mudou = False
        saida: list[Bloco] = []
        i = 0
        while i < len(blocos):
            meio = blocos[i + 1] if i + 1 < len(blocos) else None
            fim = blocos[i + 2] if i + 2 < len(blocos) else None
            sanduiche = (
                meio is not None
                and fim is not None
                and blocos[i].tipo == fim.tipo
                and meio.tipo != blocos[i].tipo
                and meio.tipo != TIPO_BARREIRA
                and blocos[i].tipo != TIPO_BARREIRA
                and len(meio.texto.split()) <= LIMITE_INTERJEICAO
                and not _e_pergunta_do_roteiro(meio.texto, roteiro)
            )
            if sanduiche:
                rel.descartados.append(("interrompeu a fala", meio.tipo, meio.texto))
                rel.costuras += 1
                saida.append(Bloco(blocos[i].tipo, emendar(blocos[i].texto, fim.texto)))
                i += 3
                mudou = True
                continue
            saida.append(blocos[i])
            i += 1
        blocos = saida
    return blocos


def _chamada_mais_proxima(texto: str, roteiro: Roteiro) -> tuple[int, float]:
    """Qual chamada do roteiro a fala esta reproduzindo, e o quanto dela cabe la dentro."""
    palavras = _palavras(texto)
    total = sum(palavras.values())
    if not total:
        return -1, 0.0
    notas = [
        (sum((palavras & _palavras(cta)).values()) / total, i)
        for i, cta in enumerate(roteiro.ctas)
    ]
    nota, indice = max(notas, default=(0.0, -1))
    return indice, nota


def _dentro_do_roteiro(texto: str, roteiro: Roteiro) -> float:
    """Quanto da fala cabe dentro de alguma chamada do roteiro, de 0 a 1.

    O sentido da conta importa. Medir quanto do ROTEIRO aparece na fala nao serve: a direcao
    dita a chamada em pedacos ("Comecou! Agora depende de voce e da sua comunidade..." e
    depois "Colocar os seus idolos entre os indicados"), e cada pedaco cobre pouco do texto
    oficial. Ja o contrario e caracteristico: quem esta LENDO o roteiro nao usa nenhuma
    palavra que nao esteja la.
    """
    palavras = _palavras(texto)
    total = sum(palavras.values())
    if not total:
        return 0.0
    return max(
        (sum((palavras & _palavras(cta)).values()) / total for cta in roteiro.ctas),
        default=0.0,
    )


def remover_ditados(blocos: list[Bloco], roteiro: Roteiro | None, rel: Relatorio) -> list[Bloco]:
    """Tira a fala da direcao quando ela e leitura do roteiro, nao pergunta.

    O usuario pediu isso explicitamente: "quando for CTA nao precisa colocar o P, coloca so a
    frase do CTA". So que a regra antiga de deixa comparava o P com a resposta seguinte, e nao
    pegava quando a pessoa tropecava na primeira tentativa — o texto ditado sobrava na
    planilha e ainda partia a fala dela em duas linhas. Comparar com o roteiro pega os dois
    casos, porque nao depende de como ela respondeu.
    """
    if roteiro is None or not roteiro.ctas:
        return blocos
    saida: list[Bloco] = []
    ultima_chamada = -1
    for b in blocos:
        qual, nota = (
            _chamada_mais_proxima(b.texto, roteiro) if b.tipo == "P" else (-1, 0.0)
        )
        e_leitura = (
            b.tipo == "P"
            and len(b.texto.split()) >= MIN_PALAVRAS_DITADO
            and nota >= FILIACAO_DITADO
        )
        if e_leitura:
            # Barreira ao TROCAR de chamada: sem ela, tirar o texto ditado cola uma chamada
            # na outra e a sessao inteira de CTA vira uma celula so — deu 406 palavras num
            # clipe. O usuario pediu uma linha por frase de chamada.
            if qual != ultima_chamada:
                saida.append(Bloco(TIPO_BARREIRA, ""))
                ultima_chamada = qual
            rel.descartados.append(("direcao lendo o roteiro", b.tipo, b.texto))
            rel.ditados += 1
            continue
        saida.append(b)
    return saida


def condensar(
    blocos: list[Bloco], roteiro: Roteiro | None = None, *, manter_deixas: bool = False
) -> tuple[list[Bloco], Relatorio]:
    """Passa os tres passes na ordem que importa e devolve o resultado com o relatorio.

    A ORDEM NAO E LIVRE: o texto ditado sai antes da juncao, senao ele ja teria grudado na
    pergunta vizinha e sairia junto com ela — ou pior, seguraria duas falas da pessoa
    separadas em duas linhas, que e justamente o que se quer desfazer.
    """
    rel = Relatorio()
    blocos = [Bloco(b.tipo, b.texto) for b in blocos]
    if not manter_deixas:
        # As duas primeiras regras tiram fala da DIRECAO ditando — e a mesma natureza da
        # deixa, entao quem pediu para manter deixa quer manter isto tambem.
        blocos = remover_ditados(blocos, roteiro, rel)
        blocos = remover_ecos(blocos, rel, roteiro)
    blocos = juntar_iguais(blocos)
    blocos = costurar(blocos, rel, roteiro)
    # A juncao final acontece com as barreiras AINDA no lugar: e o que impede uma chamada de
    # colar na seguinte. Tirar as barreiras antes desfazia o efeito todo, calado.
    blocos = juntar_iguais(blocos)
    return [b for b in blocos if b.tipo != TIPO_BARREIRA], rel

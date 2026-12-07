"""Aplica a revisao de texto da decupagem — e prova que ninguem inventou fala.

POR QUE ISTO EXISTE: a condensacao automatica arruma a ESTRUTURA (uma pergunta por linha,
uma resposta por linha), mas nao arruma o TEXTO. Sobra gaguejo, take refeito tres vezes,
piada no meio da chamada, resposta que comeca no meio. Isso nao da pra resolver com regra:
precisa alguem lendo e decidindo o que e fala util.

O risco de deixar um modelo reescrever transcricao e obvio — ele "melhora" a frase e coloca
na boca da pessoa palavra que ela nao disse. Numa decupagem que vai virar corte de video,
isso e inaceitavel: o texto tem que casar com o que sai no audio.

A trava e simples e mecanica: o texto revisado precisa ser SUBSEQUENCIA do original. Da pra
apagar qualquer palavra, em qualquer lugar; nao da pra trocar nem acrescentar nenhuma. Se
alguem tentar, `aplicar` levanta erro dizendo qual fala e qual palavra sobrou.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

# A comparacao ignora o que nao muda o que foi dito: caixa, acento e pontuacao. Assim da pra
# fechar aspas, tirar um traco de interrupcao ou trocar reticencias por virgula sem que a
# trava reclame — mas trocar "esportes" por "esports" continua sendo palavra nova.
SO_LETRA_E_NUMERO = re.compile(r"[^\w\s]", re.UNICODE)


class RevisaoInvalida(RuntimeError):
    """Alguem escreveu palavra que nao estava na fala original."""


def normalizar(texto: str) -> list[str]:
    sem_acento = unicodedata.normalize("NFKD", texto.lower())
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return SO_LETRA_E_NUMERO.sub(" ", sem_acento).split()


def palavra_inventada(original: str, revisado: str) -> str | None:
    """Devolve a primeira palavra do texto revisado que nao cabe na ordem do original."""
    fonte = normalizar(original)
    i = 0
    for palavra in normalizar(revisado):
        while i < len(fonte) and fonte[i] != palavra:
            i += 1
        if i == len(fonte):
            return palavra
        i += 1
    return None


def carregar_revisao(caminho: Path) -> dict[str, str | None]:
    """Le o arquivo de revisao. Chaves comecando com "_" sao comentario."""
    if not caminho.is_file():
        return {}
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return {k: v for k, v in dados.items() if not k.startswith("_")}


def aplicar(
    linhas: list[tuple], clipe: str, revisao: dict[str, str | list | None]
) -> tuple[list[tuple], int, int]:
    """Troca os textos revisados e tira as linhas marcadas com null.

    `linhas` sao as tuplas (ARQUIVO, TIPO, CONTEUDO) ja condensadas. O valor da revisao pode
    ser texto (troca), null (tira a linha) ou LISTA de textos (parte a linha em varias).

    A lista existe porque a direcao as vezes emenda tres chamadas seguidas sem parar, e a
    condensacao entrega as tres numa fala so. Quem revisa precisa poder separar — o usuario
    quer uma linha por chamada. A trava vale igual: e a lista INTEIRA, na ordem, que tem de
    caber dentro da fala original.

    Devolve as linhas novas, quantas foram reescritas e quantas foram removidas.
    """
    saida: list[tuple] = []
    reescritas = removidas = 0
    for i, (arquivo, tipo, texto) in enumerate(linhas):
        chave = f"{clipe}#{i:03d}"
        if chave not in revisao:
            saida.append((arquivo, tipo, texto))
            continue
        novo = revisao[chave]
        if novo is None:
            removidas += 1
            continue
        partes = [novo] if isinstance(novo, str) else list(novo)
        intrusa = palavra_inventada(texto, " ".join(partes))
        if intrusa is not None:
            raise RevisaoInvalida(
                f"{chave}: a revisao usa {intrusa!r}, que nao esta na fala original.\n"
                f"  original: {texto[:160]}\n"
                f"  revisado: {' '.join(partes)[:160]}"
            )
        reescritas += 1
        saida.extend((arquivo, tipo, parte) for parte in partes)

    # O nome do clipe fica na primeira linha QUE SOBROU: se a linha de abertura saiu na
    # revisao, o bloco comecaria sem identificacao nenhuma na planilha.
    renumeradas = [(clipe if i == 0 else None, t, c) for i, (_, t, c) in enumerate(saida)]
    return renumeradas, reescritas, removidas

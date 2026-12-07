"""Le o roteiro de captacao e devolve as frases que a producao mandou gravar.

POR QUE ISTO EXISTE: a decupagem tem duas naturezas misturadas no mesmo clipe. Metade e
entrevista — pergunta da direcao, resposta da pessoa — e metade e gravacao de chamada (CTA),
onde a direcao dita uma frase pronta e a pessoa repete ate sair limpa. Sem saber qual era a
frase pronta, um take ruim e um take bom sao indistinguiveis: os dois sao a mesma pessoa
falando quase a mesma coisa.

Com o roteiro em maos da pra escolher o take que mais se aproxima do texto oficial e jogar
fora as tentativas — que e exatamente o que o usuario faz na mao na planilha de referencia.

O arquivo e um Markdown exportado do Google Docs, entao vem com escapes (`\\!`, `\\-`) e com
"Quem gravou: Fulano" grudado dentro das aspas em alguns itens. Tudo isso sai aqui.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# O Docs exporta pontuacao escapada; para casar com fala transcrita isso tem que sumir.
ESCAPE_MD = re.compile(r"\\([!.\-\[\]*_])")
NEGRITO = re.compile(r"\*+")
LINK_MD = re.compile(r"\[([^\]]+)\]\([^)]*\)")
# "Quem gravou: Belle, Spacca e Maria" as vezes cai DENTRO das aspas da frase. So a linha
# dele sai: com DOTALL levava junto o resto da chamada, que continua na linha seguinte —
# a chamada "Comecou!" perdia as duas frases finais, as que a pessoa mais repete gravando.
QUEM_GRAVOU = re.compile(r"Quem gravou:[^\n]*", re.IGNORECASE)
ASPAS = re.compile(r'["\u201c\u201d]([^"\u201c\u201d]{12,})["\u201c\u201d]')
# "**1\. NYVI**" abre um bloco de CTA de host, que vem solto em paragrafos, sem aspas.
ABRE_BLOCO_HOST = re.compile(r"^\**\s*\d+\s*\\?\.\s*([A-ZÁÉÍÓÚÂÊÔÃÕÇ ]{3,})\**\s*$")
ESPACOS = re.compile(r"\s+")

# Pergunta de entrevista e curta e termina em interrogacao; frase de chamada e longa ou
# imperativa. O corte esta folgado: a maior pergunta do roteiro tem 19 palavras e a menor
# chamada tem 21.
MAX_PALAVRAS_PERGUNTA = 20


@dataclass
class Roteiro:
    """As perguntas padrao e as frases de chamada, ja limpas."""

    perguntas: list[str] = field(default_factory=list)
    ctas: list[str] = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.perguntas) + len(self.ctas)


def _limpar(trecho: str) -> str:
    trecho = LINK_MD.sub(r"\1", trecho)
    trecho = ESCAPE_MD.sub(r"\1", trecho)
    trecho = QUEM_GRAVOU.sub(" ", trecho)
    trecho = NEGRITO.sub("", trecho)
    return ESPACOS.sub(" ", trecho).strip()


def _blocos_de_host(texto: str) -> list[str]:
    """As chamadas dos hosts vem em paragrafos soltos, sem aspas, sob um titulo numerado.

    Sao os textos mais longos do roteiro (a da Nyvi tem cinco paragrafos) e sao gravados em
    pedacos, um paragrafo por take. Junta tudo num bloco so: quem compara take com roteiro
    depois olha por cobertura, entao o bloco inteiro serve de gabarito para qualquer pedaco.
    """
    blocos: list[str] = []
    juntando: list[str] | None = None
    for linha in texto.splitlines():
        crua = linha.strip()
        if ABRE_BLOCO_HOST.match(crua):
            if juntando:
                blocos.append(" ".join(juntando))
            juntando = []
            continue
        if juntando is None:
            continue
        if crua.lower().startswith("quem gravou") or crua.startswith("---"):
            if juntando:
                blocos.append(" ".join(juntando))
            juntando = None
            continue
        limpa = _limpar(crua)
        if limpa:
            juntando.append(limpa)
    if juntando:
        blocos.append(" ".join(juntando))
    return [b for b in blocos if len(b.split()) >= 8]


def carregar_roteiro(caminho: Path) -> Roteiro:
    """Devolve as perguntas e as chamadas do roteiro, sem repetidas."""
    if not caminho.is_file():
        return Roteiro()
    texto = caminho.read_text(encoding="utf-8")

    perguntas: list[str] = []
    ctas: list[str] = []
    vistas: set[str] = set()

    def guardar(frase: str) -> None:
        frase = _limpar(frase)
        if not frase or frase.lower() in vistas:
            return
        vistas.add(frase.lower())
        curta = len(frase.split()) <= MAX_PALAVRAS_PERGUNTA
        (perguntas if (frase.endswith("?") and curta) else ctas).append(frase)

    for achado in ASPAS.finditer(texto):
        guardar(achado.group(1))
    for bloco in _blocos_de_host(texto):
        guardar(bloco)

    return Roteiro(perguntas=perguntas, ctas=[c for c in ctas if len(c.split()) >= 5])

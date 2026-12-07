"""Importa transcricao da ElevenLabs (Scribe) e monta a planilha de decupagem.

POR QUE ESTE MODULO EXISTE: o usuario transcreveu na ElevenLabs, cujo modelo saiu melhor em
pt-BR que o faster-whisper local — e, principalmente, cuja diarizacao acerta os clipes em que
a nossa colapsava as vozes. O pipeline local continua valendo para busca e miniatura; aqui a
fonte do TEXTO passa a ser o JSON deles.

O QUE O JSON TEM E O QUE NAO TEM:
    tem  — segments[].text, segments[].speaker.id, segments[].words[].text
    NAO tem — nenhum timestamp. Por isso a planilha sai com as tres colunas originais
              (ARQUIVO, TIPO, CONTEUDO) e sem coluna de timecode: nao ha de onde tirar.

O Scribe costuma achar MAIS de duas vozes: no C230 achou quatro — a entrevistada, a direcao
perguntando, e mais duas pessoas da equipe brincando na sala. Por isso quem manda e o
locutor da ENTREVISTADA, informado por fora: tudo que nao e ela vira pergunta (P).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

# Etiquetas de evento sonoro: [risada], [pigarro], [ruido de objeto sendo arrastado]...
# Saem porque nao sao fala, e a planilha de referencia do usuario nao as tem.
TAG_SOM = re.compile(r"\[[^\]]*\]")
# Alongamento de vogal vira a palavra normal: "queee" -> "que", "eee" -> "e", "ééé" -> "é".
# E artefato de transcricao de fala arrastada, nao palavra diferente.
# SO LETRA. A versao anterior casava qualquer caractere e comia as reticencias:
# "...lembranca" virava ".lembranca", e o Scribe usa "..." para marcar fala
# retomada depois de interrupcao — aquilo era informacao, nao ruido.
ALONGAMENTO = re.compile(r"([A-Za-zÀ-ÿ])\1{2,}")
ESPACOS = re.compile(r"\s+")
# Tirar a etiqueta deixa a pontuacao dela orfa: "Ah, ce ia falar da [nome]." vira "da .".
ESPACO_ANTES_DE_PONTO = re.compile(r"\s+([,.!?;:])")


@dataclass
class Turno:
    """Uma fala inteira de uma pessoa."""

    speaker: str
    texto: str


@dataclass
class Transcricao:
    arquivo: str
    turnos: list[Turno] = field(default_factory=list)
    contagem: dict[str, int] = field(default_factory=dict)
    correcoes_aplicadas: Counter = field(default_factory=Counter)
    deixas_removidas: int = 0
    relatorio: object = None  # preenchido pela condensacao, para o usuario auditar o corte

    @property
    def principal(self) -> str:
        """O locutor que mais fala — palpite para a entrevistada."""
        return max(self.contagem, key=lambda k: self.contagem[k]) if self.contagem else ""


def limpar(texto: str) -> str:
    """Tira etiqueta de som e alongamento. Nao mexe no que a pessoa disse."""
    texto = TAG_SOM.sub(" ", texto)
    texto = ALONGAMENTO.sub(r"\1", texto)
    texto = ESPACOS.sub(" ", texto)
    return ESPACO_ANTES_DE_PONTO.sub(r"\1", texto).strip()


# "Speaker 0", "Speaker 1"... e o rotulo automatico da ElevenLabs, sem informacao. Mas o
# usuario pode BATIZAR os locutores la dentro antes de exportar, e ai vem "DIRETOR",
# "CAMILOTA XP", "PESSOA DE FUNDO (NAO IMPORTA)" — que e o que interessa. Preferir o nome
# quando ele foi escolhido por gente, cair no id quando nao foi.
PADRAO_ELEVENLABS = re.compile(r"^speaker[ _]?\d+$", re.IGNORECASE)


def nome_do_locutor(speaker: dict) -> str:
    nome = (speaker.get("name") or "").strip()
    if nome and not PADRAO_ELEVENLABS.match(nome):
        return nome
    return speaker.get("id", "?")


def carregar(caminho: Path, glossario=None) -> Transcricao:
    """Le o JSON da ElevenLabs e junta os trechos seguidos da mesma voz."""
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    tr = Transcricao(arquivo=caminho.stem)

    for seg in dados.get("segments", []):
        quem = nome_do_locutor(seg.get("speaker") or {})
        bruto = seg.get("text", "")
        tr.contagem[quem] = tr.contagem.get(quem, 0) + len(bruto.split())
        texto = limpar(bruto)
        if not texto:
            continue
        if glossario is not None:
            antes = texto
            texto = glossario.apply_to_text(texto)
            if texto != antes:
                for errado, certo in glossario.corrections.items():
                    if re.search(rf"\b{re.escape(errado)}\b", antes, re.IGNORECASE):
                        tr.correcoes_aplicadas[f"{errado} -> {certo}"] += 1
        if tr.turnos and tr.turnos[-1].speaker == quem:
            tr.turnos[-1].texto = f"{tr.turnos[-1].texto} {texto}".strip()
        else:
            tr.turnos.append(Turno(speaker=quem, texto=texto))
    return tr



# ---------- deixa de CTA ----------
# Na gravacao de chamada, a direcao DITA a frase e a pessoa repete para a camera. A deixa nao
# e conteudo, e instrucao de gravacao — o usuario quer so a versao dela na planilha.
#
# O criterio e COBERTURA, nao semelhanca: quanto da fala da direcao reaparece dentro da
# resposta. Semelhanca simples falha quando a pessoa gagueja no meio ("Creator short fo--
# eita, pera la! E, creator short form"), porque a resposta fica bem mais longa que a deixa e
# a nota despenca. Cobertura enxerga que a deixa inteira esta la dentro.
#
# Isto NAO pega pergunta de entrevista, mesmo quando a pessoa repete o comeco dela antes de
# responder: em "Se voce pudesse reviver um momento do torneio, qual seria?" -> "Reviver um
# momento do torneio? Meu Deus do ceu, todos. [...]", so metade da pergunta reaparece.
COBERTURA_CTA = 0.8
# Deixa de uma palavra so ("Ta.", "Hum.") casa com qualquer coisa por acidente.
MIN_PALAVRAS_DEIXA = 2
SEM_PONTUACAO = re.compile(r"[^\w\s]", re.UNICODE)


def _achatar(texto: str) -> str:
    return " ".join(SEM_PONTUACAO.sub(" ", texto.lower()).split())


def cobertura(deixa: str, resposta: str) -> float:
    """Fracao da DEIXA que reaparece dentro da RESPOSTA, de 0 a 1."""
    from difflib import SequenceMatcher

    a, b = _achatar(deixa), _achatar(resposta)
    if not a:
        return 0.0
    casado = sum(x.size for x in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return casado / len(a)


def e_deixa_de_cta(deixa: str, resposta: str) -> bool:
    if len(deixa.split()) < MIN_PALAVRAS_DEIXA:
        return False
    return cobertura(deixa, resposta) >= COBERTURA_CTA


def linhas_para_planilha(
    tr: Transcricao,
    entrevistada: str,
    arquivo: str,
    *,
    manter_deixas: bool = False,
    roteiro=None,
) -> list[tuple]:
    """(ARQUIVO, TIPO, CONTEUDO) — o nome do arquivo so na primeira linha, como na planilha dele.

    Junta por TIPO, nao por locutor. O Scribe separa a direcao da equipe que esta na sala
    (no C230 achou quatro vozes), mas na planilha todo mundo que nao e o entrevistado e "P".
    Sem juntar, a conversa da equipe picota a resposta: medido, 130 linhas num clipe onde a
    planilha de referencia do usuario tem 13 por pessoa.
    """
    pares: list[list] = []
    for t in tr.turnos:
        tipo = "R" if t.speaker == entrevistada else "P"
        if pares and pares[-1][0] == tipo:
            pares[-1][1] = f"{pares[-1][1]} {t.texto}".strip()
        else:
            pares.append([tipo, t.texto])

    if not manter_deixas:
        # Tira a deixa ditada: fica so a versao que a pessoa falou para a camera.
        limpo: list[list] = []
        for i, (tipo, txt) in enumerate(pares):
            proximo = pares[i + 1] if i + 1 < len(pares) else None
            if tipo == "P" and proximo and proximo[0] == "R" and e_deixa_de_cta(txt, proximo[1]):
                tr.deixas_removidas += 1
                continue
            limpo.append([tipo, txt])
        pares = limpo

    # Condensa: pergunta partida no meio volta a ser uma linha so, tentativa de chamada
    # refeita sai, linhas seguidas do mesmo tipo juntam. Import aqui dentro porque o
    # condensar depende deste modulo — no topo daria import circular.
    from .condensar import Bloco, condensar

    blocos, tr.relatorio = condensar(
        [Bloco(t, x) for t, x in pares], roteiro, manter_deixas=manter_deixas
    )
    pares = [[b.tipo, b.texto] for b in blocos]

    # O nome do arquivo vai na primeira linha QUE SOBROU, nao na que era a primeira antes de
    # tirar as deixas — senao o bloco comeca sem identificacao de clipe.
    return [(arquivo if i == 0 else None, tipo, txt) for i, (tipo, txt) in enumerate(pares)]


CABECALHO_SIMPLES = ("ARQUIVO", "TIPO", "CONTEÚDO / TRANSCRIÇÃO")
LINHA_ENTREVISTADO = 2
LINHA_CABECALHO = 5


def _aba_valida(nome: str, existentes) -> str:
    limpo = "".join(" " if c in r"[]:*?/\\" else c for c in nome).strip()[:31]
    return limpo or "SEM NOME"


def escrever(
    destino: Path,
    entrevistado: str,
    arquivo: str,
    linhas: list[tuple],
) -> tuple[Path, bool]:
    """Grava as linhas na aba do entrevistado, criando ou ACRESCENTANDO.

    Acrescentar importa: a mesma pessoa pode ter varios clipes, e o usuario manda um arquivo
    por vez. Reescrever a aba a cada importacao apagaria os clipes anteriores dela.

    Devolve (caminho, aba_era_nova).
    """
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.is_file():
        wb = load_workbook(destino)
    else:
        wb = Workbook()
        wb.remove(wb.active)

    aba = _aba_valida(entrevistado, wb.sheetnames)
    nova = aba not in wb.sheetnames
    if nova:
        ws = wb.create_sheet(aba)
        ws.cell(row=LINHA_ENTREVISTADO, column=1, value=f"  ENTREVISTADO: {entrevistado}").font = (
            Font(bold=True)
        )
        for col, titulo in enumerate(CABECALHO_SIMPLES, start=1):
            ws.cell(row=LINHA_CABECALHO, column=col, value=titulo).font = Font(bold=True)
        proxima = LINHA_CABECALHO + 1
        for col, largura in enumerate((26, 6, 140), start=1):
            ws.column_dimensions[get_column_letter(col)].width = largura
        ws.freeze_panes = ws.cell(row=LINHA_CABECALHO + 1, column=1)
    else:
        ws = wb[aba]
        proxima = ws.max_row + 2  # linha em branco separando do clipe anterior

    topo = Alignment(vertical="top", wrap_text=True)
    for arq, tipo, texto in linhas:
        ws.cell(row=proxima, column=1, value=arq)
        ws.cell(row=proxima, column=2, value=tipo)
        ws.cell(row=proxima, column=3, value=texto).alignment = topo
        proxima += 1

    wb.save(destino)
    return destino, nova

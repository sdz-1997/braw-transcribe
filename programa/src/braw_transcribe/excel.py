"""Exportacao da decupagem para planilha, no formato que o usuario ja usa.

O formato veio da planilha real dele ("Decupagem.xlsx"):

    uma aba por ENTREVISTADO
    linha 2:  ENTREVISTADO: NOME
    linha 5:  ARQUIVO | TIPO | CONTEUDO / TRANSCRICAO
    dados:    o nome do arquivo so na PRIMEIRA linha de cada clipe, linha em branco entre clipes
    TIPO:     P de pergunta (a direcao) e R de resposta (o entrevistado)

Duas adaptacoes foram necessarias e estao explicadas no codigo: juntar os trechos curtos num
bloco por fala, e descobrir qual voz e a direcao.

A coluna TIMECODE entra DEPOIS das tres originais, nunca antes: assim as colunas A, B e C
continuam identicas as da planilha dele, e quem abrir o arquivo velho e o novo lado a lado ve
a mesma coisa nos mesmos lugares.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .indexer import ClipEntry, DecupagemIndex, timecode_at

CABECALHO = ("ARQUIVO", "TIPO", "CONTEÚDO / TRANSCRIÇÃO", "TIMECODE")
LINHA_CABECALHO = 5
LINHA_ENTREVISTADO = 2

# Excel recusa estes caracteres em nome de aba, e corta em 31.
PROIBIDOS_NA_ABA = set(r"[]:*?/\\")
MAX_ABA = 31


class ExcelError(RuntimeError):
    pass


@dataclass
class Fala:
    """Um turno inteiro de uma pessoa, ja juntado."""

    clip: ClipEntry
    speaker: str
    texto: str
    start: float

    @property
    def timecode(self) -> str:
        return timecode_at(self.clip.metadata, self.start)


def merge_turns(clip: ClipEntry) -> list[Fala]:
    """Junta trechos seguidos da mesma pessoa num bloco so.

    A transcricao sai em trechos do tamanho de legenda (10 a 30 palavras), mas na planilha
    dele cada linha e uma RESPOSTA INTEIRA — medido entre 74 e 398 palavras. Sem juntar, uma
    resposta viraria vinte linhas e a planilha ficaria inutilizavel.
    """
    falas: list[Fala] = []
    for seg in clip.segments:
        texto = " ".join(seg.text.split())  # a quebra de linha e da legenda, aqui atrapalha
        if not texto:
            continue
        quem = seg.speaker or ""
        if falas and falas[-1].speaker == quem:
            falas[-1].texto = f"{falas[-1].texto} {texto}".strip()
        else:
            falas.append(Fala(clip=clip, speaker=quem, texto=texto, start=seg.start))
    return falas


def detect_director(index: DecupagemIndex) -> str | None:
    """Descobre qual voz e a da direcao.

    Quem dirige aparece em MUITOS clipes e fala POUCO em cada um — faz a pergunta e cala.
    Quem e entrevistado aparece em poucos clipes e fala muito. Medido no material real:
    a voz da direcao apareceu em 10 de 18 clipes com 8,9 min de fala, enquanto o entrevistado
    campeao apareceu em 4 clipes com 18,8 min.

    Por isso o criterio e presenca primeiro, tempo de fala como desempate invertido. Se a
    captacao nao tiver uma voz recorrente, devolve None e ninguem vira "P" sozinho.
    """
    presenca: dict[str, set[str]] = {}
    tempo: dict[str, float] = {}
    for clip in index.clips:
        for fala in merge_turns(clip):
            if not fala.speaker:
                continue
            presenca.setdefault(fala.speaker, set()).add(clip.metadata.filename)
            tempo[fala.speaker] = tempo.get(fala.speaker, 0.0) + len(fala.texto.split())

    if not presenca:
        return None
    candidato = max(presenca, key=lambda v: (len(presenca[v]), -tempo.get(v, 0.0)))
    # Uma voz que aparece num clipe so nao e direcao, e o unico entrevistado daquele clipe.
    if len(presenca[candidato]) < 2:
        return None
    return candidato


def _palavras_por_voz(clip: ClipEntry) -> dict[str, int]:
    por_voz: dict[str, int] = {}
    for fala in merge_turns(clip):
        if fala.speaker:
            por_voz[fala.speaker] = por_voz.get(fala.speaker, 0) + len(fala.texto.split())
    return por_voz


def asker_in(clip: ClipEntry, director: str | None) -> str | None:
    """Quem faz as PERGUNTAS neste clipe.

    A identidade global de voz e a fonte preferida, mas ela nao cobre tudo: medido no
    material real, a voz da direcao foi reconhecida em 10 dos 18 clipes — nos outros ela fala
    pouco demais para o modelo caracterizar o timbre. Nesses clipes, sem uma regra local,
    NINGUEM virava "P" e a planilha saia com pergunta marcada como resposta.

    A regra local: numa entrevista de duas vozes, quem entrevista fala MENOS. Vale mesmo
    quando o timbre nao casou com o resto da captacao, porque olha so este clipe.

    Com uma voz so nao ha o que decidir: devolve None e tudo fica como resposta, que e o
    palpite honesto para depoimento a camera.
    """
    por_voz = _palavras_por_voz(clip)
    if director and director in por_voz:
        return director
    if len(por_voz) < 2:
        return None
    return min(por_voz, key=lambda v: por_voz[v])


# Abaixo desta fatia, a segunda voz do clipe e residuo, nao conversa. Medido no material
# real: os clipes saudaveis ficam entre 14% e 49%; os quebrados, em 0%, 1,6% e 6,4%.
SEPARACAO_MINIMA = 0.08
TIPO_INCERTO = "?"


def separation_is_reliable(clip: ClipEntry) -> bool:
    """Da para confiar na separacao de vozes DESTE clipe?

    Quando duas pessoas falam por cima uma da outra, ou tem timbre muito parecido, o modelo
    joga quase tudo numa voz so. Medido no C242 do material real: 271 s numa voz contra 2,7 s
    na outra, e nenhum ajuste de parametro recuperou (testados quatro pares de
    min_duration_on/off — a segunda voz ficou em ~1% em todos).

    Nesse caso o P/R seria chute. Marcar como incerto e melhor do que entregar rotulo errado
    com cara de certo: o usuario ve onde precisa olhar em vez de descobrir depois.
    """
    por_voz = _palavras_por_voz(clip)
    if len(por_voz) < 2:
        return False
    return min(por_voz.values()) / max(sum(por_voz.values()), 1) >= SEPARACAO_MINIMA


def _interviewee(clip: ClipEntry, director: str | None) -> str:
    """Quem e o entrevistado DESTE clipe: a voz que mais fala, tirando quem pergunta."""
    por_voz = _palavras_por_voz(clip)
    pergunta = asker_in(clip, director)
    candidatos = {v: n for v, n in por_voz.items() if v != pergunta}
    if not candidatos:
        return "SEM VOZ"
    return max(candidatos, key=lambda v: candidatos[v])


def group_by_interviewee(
    index: DecupagemIndex, director: str | None
) -> dict[str, list[ClipEntry]]:
    """Agrupa os clipes por entrevistado, preservando a ordem da captacao."""
    grupos: dict[str, list[ClipEntry]] = {}
    for clip in index.clips:
        grupos.setdefault(_interviewee(clip, director), []).append(clip)
    return grupos


def sheet_name(bruto: str, usados: set[str]) -> str:
    """Nome de aba valido e unico.

    O Excel recusa []:*?/\\ e corta em 31 caracteres. Nome repetido faz o openpyxl
    sobrescrever a aba anterior EM SILENCIO — daria perda de dados sem erro nenhum.
    """
    limpo = "".join(" " if c in PROIBIDOS_NA_ABA else c for c in bruto).strip() or "SEM NOME"
    limpo = limpo[:MAX_ABA]
    if limpo not in usados:
        usados.add(limpo)
        return limpo
    for i in range(2, 100):
        sufixo = f" ({i})"
        tentativa = limpo[: MAX_ABA - len(sufixo)] + sufixo
        if tentativa not in usados:
            usados.add(tentativa)
            return tentativa
    raise ExcelError(f"nao consegui criar nome de aba unico para {bruto!r}")


def write_xlsx(
    index: DecupagemIndex,
    path: Path,
    *,
    director: str | None = None,
    uma_aba: bool = False,
) -> Path:
    """Escreve a planilha. Devolve o caminho."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font
        from openpyxl.utils import get_column_letter
    except ImportError as exc:  # pragma: no cover — depende do ambiente
        raise ExcelError(
            "openpyxl nao instalado. Rode: uv pip install openpyxl"
        ) from exc

    if director is None:
        director = detect_director(index)

    grupos = (
        {"DECUPAGEM": list(index.clips)} if uma_aba else group_by_interviewee(index, director)
    )

    wb = Workbook()
    wb.remove(wb.active)
    usados: set[str] = set()
    negrito = Font(bold=True)
    topo = Alignment(vertical="top", wrap_text=True)

    for entrevistado, clipes in grupos.items():
        ws = wb.create_sheet(sheet_name(entrevistado, usados))
        ws.cell(row=LINHA_ENTREVISTADO, column=1, value=f"  ENTREVISTADO: {entrevistado}").font = (
            negrito
        )
        for col, titulo in enumerate(CABECALHO, start=1):
            ws.cell(row=LINHA_CABECALHO, column=col, value=titulo).font = negrito

        linha = LINHA_CABECALHO + 1
        for clip in clipes:
            falas = merge_turns(clip)
            if not falas:
                continue
            # Decidido POR CLIPE: a identidade global nao cobre todos, ver asker_in().
            pergunta = asker_in(clip, director)
            confiavel = separation_is_reliable(clip)
            for i, fala in enumerate(falas):
                # O nome do arquivo so na PRIMEIRA linha do bloco, como na planilha dele.
                if i == 0:
                    ws.cell(row=linha, column=1, value=clip.metadata.filename)
                if not confiavel:
                    tipo = TIPO_INCERTO
                else:
                    tipo = "P" if (pergunta and fala.speaker == pergunta) else "R"
                ws.cell(row=linha, column=2, value=tipo)
                ws.cell(row=linha, column=3, value=fala.texto).alignment = topo
                ws.cell(row=linha, column=4, value=fala.timecode)
                linha += 1
            linha += 1  # linha em branco entre clipes

        larguras = (26, 6, 120, 14)
        for col, largura in enumerate(larguras, start=1):
            ws.column_dimensions[get_column_letter(col)].width = largura
        ws.freeze_panes = ws.cell(row=LINHA_CABECALHO + 1, column=1)

    if not wb.sheetnames:  # captacao vazia: nao gerar arquivo sem nenhuma aba
        wb.create_sheet("DECUPAGEM")

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path

"""Escreve a decupagem DENTRO da planilha-modelo do usuario, preservando o visual.

POR QUE ISTO EXISTE: a primeira versao recriava a planilha do zero e imitava o formato. So
que o arquivo real dele tem um desenho que eu nao tinha visto — fonte Lexend, cabecalho preto
com texto dourado, e principalmente linhas P e R com FUNDOS DIFERENTES (P escuro com texto
branco, R claro com texto escuro e a etiqueta em dourado). Imitar isso na mao seria copiar
valores de cor a mao e errar em algum.

A saida agora parte do arquivo dele: os estilos nao sao reproduzidos, sao os mesmos objetos
copiados celula a celula. Se ele mudar o visual do modelo, a proxima geracao acompanha
sozinha, sem ninguem mexer neste codigo.

O arquivo de origem NUNCA e alterado: tudo acontece numa copia.
"""

from __future__ import annotations

from copy import copy
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

LINHA_ENTREVISTADO = 2
LINHA_CABECALHO = 5
PRIMEIRA_LINHA = LINHA_CABECALHO + 1
COLUNAS = (1, 2, 3)  # ARQUIVO, TIPO, CONTEUDO


class ModeloError(RuntimeError):
    pass


@dataclass
class Estilos:
    """Estilos vivos, colhidos da aba-modelo. Um por papel de celula."""

    titulo: object = None
    cabecalho: dict = field(default_factory=dict)
    pergunta: dict = field(default_factory=dict)
    resposta: dict = field(default_factory=dict)
    larguras: dict = field(default_factory=dict)
    altura_linha: float | None = None
    freeze: str | None = None


@dataclass
class Aparencia:
    """Como uma celula e desenhada, DESLIGADA da celula de origem.

    Guardar a celula em si nao funciona: `preparar()` limpa as linhas de dados logo depois de
    colher os estilos, e a amostra sumiria junto com o que ela apontava. Foi exatamente o que
    aconteceu na primeira versao — titulo e cabecalho saiam certos e o miolo saia pelado.
    """

    font: object
    fill: object
    alignment: object
    border: object
    number_format: str
    valor: object = None


def _capturar(cel) -> Aparencia:
    return Aparencia(
        font=copy(cel.font),
        fill=copy(cel.fill),
        alignment=copy(cel.alignment),
        border=copy(cel.border),
        number_format=cel.number_format,
        valor=cel.value,
    )


def _copiar_estilo(origem: Aparencia, destino) -> None:
    """Aplica a aparencia guardada numa celula, sem tocar no valor dela.

    `copy()` de novo aqui: os objetos de estilo do openpyxl sao compartilhados, e atribuir a
    mesma referencia a varias celulas faria uma edicao futura vazar para todas.
    """
    destino.font = copy(origem.font)
    destino.fill = copy(origem.fill)
    destino.alignment = copy(origem.alignment)
    destino.border = copy(origem.border)
    destino.number_format = origem.number_format


def colher_estilos(ws) -> Estilos:
    """Le a aba-modelo e guarda como cada papel de celula e desenhado.

    Procura a primeira linha P e a primeira linha R de verdade, em vez de assumir que sao a 6
    e a 7: se o modelo comecar por R, fixar a posicao pintaria tudo com o estilo errado.
    """
    est = Estilos()
    est.titulo = _capturar(ws.cell(row=LINHA_ENTREVISTADO, column=1))
    est.cabecalho = {c: _capturar(ws.cell(row=LINHA_CABECALHO, column=c)) for c in COLUNAS}
    est.larguras = {k: v.width for k, v in ws.column_dimensions.items() if v.width}
    est.freeze = ws.freeze_panes

    for linha in range(PRIMEIRA_LINHA, min(ws.max_row, PRIMEIRA_LINHA + 60) + 1):
        tipo = ws.cell(row=linha, column=2).value
        alvo = est.pergunta if tipo == "P" else est.resposta if tipo == "R" else None
        if alvo is not None and not alvo:
            alvo.update({c: _capturar(ws.cell(row=linha, column=c)) for c in COLUNAS})
            if est.altura_linha is None:
                est.altura_linha = ws.row_dimensions[linha].height
        if est.pergunta and est.resposta:
            break

    if not est.pergunta or not est.resposta:
        raise ModeloError(
            "a aba-modelo precisa ter pelo menos uma linha P e uma linha R para eu aprender "
            "o visual de cada uma"
        )
    return est


def limpar_conteudo(ws, ate: int | None = None) -> None:
    """Apaga valor E aparencia das linhas de dados, deixando cabecalho e titulo.

    Limpar so o valor deixaria o fundo escuro/claro da linha antiga pintado numa linha que
    agora esta vazia — a planilha sairia com faixas soltas no fim.
    """
    from openpyxl.styles import Alignment, Border, Font, PatternFill

    limpo = {
        "font": Font(),
        "fill": PatternFill(),
        "alignment": Alignment(),
        "border": Border(),
    }
    ultima = ate or ws.max_row
    # Desfaz as mesclagens da area de dados. Sem isso, escrever numa celula mesclada estoura
    # ("MergedCell object attribute value is read-only") — e as do modelo sao muitas: o
    # ARQUIVO e mesclado VERTICALMENTE ao longo do bloco do clipe, e a linha separadora e
    # mesclada na largura toda. As de cima (titulo, cabecalho) ficam intactas.
    for faixa in [str(x) for x in ws.merged_cells.ranges]:
        if ws[faixa.split(":")[0]].row >= PRIMEIRA_LINHA:
            ws.unmerge_cells(faixa)
    for linha in range(PRIMEIRA_LINHA, ultima + 1):
        for col in range(1, ws.max_column + 1):
            cel = ws.cell(row=linha, column=col)
            cel.value = None
            for nome, valor in limpo.items():
                setattr(cel, nome, copy(valor))


class _BytesReutilizavel(BytesIO):
    """Buffer de imagem que ignora close().

    O Pillow 12 fecha o buffer da imagem depois de grava-la. Esta planilha e salva DUAS vezes
    — uma em `preparar()`, outra no fim do processo — e o segundo save morria com
    "I/O operation on closed file" no logo que vem da aba-modelo, sem gerar arquivo nenhum.
    Ignorar o close mantem o logo legivel em todas as gravacoes.
    """

    def close(self) -> None:  # noqa: D102
        pass


def _preservar_imagens(wb) -> None:
    """Troca os buffers das imagens por buffers que sobrevivem a varios saves."""
    for ws in wb.worksheets:
        for img in getattr(ws, "_images", []):
            dados = getattr(img.ref, "getvalue", None)
            if dados is not None:
                img.ref = _BytesReutilizavel(dados())


def preparar(origem: Path, destino: Path, aba_modelo: str) -> tuple[object, Estilos]:
    """Abre a planilha do usuario, guarda o visual e devolve um arquivo limpo.

    A origem nao e tocada: `destino` e outro arquivo.
    """
    from openpyxl import load_workbook

    if not origem.is_file():
        raise ModeloError(f"planilha-modelo nao encontrada: {origem}")
    wb = load_workbook(origem)
    _preservar_imagens(wb)
    if aba_modelo not in wb.sheetnames:
        raise ModeloError(f"aba {aba_modelo!r} nao existe. Abas: {wb.sheetnames}")

    est = colher_estilos(wb[aba_modelo])
    for nome in list(wb.sheetnames):
        if nome != aba_modelo:
            del wb[nome]
    limpar_conteudo(wb[aba_modelo])
    destino.parent.mkdir(parents=True, exist_ok=True)
    wb.save(destino)
    return wb, est


def aba_para(wb, nome: str, est: Estilos, modelo: str):
    """Devolve a aba do entrevistado, criando-a com o visual do modelo se preciso."""
    if nome in wb.sheetnames:
        return wb[nome]
    nova = wb.copy_worksheet(wb[modelo])
    nova.title = nome
    limpar_conteudo(nova)
    return nova


def escrever_bloco(ws, est: Estilos, entrevistado: str, linhas: list[tuple]) -> int:
    """Grava um bloco de clipe no fim da aba, com o visual do modelo. Devolve a proxima linha.

    Cada linha e pintada conforme o TIPO: P e R tem fundos diferentes na planilha do usuario,
    e e isso que faz a leitura funcionar de relance.
    """
    _copiar_estilo(est.titulo, ws.cell(row=LINHA_ENTREVISTADO, column=1))
    ws.cell(row=LINHA_ENTREVISTADO, column=1, value=f"  ENTREVISTADO: {entrevistado}")
    for col in COLUNAS:
        destino = ws.cell(row=LINHA_CABECALHO, column=col)
        _copiar_estilo(est.cabecalho[col], destino)
        destino.value = est.cabecalho[col].valor

    # Procura a ULTIMA linha com conteudo, nao a primeira vazia. Com dois clipes ja na aba, a
    # primeira linha vazia e a SEPARADORA entre eles — e o terceiro bloco escreveria em cima
    # do segundo. Deu erro de verdade ("MergedCell object attribute value is read-only"),
    # porque a coluna do arquivo do bloco anterior esta mesclada.
    ultima_ocupada = PRIMEIRA_LINHA - 1
    for linha in range(PRIMEIRA_LINHA, ws.max_row + 1):
        if any(ws.cell(row=linha, column=c).value is not None for c in COLUNAS):
            ultima_ocupada = linha

    # Linha em branco separando do clipe anterior, como na planilha do usuario.
    atual = ultima_ocupada + 2 if ultima_ocupada >= PRIMEIRA_LINHA else PRIMEIRA_LINHA
    inicio = atual
    for _arquivo, tipo, texto in linhas:
        estilo = est.pergunta if tipo == "P" else est.resposta
        for col, valor in zip(COLUNAS, (None, tipo, texto), strict=True):
            cel = ws.cell(row=atual, column=col)
            _copiar_estilo(estilo[col], cel)
            cel.value = valor
        if est.altura_linha:
            ws.row_dimensions[atual].height = est.altura_linha
        atual += 1

    # O ARQUIVO ocupa UMA celula mesclada ao longo de todo o bloco, como no modelo — nao o
    # nome repetido nem so na primeira linha solta.
    nome_arquivo = next((a for a, _, _ in linhas if a), None)
    if nome_arquivo and atual > inicio:
        ws.cell(row=inicio, column=1, value=nome_arquivo)
        if atual - 1 > inicio:
            ws.merge_cells(start_row=inicio, start_column=1, end_row=atual - 1, end_column=1)

    for letra, largura in est.larguras.items():
        ws.column_dimensions[letra].width = largura
    if est.freeze:
        ws.freeze_panes = est.freeze
    return atual

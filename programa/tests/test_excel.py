"""Testes da exportacao para planilha.

O formato-alvo veio da planilha real do usuario ("Decupagem.xlsx"): uma aba por
entrevistado, ARQUIVO/TIPO/CONTEUDO, P para pergunta e R para resposta.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from braw_transcribe.excel import (
    CABECALHO,
    LINHA_CABECALHO,
    asker_in,
    detect_director,
    group_by_interviewee,
    merge_turns,
    separation_is_reliable,
    sheet_name,
    write_xlsx,
)
from braw_transcribe.indexer import ClipEntry, DecupagemIndex, IndexSegment
from braw_transcribe.metadata import ClipMetadata


def clipe(nome: str, *falas) -> ClipEntry:
    """falas = (texto, locutor). Meio segundo por palavra, so para dar tempos plausiveis."""
    segs, t = [], 0.0
    for texto, quem in falas:
        dur = max(1.0, len(texto.split()) * 0.5)
        segs.append(IndexSegment(t, t + dur, texto, speaker=quem))
        t += dur
    return ClipEntry(
        metadata=ClipMetadata(
            path=Path(nome), filename=nome, size_bytes=10**9, duration=t, fps=30.0,
            timecode="01:00:00:00",
        ),
        segments=segs,
    )


def indice(*clipes) -> DecupagemIndex:
    return DecupagemIndex(root=Path("S:/cap"), created_at="2026-08-17", clips=list(clipes))


def test_trechos_seguidos_da_mesma_voz_viram_um_bloco():
    """Na planilha do usuario cada R e uma RESPOSTA INTEIRA (74 a 398 palavras).

    A transcricao sai em trechos de legenda; sem juntar, uma resposta viraria vinte linhas.
    """
    c = clipe("C1.braw", ("Qual momento?", "Dir"), ("Foi em 2017", "Ana"), ("na final", "Ana"))
    falas = merge_turns(c)

    assert [f.speaker for f in falas] == ["Dir", "Ana"]
    assert falas[1].texto == "Foi em 2017 na final"


def test_quebra_de_linha_da_legenda_nao_vaza_para_a_planilha():
    c = clipe("C1.braw", ("primeira linha\nsegunda linha", "Ana"))
    assert merge_turns(c)[0].texto == "primeira linha segunda linha"


def test_direcao_e_quem_aparece_em_mais_clipes_falando_menos():
    """Medido no material real: a direcao apareceu em 10 de 18 clipes com pouca fala;
    o entrevistado campeao, em 4 clipes com o dobro do tempo."""
    idx = indice(
        clipe("C1.braw", ("Conta pra gente", "Dir"), ("Foi assim " * 30, "Ana")),
        clipe("C2.braw", ("E depois", "Dir"), ("Entao " * 30, "Beto")),
        clipe("C3.braw", ("Fala ai", "Dir"), ("Bom " * 30, "Ana")),
    )
    assert detect_director(idx) == "Dir"


def test_voz_que_aparece_num_clipe_so_nao_vira_direcao():
    """Senao, num material de um clipe so, o entrevistado seria marcado como quem pergunta."""
    idx = indice(clipe("C1.braw", ("oi", "Ana"), ("tudo bem " * 20, "Beto")))
    assert detect_director(idx) is None


def test_pergunta_e_decidida_por_clipe_quando_a_voz_global_nao_aparece():
    """Bug real na primeira exportacao: no clipe onde a direcao nao foi reconhecida, NINGUEM
    virava P e a pergunta saia marcada como resposta.

    A regra local salva: numa entrevista de duas vozes, quem entrevista fala menos.
    """
    c = clipe(
        "C9.braw",
        ("Se voce pudesse reviver um momento, qual seria?", "X"),
        ("Reviver um momento " * 25, "Y"),
    )
    # "Dir" nao esta neste clipe — e exatamente o caso que quebrava
    assert asker_in(c, "Dir") == "X"


def test_voz_global_tem_prioridade_sobre_a_regra_local():
    """Quando a direcao ESTA no clipe, ela manda — mesmo se falar muito naquele take."""
    c = clipe("C1.braw", ("Explicando " * 40, "Dir"), ("Sim", "Ana"))
    assert asker_in(c, "Dir") == "Dir"


def test_clipe_de_uma_voz_so_fica_todo_como_resposta():
    """Depoimento a camera nao tem pergunta. Inventar um P seria informacao falsa."""
    c = clipe("C1.braw", ("Fala pessoal, eu sou o Spaca", "Ana"))
    assert asker_in(c, None) is None


def test_entrevistado_e_quem_mais_fala_tirando_quem_pergunta():
    idx = indice(
        clipe("C1.braw", ("Conta", "Dir"), ("Resposta longa " * 20, "Ana")),
        clipe("C2.braw", ("Conta", "Dir"), ("Outra longa " * 20, "Beto")),
    )
    grupos = group_by_interviewee(idx, "Dir")
    assert set(grupos) == {"Ana", "Beto"}
    assert [c.metadata.filename for c in grupos["Ana"]] == ["C1.braw"]


def test_nome_de_aba_e_saneado_e_unico():
    """Nome repetido faz o openpyxl sobrescrever a aba anterior EM SILENCIO."""
    usados: set[str] = set()
    assert sheet_name("MARI/AYREZ", usados) == "MARI AYREZ"
    assert sheet_name("MARI/AYREZ", usados) == "MARI AYREZ (2)"
    assert sheet_name("x" * 60, usados) == "x" * 31


def test_planilha_sai_no_formato_do_usuario(tmp_path):
    pytest.importorskip("openpyxl")
    import openpyxl

    idx = indice(
        clipe(
            "C1.braw",
            ("Qual foi o momento que marcou a decada para voce, e por que ele? " * 2, "Dir"),
            ("Foi a final de 2017 " * 15, "Ana"),
        ),
        clipe(
            "C2.braw",
            ("E olhando para frente, o que voce espera do proximo ciclo? " * 2, "Dir"),
            ("Ainda vem ai " * 15, "Ana"),
        ),
    )
    destino = write_xlsx(idx, tmp_path / "saida.xlsx", director="Dir")
    ws = openpyxl.load_workbook(destino)["Ana"]

    assert ws.cell(row=2, column=1).value == "  ENTREVISTADO: Ana"
    assert tuple(ws.cell(row=LINHA_CABECALHO, column=c).value for c in (1, 2, 3, 4)) == CABECALHO
    # o nome do arquivo aparece SO na primeira linha do bloco
    assert ws.cell(row=6, column=1).value == "C1.braw"
    assert ws.cell(row=7, column=1).value is None
    assert ws.cell(row=6, column=2).value == "P"
    assert ws.cell(row=7, column=2).value == "R"
    # linha em branco separando os clipes, como na planilha original
    assert ws.cell(row=8, column=3).value is None
    assert ws.cell(row=9, column=1).value == "C2.braw"


def test_timecode_vai_depois_das_tres_colunas_originais(tmp_path):
    """As colunas A, B e C tem de continuar identicas as da planilha que ele ja usa."""
    pytest.importorskip("openpyxl")
    import openpyxl

    idx = indice(clipe("C1.braw", ("Pergunta", "Dir"), ("Resposta " * 10, "Ana")))
    ws = openpyxl.load_workbook(write_xlsx(idx, tmp_path / "s.xlsx", director="Dir"))["Ana"]

    assert ws.cell(row=LINHA_CABECALHO, column=4).value == "TIMECODE"
    assert ws.cell(row=6, column=4).value == "01:00:00:00"


def test_uma_aba_junta_tudo(tmp_path):
    pytest.importorskip("openpyxl")
    import openpyxl

    idx = indice(
        clipe("C1.braw", ("Q", "Dir"), ("Resposta " * 10, "Ana")),
        clipe("C2.braw", ("Q", "Dir"), ("Resposta " * 10, "Beto")),
    )
    wb = openpyxl.load_workbook(write_xlsx(idx, tmp_path / "s.xlsx", director="Dir", uma_aba=True))
    assert wb.sheetnames == ["DECUPAGEM"]


def test_captacao_vazia_gera_arquivo_valido(tmp_path):
    """Planilha sem nenhuma aba e um arquivo corrompido para o Excel."""
    pytest.importorskip("openpyxl")
    import openpyxl

    destino = write_xlsx(indice(), tmp_path / "vazio.xlsx")
    assert openpyxl.load_workbook(destino).sheetnames == ["DECUPAGEM"]


def test_clipe_com_separacao_ruim_e_marcado_como_incerto(tmp_path):
    """C242 do material real: 271 s numa voz contra 2,7 s na outra.

    Nenhum ajuste de parametro recuperou a segunda voz (testados quatro pares de
    min_duration). Marcar P/R ali seria chute com cara de certeza — e o usuario so
    descobriria o erro depois, na planilha.
    """
    pytest.importorskip("openpyxl")
    import openpyxl

    from braw_transcribe.excel import TIPO_INCERTO

    ruim = clipe("C242.braw", ("Fala longa " * 100, "X"), ("ok", "Y"))  # 1% na segunda voz
    assert separation_is_reliable(ruim) is False

    ws = openpyxl.load_workbook(write_xlsx(indice(ruim), tmp_path / "s.xlsx"))["X"]
    tipos = {ws.cell(row=r, column=2).value for r in (6, 7)} - {None}
    assert tipos == {TIPO_INCERTO}


def test_clipe_bem_separado_continua_com_P_e_R():
    """A trava do incerto nao pode contaminar os clipes saudaveis.

    Medido: os clipes bons da captacao ficam entre 14% e 49% de voz menor.
    """
    bom = clipe(
        "C230.braw",
        ("Qual momento marcou a decada e por que ele? " * 3, "Dir"),
        ("Foi a final de 2017, sem duvida nenhuma " * 8, "Ana"),
    )
    assert separation_is_reliable(bom) is True


def test_clipe_de_uma_voz_nao_e_considerado_separado():
    """Depoimento a camera: nao ha separacao para confiar nem para desconfiar."""
    assert separation_is_reliable(clipe("C1.braw", ("Fala pessoal " * 20, "Ana"))) is False

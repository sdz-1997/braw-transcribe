"""Regressoes de bugs encontrados na revisao de 02/08/2026.

Cada teste aqui existe porque o bug correspondente passou despercebido uma vez.
"""

from pathlib import Path

from braw_transcribe.config import Config
from braw_transcribe.indexer import timecode_at
from braw_transcribe.metadata import ClipMetadata
from braw_transcribe.pipeline import cache_key


def meta(fps: float, timecode: str | None = "01:00:00:00", duration: float = 60.0) -> ClipMetadata:
    return ClipMetadata(
        path=Path("x.braw"),
        filename="x.braw",
        size_bytes=0,
        duration=duration,
        fps=fps,
        timecode=timecode,
    )


# --- Bug 1: timecode base convertido com a taxa real em vez da nominal ------------------


def test_timecode_base_preservado_em_fps_fracionario():
    """23,976 e 29,97 sao as taxas mais comuns em cinema.

    O bug convertia o timecode base com a taxa real e formatava com a nominal, o que fazia
    01:00:00:00 a 23,976 virar 00:59:56:10 — quase 4 s de erro.
    """
    for fps in (23.976, 29.97, 24.0, 30.0, 25.0, 59.94):
        assert timecode_at(meta(fps), 0) == "01:00:00:00", f"quebrou em fps={fps}"


def test_timecode_offset_avanca_corretamente():
    assert timecode_at(meta(30.0), 10) == "01:00:10:00"
    assert timecode_at(meta(30.0, "00:00:00:00"), 1.5) == "00:00:01:15"
    assert timecode_at(meta(24.0, "00:10:00:00"), 65) == "00:11:05:00"


def test_timecode_sem_base_comeca_do_zero():
    assert timecode_at(meta(30.0, None), 10) == "00:00:10:00"


def test_timecode_malformado_nao_quebra():
    assert timecode_at(meta(30.0, "isso:nao:e:timecode"), 10) == "00:00:10:00"
    assert timecode_at(meta(30.0, "01:00:00"), 10) == "00:00:10:00"


def test_timecode_fps_zero_usa_padrao():
    assert timecode_at(meta(0.0, None), 1.0) == "00:00:01:00"


# --- Bug 2: duracao acima de uma hora sem campo de hora --------------------------------


def test_duracao_longa_mostra_horas():
    """Uma entrevista de 1h30 aparecia como "90:00.0"."""
    assert meta(30.0, duration=5400.0).duration_str == "1:30:00"
    assert meta(30.0, duration=3600.0).duration_str == "1:00:00"


def test_duracao_curta_mantem_decimo_de_segundo():
    assert meta(30.0, duration=79.5).duration_str == "1:19.5"
    assert meta(30.0, duration=3599.0).duration_str == "59:59.0"


# --- Bug 3: glossario fora da chave de cache -------------------------------------------


def test_cache_invalida_ao_mudar_glossario(tmp_path):
    """O glossario vira initial_prompt e muda a transcricao.

    Sem ele na chave, editar o glossario nao reprocessava nada e os termos novos eram
    ignorados em silencio.
    """
    midia = tmp_path / "clipe.braw"
    midia.write_bytes(b"conteudo qualquer")

    cfg = Config()
    sem_glossario = cache_key(midia, cfg)

    g = tmp_path / "glossario.txt"
    g.write_text("Blackmagic\n", encoding="utf-8")
    cfg.postprocess.glossary_file = str(g)
    com_glossario = cache_key(midia, cfg)
    assert com_glossario != sem_glossario

    g.write_text("Blackmagic\nDaVinci Resolve\nBRAW\n", encoding="utf-8")
    depois_de_editar = cache_key(midia, cfg)
    assert depois_de_editar != com_glossario


def test_cache_estavel_quando_nada_muda(tmp_path):
    midia = tmp_path / "clipe.braw"
    midia.write_bytes(b"conteudo qualquer")
    cfg = Config()
    assert cache_key(midia, cfg) == cache_key(midia, cfg)


def test_cache_ignora_formato_de_saida(tmp_path):
    """Trocar o formato de saida NAO pode custar uma nova transcricao."""
    midia = tmp_path / "clipe.braw"
    midia.write_bytes(b"conteudo qualquer")
    cfg = Config()
    antes = cache_key(midia, cfg)
    cfg.output.formats = ["vtt", "md"]
    cfg.output.organize_by_type = False
    assert cache_key(midia, cfg) == antes


def test_saida_do_terminal_sobrevive_ao_codepage_ansi():
    """No Windows a saida assume cp1252 quando nao e console interativo.

    Bug real: `verificar` quebrava com UnicodeEncodeError no "v Tudo nos conformes" — ou
    seja, exatamente no caminho em que esta tudo certo. Acento em portugues cai igual.
    """
    import os
    import subprocess
    import sys

    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    codigo = (
        "from braw_transcribe import cli;"
        "cli.console.print('\u2713 concluido \u2014 transcricao pt-BR')"
    )
    r = subprocess.run(
        [sys.executable, "-c", codigo],
        capture_output=True,
        env=env,
        timeout=120,
        check=False,
    )
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert b"UnicodeEncodeError" not in r.stderr


def test_pasta_de_proxy_nao_entra_na_varredura(tmp_path):
    """Bug real: assim que os proxies foram gerados, 18 clipes viraram 36 na folha.

    O Blackmagic Proxy Generator grava em Proxy/ ao lado dos originais — exatamente onde o
    find_proxy procura. Sem esta excecao, cada clipe aparece duas vezes (o original e a sua
    propria copia leve) e a GPU transcreve o mesmo audio outra vez.
    """
    from braw_transcribe.pipeline import find_media

    (tmp_path / "C001.braw").touch()
    (tmp_path / "C002.braw").touch()
    for pasta in ("Proxy", "proxies"):
        (tmp_path / pasta).mkdir()
        (tmp_path / pasta / "C001.mov").touch()

    achados = [p.name for p in find_media(tmp_path, recursive=True)]
    assert achados == ["C001.braw", "C002.braw"]


def test_proxy_apontado_explicitamente_ainda_vale(tmp_path):
    """A excecao e da VARREDURA. Se o usuario apontar o arquivo, ele sabe o que pediu."""
    from braw_transcribe.pipeline import find_media

    (tmp_path / "Proxy").mkdir()
    alvo = tmp_path / "Proxy" / "C001.mov"
    alvo.touch()

    assert find_media(alvo, recursive=True) == [alvo]


def test_subpasta_normal_continua_sendo_varrida(tmp_path):
    """A excecao vale so para nome de pasta de proxy, nao para subpasta qualquer."""
    from braw_transcribe.pipeline import find_media

    (tmp_path / "dia_02").mkdir()
    (tmp_path / "dia_02" / "C003.braw").touch()

    assert [p.name for p in find_media(tmp_path, recursive=True)] == ["C003.braw"]


# --- Bug: logo do modelo morria no segundo save (Pillow 12) ----------------------------


def test_imagem_do_modelo_sobrevive_a_dois_saves(tmp_path):
    """A planilha do usuario tem um logo, e ela e gravada duas vezes por execucao.

    O Pillow 12 fecha o buffer da imagem depois de grava-la. Na segunda gravacao o openpyxl
    tentava reler o mesmo buffer e estourava "I/O operation on closed file" — nenhum arquivo
    saia, com a decupagem inteira ja montada em memoria.
    """
    import base64
    from io import BytesIO

    import pytest

    # o openpyxl so grava imagem com Pillow instalado; a venv de testes nao tem.
    pytest.importorskip("PIL")

    from openpyxl import Workbook
    from openpyxl.drawing.image import Image

    from braw_transcribe.modelo import _preservar_imagens

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    wb = Workbook()
    wb.active.add_image(Image(BytesIO(png)), "A1")
    _preservar_imagens(wb)

    wb.save(tmp_path / "um.xlsx")
    wb.save(tmp_path / "dois.xlsx")

    assert (tmp_path / "dois.xlsx").stat().st_size > 0

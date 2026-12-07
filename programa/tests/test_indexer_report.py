from pathlib import Path

from braw_transcribe.indexer import (
    ClipEntry,
    DecupagemIndex,
    IndexSegment,
    search,
    timecode_at,
)
from braw_transcribe.metadata import ClipMetadata
from braw_transcribe.report import render_html


def meta(**kw) -> ClipMetadata:
    base = {
        "path": Path("C021.braw"),
        "filename": "C021.braw",
        "size_bytes": 6_912_000_000,
        "duration": 79.5,
        "fps": 30.0,
        "timecode": "02:56:03:19",
        "width": 6176,
        "height": 3472,
    }
    return ClipMetadata(**{**base, **kw})


def entry(segments: list[tuple[float, float, str]] | None = None, **kw) -> ClipEntry:
    return ClipEntry(
        metadata=meta(**kw),
        segments=[IndexSegment(a, b, t) for a, b, t in (segments or [])],
    )


# --- timecode ---------------------------------------------------------------


def test_timecode_offset_from_base():
    m = meta(timecode="01:00:00:00", fps=30.0)
    assert timecode_at(m, 0) == "01:00:00:00"
    assert timecode_at(m, 10) == "01:00:10:00"
    assert timecode_at(m, 65) == "01:01:05:00"


def test_timecode_without_base_starts_at_zero():
    m = meta(timecode=None, fps=30.0)
    assert timecode_at(m, 10) == "00:00:10:00"


def test_timecode_counts_frames():
    m = meta(timecode="00:00:00:00", fps=30.0)
    assert timecode_at(m, 1.5) == "00:00:01:15"


def test_timecode_falls_back_when_fps_missing():
    m = meta(timecode=None, fps=0.0)
    assert timecode_at(m, 1.0) == "00:00:01:00"


# --- busca ------------------------------------------------------------------


def index_with(*entries: ClipEntry) -> DecupagemIndex:
    return DecupagemIndex(root=Path("S:/captacao"), created_at="2026-08-02", clips=list(entries))


def test_search_finds_case_insensitive():
    idx = index_with(entry([(0, 3, "Falando sobre o Campeonato de esports")]))
    hits = search(idx, "campeonato")
    assert len(hits) == 1
    assert hits[0][1].start == 0


def test_search_empty_query_returns_nothing():
    assert search(index_with(entry([(0, 3, "qualquer coisa")])), "   ") == []


def test_search_only_good_filters():
    idx = index_with(
        entry([(0, 3, "achou aqui")], good_take=True),
        entry([(0, 3, "achou aqui tambem")], good_take=False),
    )
    assert len(search(idx, "achou")) == 2
    assert len(search(idx, "achou", only_good=True)) == 1


# --- good_take --------------------------------------------------------------


def test_good_take_not_in_use_when_all_false():
    """A camera grava false por padrao; sem nenhum true, o campo nao esta em uso."""
    idx = index_with(entry(good_take=False), entry(good_take=False))
    assert idx.good_take_in_use is False


def test_good_take_in_use_when_any_true():
    idx = index_with(entry(good_take=False), entry(good_take=True))
    assert idx.good_take_in_use is True


# --- indice -----------------------------------------------------------------


def test_index_roundtrip(tmp_path):
    idx = index_with(entry([(0, 3, "primeiro trecho")], lens="Sigma 18-35mm"))
    path = idx.save(tmp_path / "indice.json")
    restored = DecupagemIndex.load(path)
    assert len(restored.clips) == 1
    assert restored.clips[0].text == "primeiro trecho"
    assert restored.clips[0].metadata.lens == "Sigma 18-35mm"


def test_load_missing_index_gives_actionable_error(tmp_path):
    try:
        DecupagemIndex.load(tmp_path / "nao_existe.json")
    except FileNotFoundError as exc:
        assert "indexar" in str(exc)
    else:
        raise AssertionError("deveria ter levantado FileNotFoundError")


def test_thumbnail_seconds_follow_interval():
    e = entry()
    e.thumbnails = ["miniaturas/C021/001.jpg", "miniaturas/C021/002.jpg"]
    e.thumbnail_interval = 10.0
    assert e.thumbnail_seconds() == [0.0, 10.0]


# --- html -------------------------------------------------------------------


def test_html_renders_and_contains_metadata():
    html = render_html(index_with(entry([(0, 3, "trecho de teste")], lens="Sigma 18-35mm")))
    assert "<!doctype html>" in html
    assert "Sigma 18-35mm" in html
    assert "trecho de teste" in html
    assert "6176x3472" in html


def test_html_escapes_injected_markup():
    """Texto transcrito nunca pode virar HTML executavel."""
    html = render_html(index_with(entry([(0, 3, "<script>alert(1)</script>")])))
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_html_hides_good_take_filter_when_unused():
    unused = render_html(index_with(entry(good_take=False)))
    assert "descartado" not in unused
    assert "só takes bons" not in unused

    used = render_html(index_with(entry(good_take=False), entry(good_take=True)))
    assert "descartado" in used
    assert "só takes bons" in used


def test_html_notes_missing_thumbnails():
    e = entry([(0, 3, "tem texto")])
    e.thumbnail_note = "sem proxy (o ffmpeg nao decodifica video BRAW)"
    assert "sem proxy" in render_html(index_with(e))


def test_html_handles_empty_index():
    html = render_html(DecupagemIndex(root=Path("S:/vazio"), created_at="2026-08-02"))
    assert "Nenhum clipe encontrado" in html


# --- locutores --------------------------------------------------------------


def com_vozes(*falas) -> ClipEntry:
    """falas = (inicio, fim, texto, locutor)."""
    return ClipEntry(
        metadata=meta(),
        segments=[IndexSegment(a, b, t, speaker=q) for a, b, t, q in falas],
    )


def test_html_marca_quem_fala_e_oferece_o_filtro():
    idx = DecupagemIndex(
        root=Path("S:/cap"),
        created_at="2026-08-12",
        clips=[com_vozes((0, 2, "Qual momento?", "Direcao"), (2, 4, "O meu.", "Convidado"))],
    )
    html = render_html(idx)

    assert 'data-speaker="Direcao"' in html
    assert 'class="who" data-sp="0"' in html
    assert 'class="who" data-sp="1"' in html
    assert "todas as vozes" in html
    assert ">vozes<b>2</b>" in html  # entra no resumo do topo
    # o nome original tem de sobreviver como identidade, mesmo se o usuario renomear no HTML
    assert 'data-orig="Direcao"' in html


def test_html_esconde_o_filtro_de_voz_sem_diarizacao():
    """O seletor precisa EXISTIR no DOM mesmo escondido: o JS o consulta sem condicional."""
    idx = DecupagemIndex(
        root=Path("S:/cap"),
        created_at="2026-08-12",
        clips=[entry([(0.0, 2.0, "so texto")])],
    )
    html = render_html(idx)

    assert '<select id="speaker" hidden' in html
    assert "todas as vozes" not in html
    assert ">vozes<b>" not in html
    # o JS sempre CONSULTA o botao; o que nao pode existir e o botao em si
    assert 'id="copiarNomes"' not in html


def test_html_escapa_nome_de_locutor_injetado():
    idx = DecupagemIndex(
        root=Path("S:/cap"),
        created_at="2026-08-12",
        clips=[com_vozes((0, 2, "oi", '<script>alert(1)</script>'))],
    )
    html = render_html(idx)

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_busca_por_metadado_ignora_o_texto_falado():
    """Com o filtro de voz ligado, a busca so pode enxergar as linhas visiveis.

    data-meta existe justamente para isso: sem ele, buscar uma palavra dita pela voz
    escondida traria o clipe de volta sem nenhuma linha para mostrar.
    """
    idx = DecupagemIndex(
        root=Path("S:/cap"),
        created_at="2026-08-12",
        clips=[com_vozes((0, 2, "campeonato inesquecivel", "Direcao"))],
    )
    html = render_html(idx)

    meta_attr = html.split('data-meta="')[1].split('"')[0]
    assert "campeonato" not in meta_attr
    assert "c021" in meta_attr  # o nome do arquivo continua buscavel


def test_locutores_da_captacao_saem_na_ordem_de_aparicao():
    idx = DecupagemIndex(
        root=Path("S:/cap"),
        created_at="2026-08-12",
        clips=[
            com_vozes((0, 1, "a", "Direcao"), (1, 2, "b", "Convidado")),
            com_vozes((0, 1, "c", "Convidado"), (1, 2, "d", "Terceiro")),
        ],
    )
    assert idx.all_speakers == ["Direcao", "Convidado", "Terceiro"]


def test_opcao_de_locutor_tem_aspas_no_value():
    """O rotulo padrao e "Locutor 1", com espaco.

    Sem aspas no atributo o navegador le value="Locutor" e descarta o resto — o filtro
    simplesmente nunca casa. Passou despercebido porque o primeiro teste usava nomes de uma
    palavra so.
    """
    idx = DecupagemIndex(
        root=Path("S:/cap"),
        created_at="2026-08-12",
        clips=[com_vozes((0, 2, "oi", "Locutor 1"), (2, 4, "ola", "Locutor 2"))],
    )
    html = render_html(idx)

    assert '<option value="Locutor 1">' in html
    assert '<option value="Locutor 2">' in html
    assert "value=Locutor" not in html


def test_lista_lateral_tem_um_item_por_clipe_com_nome_curto():
    """A lista e a navegacao: um item por clipe, com o prefixo comum removido."""
    idx = DecupagemIndex(
        root=Path("S:/cap"),
        created_at="2026-08-12",
        clips=[
            entry([(0.0, 2.0, "um")], filename="C021_07250322_C230.braw"),
            entry([(0.0, 2.0, "dois")], filename="C021_07250335_C231.braw"),
        ],
    )
    html = render_html(idx)

    assert html.count('class="item"') == 2
    assert '<span class="nome">C230</span>' in html
    assert '<span class="nome">C231</span>' in html
    # o nome inteiro continua acessivel
    assert 'title="C021_07250322_C230.braw"' in html


def test_detalhe_comeca_escondido_e_ligado_ao_item_da_lista():
    """So um clipe por vez na tela; o JS revela o selecionado."""
    idx = DecupagemIndex(
        root=Path("S:/cap"), created_at="2026-08-12", clips=[entry([(0.0, 2.0, "oi")])]
    )
    html = render_html(idx)

    assert 'id="clip-0" role="tabpanel" aria-labelledby="item-0" hidden' in html
    assert 'id="item-0" aria-controls="clip-0"' in html


def test_miniatura_vira_botao_para_ampliar():
    clip = entry([(0.0, 2.0, "oi")])
    clip.thumbnails = ["miniaturas/x_001.jpg"]
    idx = DecupagemIndex(root=Path("S:/cap"), created_at="2026-08-12", clips=[clip])
    html = render_html(idx)

    assert 'data-full="miniaturas/x_001.jpg"' in html
    assert 'class="lupa"' in html
    assert 'loading="lazy"' in html


def test_captacao_identifica_o_armazenamento_dos_apelidos():
    """Duas captacoes diferentes nao podem dividir os nomes salvos no navegador."""
    a = render_html(DecupagemIndex(root=Path("S:/dia_01"), created_at="x", clips=[]))
    b = render_html(DecupagemIndex(root=Path("S:/dia_02"), created_at="x", clips=[]))

    assert r'data-captacao="S:\dia_01"' in a
    assert r'data-captacao="S:\dia_02"' in b


def test_copiar_nomes_usa_a_ordem_do_indice_nao_a_de_aparicao():
    """O --nomes e posicional. all_speakers sai na ordem de APARICAO, que pode nao bater.

    Aqui o primeiro clipe comeca pelo "Locutor 2": a lista de aparicao seria
    ["Locutor 2", "Locutor 1"], e colar isso trocaria as duas pessoas na proxima indexacao.
    """
    idx = DecupagemIndex(
        root=Path("S:/cap"),
        created_at="2026-08-12",
        clips=[com_vozes((0, 2, "oi", "Locutor 2"), (2, 4, "ola", "Locutor 1"))],
        speaker_labels=["Locutor 1", "Locutor 2"],
    )
    assert idx.all_speakers == ["Locutor 2", "Locutor 1"]  # ordem de aparicao

    html = render_html(idx)
    assert 'data-locutores="[&quot;Locutor 1&quot;, &quot;Locutor 2&quot;]"' in html


def test_indice_antigo_sem_rotulos_ainda_renderiza():
    """Indice gerado antes do campo existir nao pode quebrar a pagina."""
    idx = DecupagemIndex(
        root=Path("S:/cap"),
        created_at="2026-08-12",
        clips=[com_vozes((0, 2, "oi", "Locutor 1"))],
    )
    assert idx.speaker_labels == []
    assert "data-locutores=" in render_html(idx)


def test_todo_svg_tem_tamanho_definido():
    """Bug real: <svg> com viewBox e SEM width/height no CSS vira 300x150px.

    E o padrao de elemento substituido do HTML. Quatro icones sairam gigantes na pagina
    (voltar, copiar nomes, fechar a lupa, cabecalho da fala) porque so alguns contextos
    tinham regra de tamanho. A regra base no seletor `svg` impede a reincidencia.
    """
    from braw_transcribe.report import _CSS

    assert "\nsvg { width:" in _CSS


def test_barras_smpte_estao_na_pagina():
    """Elemento-assinatura do visual. Sete faixas, na ordem da carta de barras."""
    html = render_html(index_with(entry([(0, 2, "oi")])))
    assert html.count("<i></i>") == 7
    assert 'class="barras"' in html


def test_nao_usa_fonte_generica_de_IA():
    r"""A skill frontend-design proibe Inter/Roboto/Arial — sao a marca do visual automatico.

    As escolhidas (Bahnschrift, Consolas) foram conferidas em C:\Windows\Fonts: precisam
    JA existir na maquina, porque a pagina abre offline e nao pode importar fonte.
    """
    import re

    from braw_transcribe.report import _CSS

    # So o que o navegador le: os comentarios CITAM essas fontes justamente para explicar
    # por que nao sao usadas, e apanhar isso seria falso positivo.
    regras = re.sub(r"/\*.*?\*/", "", _CSS, flags=re.DOTALL)

    for generica in ("Inter", "Roboto", "Arial", "Helvetica"):
        assert generica not in regras, f"fonte generica no CSS: {generica}"
    assert "Bahnschrift" in regras
    assert "@import" not in regras  # quebraria o funcionamento offline


# --- exclusao de clipes -----------------------------------------------------


def test_excluir_casa_por_pedaco_do_nome():
    """O usuario pensa nos clipes pelo numero final, nao pelo nome inteiro da camera."""
    from braw_transcribe.indexer import excluded

    alvo = Path("C021_07250542_C236.braw")
    assert excluded(alvo, ["C236"]) is True
    assert excluded(alvo, ["c236"]) is True          # sem caixa
    assert excluded(alvo, [" C236 "]) is True        # espaco sobrando
    assert excluded(alvo, ["C237"]) is False
    assert excluded(alvo, []) is False
    assert excluded(alvo, None) is False


def test_excluir_nao_pega_clipe_parecido():
    from braw_transcribe.indexer import excluded

    assert excluded(Path("C021_07250542_C23.braw"), ["C236"]) is False
    assert excluded(Path("C021_07250542_C2360.braw"), ["C236"]) is True  # prefixo casa mesmo

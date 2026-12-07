"""Folha de decupagem em HTML.

Uma pagina por captacao: miniaturas, metadados de producao, transcricao e timecode, com
busca e filtros que rodam no proprio navegador. Sem servidor, sem internet — abre com dois
cliques e funciona offline.

LAYOUT — lista + detalhe, nao cartoes empilhados. Medido na captacao real do usuario: 19
clipes somando 12.700 palavras. Empilhar tudo numa coluna so dava 315 KB de rolagem continua,
onde nada tem hierarquia e a miniatura nao cabe. Aqui a lista mostra a captacao inteira de
relance e o detalhe fica com a tela toda para imagem e texto.

As miniaturas sao referenciadas por caminho RELATIVO, nao embutidas em base64: uma captacao
de 200 clipes geraria um HTML de centenas de MB que o navegador nao aguenta abrir.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

from .excel import separation_is_reliable
from .indexer import ClipEntry, DecupagemIndex, timecode_at

# Duas skills orientaram este arquivo, e elas discordam num ponto:
#
# - ui-ux-pro-max deu a estrutura: densidade de dashboard, escuro, WCAG AA.
# - frontend-design (nativa) proibe justamente o resultado generico que a primeira
#   produz sozinha: "avoid generic fonts (Inter, Roboto, system fonts)", "create
#   atmosphere and depth rather than defaulting to solid colors", "commit to a bold
#   aesthetic direction".
#
# A primeira versao desta pagina caiu no dashboard escuro de sempre. A direcao agora e
# MESA DE CORTE, com Bahnschrift + Consolas, barras SMPTE, tally e grao — detalhado no
# comentario dentro do proprio CSS.
#
# RESTRICAO QUE VENCE AS DUAS: a pagina abre OFFLINE (meta G5). Nada de @import do Google
# Fonts. Por isso as fontes foram escolhidas entre as que ESTAO instaladas nesta maquina
# (verificado em C:\\Windows\\Fonts), nao entre as que seriam bonitas de baixar.
_CSS = """
/* ============================================================================
   DIRECAO: mesa de corte. Nao e um dashboard escuro generico — e para parecer
   EQUIPAMENTO, porque o usuario encara esta tela por horas decupando material.

   Tres decisoes carregam a identidade:
   1. Barras SMPTE no topo. Qualquer pessoa de video reconhece na hora.
   2. Vermelho de tally (o LED de REC) como UNICO acento forte, e ambar de
      display de deck para o timecode. Nada de gradiente roxo.
   3. Grao. O fundo tem textura de ruido em vez de cor chapada, que e o que
      denuncia interface feita no automatico.

   TIPOGRAFIA — Bahnschrift (a DIN da Microsoft: condensada, industrial, cara de
   etiqueta de equipamento) com Consolas para dado. Nenhuma das duas e Inter,
   Roboto ou Arial. As duas ja existem no Windows, entao a pagina continua
   abrindo OFFLINE, que e requisito do projeto (meta G5) e proibe @import.
   ========================================================================== */
:root {
  color-scheme: dark light;
  --preto: #09090B; --deck: #121216; --deck-2: #1A1A20; --linha: #2A2A33;
  --texto: #F4F4F6; --apagado: #9C9CAC;
  --tally: #FF2D2D;     /* LED de REC */
  --ambar: #FFB020;     /* display de timecode */
  --ok: #3DD68C; --alerta: #FFB020; --erro: #FF5A5A;
  --gap: 8px; --pad: 16px; --raio: 3px;   /* canto quase reto: equipamento, nao app */
  --lista-w: 268px;
  --display: "Bahnschrift", "DIN Alternate", "Segoe UI Semibold", system-ui, sans-serif;
  --mono: "Consolas", "Cascadia Mono", ui-monospace, monospace;
  --grao: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='140' height='140'%3E%3Cfilter id='g'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='140' height='140' filter='url(%23g)' opacity='.055'/%3E%3C/svg%3E");
}
@media (prefers-color-scheme: light) {
  :root {
    /* Modo claro = folha de decupagem em papel, nao o escuro invertido.
       Papel levemente quente, o mesmo vermelho e ambar por cima. */
    --preto: #E8E6E1; --deck: #F7F6F3; --deck-2: #EDEBE6; --linha: #C9C5BC;
    --texto: #16161A; --apagado: #4A4A55;
    --tally: #D11414; --ambar: #8A5A00;
  }
}

* { box-sizing: border-box; }
body {
  margin: 0; background: var(--preto); color: var(--texto);
  font: 14px/1.55 var(--display);
  -webkit-text-size-adjust: 100%;
}
/* O grao fica numa camada propria para nao entrar no fluxo nem capturar clique. */
body::before {
  content: ""; position: fixed; inset: 0; z-index: 0; pointer-events: none;
  background-image: var(--grao); mix-blend-mode: overlay;
}
body > * { position: relative; z-index: 1; }

/* ICONE — regra base OBRIGATORIA. Um <svg> com viewBox e sem width/height no CSS
   renderiza no padrao de elemento substituido: 300x150px. Foi exatamente o que
   aconteceu com os icones de voltar, copiar e fechar. Isto impede que reincida. */
svg { width: 15px; height: 15px; flex: 0 0 auto; display: inline-block; vertical-align: -.18em; }

.pular {
  position: absolute; left: -9999px; top: 0; z-index: 60;
  background: var(--tally); color: #fff; padding: 10px 16px; border-radius: var(--raio);
}
.pular:focus { left: 12px; top: 12px; }
:focus-visible { outline: 2px solid var(--ambar); outline-offset: 2px; }
button, select, input { font: inherit; }

/* ---------- barras SMPTE: a assinatura da pagina ---------- */
.barras {
  height: 4px; display: grid; grid-template-columns: repeat(7, 1fr);
  position: sticky; top: 0; z-index: 40;
}
.barras i { display: block; }
.barras i:nth-child(1) { background: #C0C0C0; }
.barras i:nth-child(2) { background: #C0C020; }
.barras i:nth-child(3) { background: #20C0C0; }
.barras i:nth-child(4) { background: #20C020; }
.barras i:nth-child(5) { background: #C020C0; }
.barras i:nth-child(6) { background: #C02020; }
.barras i:nth-child(7) { background: #2020C0; }

/* ---------- topo ---------- */
.topo {
  position: sticky; top: 4px; z-index: 30;
  display: flex; flex-wrap: wrap; gap: var(--gap) 20px; align-items: center;
  padding: 12px var(--margem, 16px);
  background: var(--deck); border-bottom: 1px solid var(--linha);
}
.marca { display: flex; align-items: center; gap: 11px; margin-right: auto; }
.marca svg { width: 32px; height: 32px; color: var(--texto); }
.marca h1 {
  margin: 0; font-size: 19px; font-weight: 600; line-height: 1;
  text-transform: uppercase; letter-spacing: .1em;
  font-stretch: 87.5%;   /* Bahnschrift e variavel: condensa de verdade */
}
.marca h1 em {
  font-style: normal; color: var(--apagado); font-weight: 400;
  letter-spacing: .06em; font-size: 12px; display: block; margin-top: 3px;
}
.marca .job {
  font-family: var(--mono); font-size: 11px; color: var(--ambar);
  letter-spacing: .1em; text-transform: uppercase;
  padding: 3px 8px; border: 1px solid var(--linha); border-radius: var(--raio);
  background: var(--deck-2);
}
.resumo { display: flex; gap: 18px; flex-wrap: wrap; align-items: baseline; }
.resumo span {
  font-size: 10px; text-transform: uppercase; letter-spacing: .12em;
  color: var(--apagado); display: flex; flex-direction: column; gap: 1px;
}
.resumo b {
  font-family: var(--mono); font-size: 15px; font-weight: 700; color: var(--texto);
  letter-spacing: 0; font-variant-numeric: tabular-nums;
}

/* ---------- ferramentas ---------- */
.ferramentas {
  position: sticky; top: 64px; z-index: 25;
  display: flex; flex-wrap: wrap; gap: var(--gap); align-items: center;
  padding: 9px var(--margem, 16px);
  background: var(--preto); border-bottom: 1px solid var(--linha);
}
.busca { position: relative; flex: 1 1 230px; display: flex; align-items: center; }
.busca svg { position: absolute; left: 11px; color: var(--apagado); pointer-events: none; }
input[type=search] {
  width: 100%; min-height: 38px; padding: 8px 12px 8px 34px; border-radius: var(--raio);
  border: 1px solid var(--linha); background: var(--deck); color: var(--texto);
  font-size: 14px; font-family: var(--display);
}
input[type=search]::placeholder { color: var(--apagado); }
input[type=search]:focus { border-color: var(--ambar); }
label.chk {
  display: inline-flex; gap: 8px; align-items: center; min-height: 38px; padding: 0 11px;
  color: var(--apagado); cursor: pointer; white-space: nowrap;
  font-size: 11px; text-transform: uppercase; letter-spacing: .07em;
  border: 1px solid transparent; border-radius: var(--raio);
}
label.chk:hover { color: var(--texto); }
label.chk input { width: 15px; height: 15px; cursor: pointer; accent-color: var(--tally); }
/* SEM transicao de background: o estado base carrega token de tema. Ver o aviso em .item. */
select#speaker, .btn {
  min-height: 38px; color: var(--texto); background: var(--deck);
  border: 1px solid var(--linha); border-radius: var(--raio); padding: 0 11px;
  cursor: pointer; font-size: 11px; text-transform: uppercase; letter-spacing: .07em;
  display: inline-flex; align-items: center; gap: 7px;
}
select#speaker:hover, .btn:hover { border-color: var(--ambar); }
#count {
  color: var(--apagado); font-size: 11px; font-family: var(--mono); margin-left: auto;
  letter-spacing: .06em; font-variant-numeric: tabular-nums;
}

/* ---------- lista + detalhe ---------- */
.painel {
  display: grid; grid-template-columns: var(--lista-w) minmax(0, 1fr);
  gap: 10px; padding: 10px var(--margem, 16px) 48px; align-items: start;
}
.lista {
  position: sticky; top: 116px;
  max-height: calc(100vh - 128px); overflow-y: auto;
  display: flex; flex-direction: column; scrollbar-width: thin;
  border: 1px solid var(--linha); background: var(--deck);
}
/* NAO transicionar propriedade que carrega token de tema — inclusive background-color
   quando o estado BASE ja e um token. Ao trocar o esquema do SO, a que tem transicao
   CONGELA no valor do tema anterior. Medido em 12/08/2026: contraste caiu a 1,12:1.
   Aqui o realce e feito com a barra de tally (::before) e com a borda, nao com fundo. */
.item {
  display: grid; grid-template-columns: 1fr auto; gap: 3px 10px; width: 100%;
  padding: 9px 12px 9px 14px; text-align: left; cursor: pointer; position: relative;
  background: transparent; border: 0; border-bottom: 1px solid var(--linha);
  color: var(--texto); font-family: var(--display);
}
.item::before {
  content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px;
  background: transparent;
}
.item:hover::before { background: var(--linha); }
.item[aria-current="true"]::before { background: var(--tally); }
.item[aria-current="true"] .nome { color: var(--tally); }
.item .nome {
  font-family: var(--mono); font-size: 13px; font-weight: 700; letter-spacing: .04em;
}
.item .dur {
  font-family: var(--mono); font-size: 12px; color: var(--apagado);
  font-variant-numeric: tabular-nums;
}
.item .sub {
  grid-column: 1 / -1; font-size: 10px; color: var(--apagado);
  text-transform: uppercase; letter-spacing: .08em;
}
.item.hidden { display: none; }

.palco { min-width: 0; }
.clip { background: var(--deck); border: 1px solid var(--linha); }
.clip[hidden] { display: none; }
.clip-head {
  display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
  padding: 13px var(--pad); border-bottom: 1px solid var(--linha);
  background: var(--deck-2);
}
.clip-name {
  font-family: var(--mono); font-size: 14px; font-weight: 700; letter-spacing: .03em;
  word-break: break-all; margin-right: auto;
}
.voltar { display: none; }
.badge {
  display: inline-flex; align-items: center; gap: 5px;
  font-size: 10px; text-transform: uppercase; letter-spacing: .09em;
  padding: 4px 9px; border-radius: var(--raio); white-space: nowrap;
  background: var(--preto); color: var(--apagado); border: 1px solid var(--linha);
}
.badge.good { color: var(--ok); border-color: color-mix(in srgb, var(--ok) 45%, transparent); }
.badge.bad  { color: var(--erro); border-color: color-mix(in srgb, var(--erro) 45%, transparent); }
/* Timecode do clipe: e o dado mais consultado numa decupagem, entao ganha
   tratamento de display de deck — ambar, mono, tabular. */
.badge.tc {
  font-family: var(--mono); font-size: 13px; letter-spacing: .06em;
  color: var(--ambar); border-color: color-mix(in srgb, var(--ambar) 40%, transparent);
  font-variant-numeric: tabular-nums; padding: 3px 10px;
}

.thumbs {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
  gap: 10px; padding: var(--pad);
}
.thumbs figure { margin: 0; }
.thumbs button {
  display: block; width: 100%; padding: 0; border: 1px solid var(--linha);
  border-radius: var(--raio); overflow: hidden; cursor: pointer; background: #000;
  transition: border-color 160ms ease;
}
.thumbs button:hover { border-color: var(--tally); }
/* contain, nunca cover: material vertical existe (o .mp4 da captacao real e 9:16) e
   cortar para 16/9 esconderia quase todo o enquadramento — justamente o que a
   miniatura serve para mostrar. */
.thumbs img {
  display: block; width: 100%; height: auto; aspect-ratio: 16/9;
  object-fit: contain; background: #000;
}
.thumbs figcaption {
  font-family: var(--mono); font-size: 11px; color: var(--ambar);
  text-align: center; margin-top: 6px; letter-spacing: .05em;
  font-variant-numeric: tabular-nums;
}
.note {
  display: flex; align-items: center; gap: 8px;
  padding: var(--pad); color: var(--alerta); font-size: 12px;
}

.meta {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr));
  gap: 10px; padding: var(--pad); border-top: 1px solid var(--linha);
  background: var(--deck-2);
}
.meta span {
  display: flex; flex-direction: column; gap: 2px;
  font-size: 10px; text-transform: uppercase; letter-spacing: .1em; color: var(--apagado);
}
.meta b {
  color: var(--texto); font-weight: 600; font-size: 13px;
  text-transform: none; letter-spacing: 0; font-family: var(--mono);
}

.fala-topo {
  display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
  padding: 11px var(--pad); border-top: 1px solid var(--linha);
  color: var(--apagado); font-size: 10px;
  text-transform: uppercase; letter-spacing: .1em;
}
.lines { padding: 6px 0 var(--pad); }
.line {
  display: grid; grid-template-columns: auto auto minmax(0, 1fr); gap: 12px;
  align-items: baseline; padding: 5px var(--pad); border-left: 3px solid transparent;
  transition: background-color 140ms ease;   /* base transparente: seguro */
}
.line:hover { background: var(--deck-2); border-left-color: var(--linha); }
.line p { margin: 0; max-width: 76ch; font-size: 14px; line-height: 1.6; }
.line .tc {
  font-family: var(--mono); font-size: 11px; color: var(--ambar);
  background: none; border: 0; padding: 2px 3px; cursor: pointer;
  letter-spacing: .05em; font-variant-numeric: tabular-nums;
}
.line .tc:hover { text-decoration: underline; }
/* Quem fala. A COR fica so na barra lateral: em 10px o texto precisa de 4,5:1 e um
   rotulo colorido nao garante isso nos dois temas. Identidade e decorativa,
   legibilidade nao e. */
.who {
  font-size: 10px; font-weight: 700; letter-spacing: .1em; text-transform: uppercase;
  padding: 4px 9px; border-radius: var(--raio); white-space: nowrap; cursor: text;
  color: var(--texto); background: var(--preto); border: 1px solid var(--linha);
  border-left: 3px solid var(--apagado); text-align: left; min-width: 11ch;
}
.who:hover { border-color: var(--ambar); }
.who[data-sp="0"] { border-left-color: var(--tally); }
.who[data-sp="1"] { border-left-color: var(--ambar); }
.who[data-sp="2"] { border-left-color: #20C0C0; }
.who[data-sp="3"] { border-left-color: var(--ok); }
.who[data-sp="4"] { border-left-color: #C020C0; }
.line.hidden { display: none; }
.editando {
  font-family: var(--mono); font-size: 11px; text-transform: uppercase; letter-spacing: .06em;
  width: 14ch; padding: 4px 8px; border-radius: var(--raio);
  border: 1px solid var(--ambar); background: var(--preto); color: var(--texto);
}
mark { background: var(--tally); color: #fff; border-radius: 2px; padding: 0 2px; }
.vazio {
  padding: 64px 20px; text-align: center; color: var(--apagado);
  text-transform: uppercase; letter-spacing: .12em; font-size: 12px;
}

/* ---------- ampliar quadro ---------- */
.lupa {
  position: fixed; inset: 0; z-index: 50; display: none;
  align-items: center; justify-content: center; flex-direction: column; gap: 12px;
  padding: 28px; background: rgba(5,5,7,.94);
}
.lupa[open] { display: flex; }
.lupa img { max-width: min(100%, 1500px); max-height: 80vh; border: 1px solid var(--linha); }
.lupa figcaption {
  color: var(--ambar); font-family: var(--mono); font-size: 13px; letter-spacing: .07em;
}
.lupa .fechar {
  position: absolute; top: 18px; right: 18px; min-height: 44px; min-width: 44px;
  display: inline-flex; align-items: center; justify-content: center;
  color: var(--texto); background: rgba(255,255,255,.1); border: 1px solid var(--linha);
  border-radius: var(--raio); cursor: pointer;
}
.lupa .fechar:hover { background: var(--tally); }

footer {
  padding: 18px var(--margem, 16px); border-top: 1px solid var(--linha);
  color: var(--apagado); font-size: 10px;
  text-transform: uppercase; letter-spacing: .1em; line-height: 1.9;
}

/* ---------- entrada ---------- */
/* Um unico momento coreografado na carga vale mais que microanimacao espalhada. */
@keyframes entra { from { opacity: 0; transform: translateY(-6px); } to { opacity: 1; transform: none; } }
.item { animation: entra 320ms both; animation-delay: calc(var(--i, 0) * 22ms); }

/* ---------- responsivo ---------- */
/* Abaixo de 900px nao cabem duas colunas. Vira navegacao: a lista ocupa a tela e o
   detalhe entra por cima com botao de voltar — padrao de app, nao coluna espremida. */
@media (max-width: 899px) {
  body { font-size: 16px; }
  .painel { grid-template-columns: 1fr; }
  .lista { position: static; max-height: none; }
  .palco { display: none; }
  body.aberto .lista { display: none; }
  body.aberto .palco { display: block; }
  .voltar {
    display: inline-flex; align-items: center; gap: 7px; min-height: 44px; padding: 0 13px;
    background: var(--preto); color: var(--texto); border: 1px solid var(--linha);
    border-radius: var(--raio); cursor: pointer;
    font-size: 11px; text-transform: uppercase; letter-spacing: .08em;
  }
  .item { min-height: 58px; }
  .ferramentas { top: 96px; }
}
@media (min-width: 900px)  { :root { --margem: 22px; } }
@media (min-width: 1500px) {
  :root { --margem: 32px; --lista-w: 300px; }
  .topo, .ferramentas, .painel, footer { max-width: 1680px; margin-inline: auto; }
}
/* Alvo de toque de 44px so onde ha dedo. No mouse o timecode de 17px e preciso o
   bastante, e ampliar todos deixaria a transcricao absurdamente alta. */
@media (pointer: coarse) {
  .line .tc, .who { min-height: 44px; display: inline-flex; align-items: center; }
  label.chk, .btn, select#speaker { min-height: 44px; }
}
@media (prefers-reduced-motion: reduce) {
  * { transition-duration: .01ms !important; animation: none !important; }
}
"""

# Icones Lucide (viewBox 24x24, stroke). A skill proibe emoji como icone.
_ICON = {
    "search": '<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    "image-off": '<path d="M10.41 10.41a2 2 0 1 1-2.83-2.83"/><path d="m14 14-1.5-1.5"/><path d="M2 2l20 20"/><path d="M21 15V5a2 2 0 0 0-2-2H9"/><path d="M3.59 3.59A2 2 0 0 0 3 5v14a2 2 0 0 0 2 2h14a2 2 0 0 0 1.41-.59"/>',
    "file-text": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v5h5"/><path d="M10 13h4M10 17h4M8 9h1"/>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "arrow-left": '<path d="m12 19-7-7 7-7"/><path d="M19 12H5"/>',
    "copy": '<rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
}


def _icon(name: str, cls: str = "") -> str:
    body = _ICON.get(name, "")
    attr = f' class="{cls}"' if cls else ""
    return (
        f'<svg{attr} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{body}</svg>'
    )


def _logo() -> str:
    """Simbolo da marca: claquete com uma onda de audio no corpo.

    A claquete diz "set de filmagem" antes de qualquer texto, e a onda diz que o que esta
    ferramenta le e o SOM. As duas coisas que o programa faz, num desenho so.

    Desenhado a mao em SVG, nao e imagem externa: a pagina tem de continuar sendo UM arquivo
    que abre offline. Herda a cor do CSS, entao acompanha o tema.
    """
    return (
        '<svg viewBox="0 0 32 32" fill="none" aria-hidden="true">'
        # corpo da claquete
        '<rect x="2" y="11" width="28" height="18" rx="1.5" stroke="currentColor" '
        'stroke-width="2"/>'
        # a tabuinha de cima, inclinada, com os dentes
        '<path d="M2.6 9.6 29.2 5.1l.8 4.6L3.4 14.2z" fill="currentColor"/>'
        '<g stroke="#09090B" stroke-width="1.6">'
        '<path d="m9.6 8.6 1.9 4.3M16.4 7.4l1.9 4.3M23.2 6.3l1.9 4.3"/></g>'
        # onda de audio dentro do corpo
        '<g stroke="currentColor" stroke-width="2" stroke-linecap="round">'
        '<path d="M8 19.5v2M12 17v7M16 15.5v10M20 18v5M24 20v1.5"/></g>'
        "</svg>"
    )


_JS = """
const q = document.getElementById('q');
const onlyGood = document.getElementById('onlyGood');
const onlyText = document.getElementById('onlyText');
const speaker = document.getElementById('speaker');
const count = document.getElementById('count');
const clips = Array.from(document.querySelectorAll('.clip'));
const itens = Array.from(document.querySelectorAll('.item'));
const CHAVE = 'braw-nomes:' + document.body.dataset.captacao;

/* ---------- nomes de locutor ----------
   data-speaker guarda o nome ORIGINAL e nunca muda: e a identidade usada pelo filtro. O
   apelido escolhido pelo usuario e so o texto exibido. Assim renomear no navegador nao pode
   quebrar a busca nem o seletor. */
let apelidos = {};
try { apelidos = JSON.parse(localStorage.getItem(CHAVE) || '{}'); } catch (e) { apelidos = {}; }

function rotulo(orig) { return apelidos[orig] || orig; }

function pintarNomes() {
  document.querySelectorAll('.who').forEach(w => { w.textContent = rotulo(w.dataset.orig); });
  if (speaker) {
    Array.from(speaker.options).forEach(o => {
      if (o.value) o.textContent = rotulo(o.value);
    });
  }
}

function renomear(botao) {
  const orig = botao.dataset.orig;
  const campo = document.createElement('input');
  campo.className = 'editando';
  campo.value = rotulo(orig);
  campo.setAttribute('aria-label', 'Novo nome para ' + orig);
  botao.replaceWith(campo);
  campo.focus();
  campo.select();

  let fechado = false;
  const fechar = (salvar) => {
    if (fechado) return;
    fechado = true;
    if (salvar) {
      const novo = campo.value.trim();
      if (novo && novo !== orig) apelidos[orig] = novo; else delete apelidos[orig];
      try { localStorage.setItem(CHAVE, JSON.stringify(apelidos)); } catch (e) {}
    }
    campo.replaceWith(botao);
    pintarNomes();
    if (salvar) document.querySelectorAll('.who[data-orig="' + orig + '"]').forEach(w => {
      w.textContent = rotulo(orig);
    });
    botao.focus();
  };
  campo.addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); fechar(true); }
    if (e.key === 'Escape') { e.preventDefault(); fechar(false); }
  });
  campo.addEventListener('blur', () => fechar(true));
}

document.addEventListener('click', e => {
  const w = e.target.closest('.who');
  if (w) renomear(w);
});

const btnNomes = document.getElementById('copiarNomes');
if (btnNomes) {
  btnNomes.addEventListener('click', () => {
    const ordem = JSON.parse(document.body.dataset.locutores || '[]');
    const texto = '--nomes "' + ordem.map(rotulo).join(',') + '"';
    navigator.clipboard?.writeText(texto);
    const antes = btnNomes.textContent;
    btnNomes.textContent = 'copiado';
    setTimeout(() => { btnNomes.textContent = antes; }, 1200);
  });
}

/* ---------- selecao ---------- */
function selecionar(idx, foco) {
  clips.forEach((c, i) => { c.hidden = i !== idx; });
  itens.forEach((it, i) => it.setAttribute('aria-current', String(i === idx)));
  document.body.classList.add('aberto');
  if (foco) itens[idx]?.focus();
  document.querySelector('.palco').scrollIntoView({ block: 'nearest' });
}

itens.forEach((it, i) => {
  it.addEventListener('click', () => selecionar(i));
  it.addEventListener('keydown', e => {
    const visiveis = itens.filter(x => !x.classList.contains('hidden'));
    const pos = visiveis.indexOf(it);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const alvo = visiveis[pos + (e.key === 'ArrowDown' ? 1 : -1)];
      if (alvo) { alvo.focus(); selecionar(itens.indexOf(alvo), false); }
    }
  });
});
document.querySelectorAll('.voltar').forEach(b => {
  b.addEventListener('click', () => document.body.classList.remove('aberto'));
});

/* ---------- busca e filtros ---------- */
function limparMarcas(el) {
  el.querySelectorAll('mark').forEach(m => m.replaceWith(document.createTextNode(m.textContent)));
  el.normalize();
}

function destacar(el, agulha) {
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  const alvos = [];
  while (walker.nextNode()) {
    const no = walker.currentNode;
    if (no.parentElement.closest('.who')) continue;
    if (no.nodeValue.toLowerCase().includes(agulha)) alvos.push(no);
  }
  alvos.forEach(no => {
    const frag = document.createDocumentFragment();
    let resto = no.nodeValue, i;
    while ((i = resto.toLowerCase().indexOf(agulha)) !== -1) {
      frag.appendChild(document.createTextNode(resto.slice(0, i)));
      const m = document.createElement('mark');
      m.textContent = resto.slice(i, i + agulha.length);
      frag.appendChild(m);
      resto = resto.slice(i + agulha.length);
    }
    frag.appendChild(document.createTextNode(resto));
    no.parentNode.replaceChild(frag, no);
  });
}

function aplicar() {
  const agulha = q.value.trim().toLowerCase();
  const quem = speaker ? speaker.value : '';
  let visiveis = 0, primeiro = -1;

  clips.forEach((clip, i) => {
    const corpo = clip.querySelector('.lines');
    if (corpo) limparMarcas(corpo);

    /* O filtro de voz esconde as LINHAS das outras pessoas e roda ANTES da busca, porque a
       busca so pode enxergar o que sobrou visivel. */
    const linhas = clip.querySelectorAll('.line');
    let comVoz = 0, textoVisivel = '';
    linhas.forEach(l => {
      const ok = !quem || l.dataset.speaker === quem;
      l.classList.toggle('hidden', !ok);
      if (ok) { comVoz++; if (agulha) textoVisivel += ' ' + (l.querySelector('p')?.textContent || '').toLowerCase(); }
    });

    let mostrar = true;
    if (onlyGood.checked && clip.dataset.good !== 'true') mostrar = false;
    if (onlyText.checked && clip.dataset.hastext !== 'true') mostrar = false;
    if (quem && linhas.length && comVoz === 0) mostrar = false;
    if (mostrar && agulha) {
      const palheiro = quem ? clip.dataset.meta + textoVisivel : clip.dataset.search;
      mostrar = palheiro.includes(agulha);
      if (mostrar && corpo) destacar(corpo, agulha);
    }
    itens[i].classList.toggle('hidden', !mostrar);
    if (mostrar) { visiveis++; if (primeiro < 0) primeiro = i; }
  });

  count.textContent = visiveis + ' de ' + clips.length + ' clipes';
  const atual = clips.findIndex(c => !c.hidden);
  if (primeiro >= 0 && (atual < 0 || itens[atual].classList.contains('hidden'))) {
    clips.forEach((c, i) => { c.hidden = i !== primeiro; });
    itens.forEach((it, i) => it.setAttribute('aria-current', String(i === primeiro)));
  }
}

q.addEventListener('input', aplicar);
onlyGood.addEventListener('change', aplicar);
onlyText.addEventListener('change', aplicar);
speaker?.addEventListener('change', aplicar);

/* ---------- ampliar miniatura ---------- */
const lupa = document.getElementById('lupa');
const lupaImg = lupa.querySelector('img');
const lupaTxt = lupa.querySelector('figcaption');
let voltarFoco = null;

document.addEventListener('click', e => {
  const b = e.target.closest('.thumbs button');
  if (!b) return;
  voltarFoco = b;
  lupaImg.src = b.dataset.full;
  lupaImg.alt = b.dataset.legenda;
  lupaTxt.textContent = b.dataset.legenda;
  lupa.setAttribute('open', '');
  lupa.querySelector('.fechar').focus();
});
function fecharLupa() {
  lupa.removeAttribute('open');
  lupaImg.removeAttribute('src');
  voltarFoco?.focus();
}
lupa.addEventListener('click', e => {
  if (e.target === lupa || e.target.closest('.fechar')) fecharLupa();
});

/* ---------- teclado ---------- */
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') {
    if (lupa.hasAttribute('open')) { fecharLupa(); return; }
    if (document.activeElement === q && q.value) { q.value = ''; aplicar(); }
    return;
  }
  const digitando = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
  if (e.key === '/' && !digitando) { e.preventDefault(); q.focus(); }
});

document.addEventListener('click', e => {
  const b = e.target.closest('.tc');
  if (!b) return;
  const tc = b.dataset.tc;
  navigator.clipboard?.writeText(tc);
  b.textContent = 'copiado';
  setTimeout(() => { b.textContent = tc; }, 900);
});

pintarNomes();
aplicar();
if (window.matchMedia('(min-width: 900px)').matches) selecionar(0, false);
"""


def _rotulo_curto(clip: ClipEntry) -> str:
    """Nome enxuto para a lista.

    C021_07250322_C230.braw vira C230: o prefixo e igual em toda a captacao e so gasta
    largura numa coluna estreita. O nome inteiro continua no detalhe e no title.
    """
    stem = Path(clip.metadata.filename).stem
    partes = stem.split("_")
    if len(partes) >= 3 and len(partes[-1]) <= 8:
        return partes[-1]
    return stem[:18]


def _clip_badges(clip: ClipEntry, good_take_in_use: bool) -> str:
    m = clip.metadata
    out: list[str] = []
    # Sem nenhum take marcado como bom, o campo nao esta em uso e o false e so o padrao
    # da camera — nao ha o que sinalizar.
    if good_take_in_use:
        if m.good_take is True:
            out.append(f'<span class="badge good">{_icon("check")}take bom</span>')
        elif m.good_take is False:
            out.append(f'<span class="badge bad">{_icon("x")}descartado</span>')
    if m.scene:
        out.append(f'<span class="badge">cena {escape(m.scene)}</span>')
    if m.take:
        out.append(f'<span class="badge">take {escape(m.take)}</span>')
    if m.timecode:
        out.append(f'<span class="badge tc">{_icon("clock")}{escape(m.timecode)}</span>')
    out.append(f'<span class="badge">{escape(m.duration_str)}</span>')
    return "".join(out)


def _clip_meta(clip: ClipEntry) -> str:
    m = clip.metadata
    pairs: list[tuple[str, str]] = [
        ("Resolução", f"{m.resolution}{f' · {m.fps:g}p' if m.fps else ''}"),
        ("Tamanho", f"{m.size_gb:.2f} GB"),
    ]
    if m.compression:
        pairs.append(("Compressão", m.compression))
    if m.lens:
        pairs.append(("Lente", m.lens))
    if m.camera_number or m.camera_type:
        pairs.append(("Câmera", f"{m.camera_number or ''} {m.camera_type}".strip()))
    if m.environment or m.day_night:
        pairs.append(("Ambiente", " · ".join(x for x in (m.environment, m.day_night) if x)))
    if m.iso_hint:
        pairs.append(("Ganho", m.iso_hint))
    if m.reel:
        pairs.append(("Rolo", m.reel))
    if m.date_recorded:
        pairs.append(("Data", m.date_recorded))
    if not m.has_audio:
        pairs.append(("Áudio", "sem trilha"))
    return "".join(f"<span>{escape(k)}: <b>{escape(str(v))}</b></span>" for k, v in pairs)


def _clip_thumbs(clip: ClipEntry) -> str:
    if not clip.thumbnails:
        note = clip.thumbnail_note or "sem miniaturas"
        return f'<p class="note">{_icon("image-off")}{escape(note)}</p>'
    nome = clip.metadata.filename
    figuras: list[str] = []
    for img, sec in zip(clip.thumbnails, clip.thumbnail_seconds(), strict=False):
        tc = timecode_at(clip.metadata, sec)
        legenda = f"{nome} · {tc}"
        src = escape(img, quote=True)
        figuras.append(
            f"<figure><button type='button' data-full=\"{src}\" "
            f'data-legenda="{escape(legenda, quote=True)}" '
            f'aria-label="Ampliar quadro em {escape(tc, quote=True)}">'
            f'<img src="{src}" alt="Quadro de {escape(nome)} em {escape(tc)}" loading="lazy">'
            f"</button><figcaption>{escape(tc)}</figcaption></figure>"
        )
    return f'<div class="thumbs">{"".join(figuras)}</div>'


def _clip_transcript(clip: ClipEntry, ordem: dict[str, int] | None = None) -> str:
    if not clip.segments:
        note = clip.transcript_note or clip.diarization_note or "sem transcrição"
        return f'<p class="note">{_icon("file-text")}{escape(note)}</p>'
    ordem = ordem or {}
    linhas: list[str] = []
    for s in clip.segments:
        tc = escape(timecode_at(clip.metadata, s.start))
        if s.speaker:
            idx = ordem.get(s.speaker, 0)
            quem = (
                f'<button type="button" class="who" data-sp="{idx}" '
                f'data-orig="{escape(s.speaker, quote=True)}" '
                f'title="Clique para renomear">{escape(s.speaker)}</button>'
            )
            attr = f' data-speaker="{escape(s.speaker, quote=True)}"'
        else:
            quem, attr = "<span></span>", ""
        linhas.append(
            f'<div class="line"{attr}>'
            f'<button type="button" class="tc" data-tc="{tc}" '
            f'aria-label="Copiar timecode {tc}" title="Clique para copiar">{tc}</button>'
            f"{quem}<p>{escape(s.text)}</p></div>"
        )

    palavras = len(clip.text.split())
    vozes = clip.speakers
    resumo = f"{len(clip.segments)} trechos · {palavras} palavras"
    if vozes:
        resumo += f" · {len(vozes)} " + ("voz" if len(vozes) == 1 else "vozes")
    dica = (
        f'<span>{_icon("users")} clique no nome para renomear</span>'
        if vozes
        else "<span></span>"
    )
    # Avisar quando a separacao de vozes nao merece confianca. Silenciar seria pior: o
    # usuario acharia que o rotulo esta certo e so descobriria o erro na planilha.
    aviso = ""
    if vozes and not separation_is_reliable(clip):
        aviso = (
            f'<p class="note">{_icon("users")}'
            "Separação de vozes duvidosa neste clipe — quase toda a fala caiu numa voz só. "
            "Confira quem fala o quê antes de usar."
            "</p>"
        )
    return (
        f'<div class="fala-topo"><span>{_icon("file-text")}{escape(resumo)}</span>{dica}</div>'
        f'{aviso}<div class="lines">{"".join(linhas)}</div>'
    )


def _texto_busca(clip: ClipEntry, com_fala: bool) -> str:
    m = clip.metadata
    campos = [
        m.filename,
        m.clip_number,
        m.scene,
        m.take,
        m.lens,
        m.camera_type,
        m.camera_number,
        m.environment,
        m.day_night,
        m.reel,
        m.compression,
    ]
    if com_fala:
        campos.append(clip.text)
    return " ".join(x for x in campos if x).lower()


def _item_html(clip: ClipEntry, i: int) -> str:
    """Linha da lista lateral."""
    m = clip.metadata
    marcas: list[str] = [f"{len(clip.segments)} trechos"]
    if clip.speakers:
        n = len(clip.speakers)
        marcas.append(f"{n} " + ("voz" if n == 1 else "vozes"))
    if clip.thumbnails:
        marcas.append(f"{len(clip.thumbnails)} quadros")
    return (
        f'<button type="button" class="item" role="tab" id="item-{i}" '
        f'aria-controls="clip-{i}" aria-current="false" style="--i:{min(i, 24)}" '
        f'title="{escape(m.filename, quote=True)}">'
        f'<span class="nome">{escape(_rotulo_curto(clip))}</span>'
        f'<span class="dur">{escape(m.duration_str)}</span>'
        f'<span class="sub">{escape(" · ".join(marcas))}</span>'
        "</button>"
    )


def _clip_html(clip: ClipEntry, i: int, good_in_use: bool, ordem: dict[str, int]) -> str:
    m = clip.metadata
    return (
        f'<article class="clip" id="clip-{i}" role="tabpanel" aria-labelledby="item-{i}" hidden '
        f'data-good="{str(m.good_take is True).lower()}" '
        f'data-hastext="{str(clip.has_transcript).lower()}" '
        # data-meta e a busca SEM o texto falado: com o filtro de voz ligado, procurar uma
        # palavra dita pela voz escondida traria o clipe sem nenhuma linha para mostrar.
        f'data-meta="{escape(_texto_busca(clip, False), quote=True)}" '
        f'data-search="{escape(_texto_busca(clip, True), quote=True)}">'
        f'<div class="clip-head">'
        f'<button type="button" class="voltar">{_icon("arrow-left")}clipes</button>'
        f'<span class="clip-name">{escape(m.filename)}</span>'
        f"{_clip_badges(clip, good_in_use)}</div>"
        f"{_clip_thumbs(clip)}"
        f'<div class="meta">{_clip_meta(clip)}</div>'
        f"{_clip_transcript(clip, ordem)}"
        "</article>"
    )


def render_html(index: DecupagemIndex, title: str | None = None) -> str:
    import json

    s = index.summary
    producoes = {c.metadata.production for c in index.clips if c.metadata.production}
    captacao = title or (" · ".join(sorted(producoes)) if producoes else index.root.name)
    com_texto = sum(1 for c in index.clips if c.has_transcript)
    com_imagem = sum(1 for c in index.clips if c.thumbnails)
    good_in_use = index.good_take_in_use
    vozes = index.all_speakers
    ordem = {nome: i for i, nome in enumerate(vozes)}

    # Rotulo em cima, numero embaixo — leitura de painel de equipamento.
    resumo = [
        f"<span>clipes<b>{s.total_clips}</b></span>",
        f"<span>duração<b>{escape(s.duration_str)}</b></span>",
        f"<span>volume<b>{s.total_gb:.1f} GB</b></span>",
        f"<span>transcrição<b>{com_texto}/{s.total_clips}</b></span>",
        f"<span>imagem<b>{com_imagem}/{s.total_clips}</b></span>",
    ]
    if good_in_use:
        resumo.insert(3, f"<span>takes bons<b>{s.good_takes}</b></span>")
    if vozes:
        resumo.append(f"<span>vozes<b>{len(vozes)}</b></span>")

    itens = "".join(_item_html(c, i) for i, c in enumerate(index.clips))
    detalhes = "".join(_clip_html(c, i, good_in_use, ordem) for i, c in enumerate(index.clips))
    if not index.clips:
        itens = ""
        detalhes = '<div class="vazio">Nenhum clipe encontrado nesta pasta.</div>'

    # Os controles ficam SEMPRE no DOM, escondidos quando nao se aplicam: o JS os consulta
    # sem condicional, e um null aqui derrubaria o filtro inteiro.
    filtro_good = (
        '<label class="chk" for="onlyGood">'
        '<input type="checkbox" id="onlyGood"> só takes bons</label>'
        if good_in_use
        else '<input type="checkbox" id="onlyGood" hidden aria-hidden="true" tabindex="-1">'
    )
    if vozes:
        # As aspas em volta do value sao obrigatorias: o rotulo padrao e "Locutor 1", com
        # espaco. Sem elas o navegador le value="Locutor" e o filtro nunca casa.
        opcoes = "".join(
            f'<option value="{escape(v, quote=True)}">{escape(v)}</option>' for v in vozes
        )
        filtro_voz = (
            '<label class="pular" for="speaker">Filtrar por quem fala</label>'
            f'<select id="speaker"><option value="">todas as vozes</option>{opcoes}</select>'
            f'<button type="button" class="btn" id="copiarNomes" '
            f'title="Copia os nomes no formato do --nomes, para a próxima indexação">'
            f'{_icon("copy")} copiar nomes</button>'
        )
    else:
        filtro_voz = '<select id="speaker" hidden aria-hidden="true" tabindex="-1"></select>'

    captacao_id = escape(str(index.root), quote=True)
    # ORDEM DO INDICE, nao de aparicao: o --nomes e posicional, e mandar a ordem errada faria
    # o usuario colar um comando que troca as pessoas de lugar. Sem os rotulos gravados
    # (indice antigo), cai na ordem de aparicao, que e o melhor palpite disponivel.
    ordem_nomes = index.speaker_labels or vozes
    lista_vozes = escape(json.dumps(ordem_nomes, ensure_ascii=False), quote=True)

    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Decupagem — {escape(captacao)}</title>
<style>{_CSS}</style>
</head>
<body data-captacao="{captacao_id}" data-locutores="{lista_vozes}">
<a class="pular" href="#lista">Pular para a lista de clipes</a>
<div class="barras" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>
<header class="topo">
  <div class="marca">
    {_logo()}
    <div>
      <h1>braw transcribe<em>by michael soares</em></h1>
    </div>
    <span class="job">{escape(captacao)}</span>
  </div>
  <div class="resumo">{"".join(resumo)}</div>
</header>
<div class="ferramentas" role="search">
  <div class="busca">
    {_icon("search")}
    <label for="q" class="pular">Buscar na captação</label>
    <input type="search" id="q" autocomplete="off"
           placeholder="Buscar na transcrição, cena, take, lente...  (tecle / para focar)">
  </div>
  {filtro_good}
  <label class="chk" for="onlyText"><input type="checkbox" id="onlyText"> só com transcrição</label>
  {filtro_voz}
  <output id="count" for="q" aria-live="polite"></output>
</div>
<div class="painel">
  <nav class="lista" id="lista" role="tablist" aria-label="Clipes da captação">{itens}</nav>
  <main class="palco">{detalhes}</main>
</div>
<figure class="lupa" id="lupa" role="dialog" aria-modal="true" aria-label="Quadro ampliado">
  <button type="button" class="fechar" aria-label="Fechar">{_icon("x")}</button>
  <img alt="">
  <figcaption></figcaption>
</figure>
<footer>
  Gerado por braw-transcribe · clique num timecode para copiar · clique no nome de quem fala
  para renomear · miniaturas dependem de proxies (Blackmagic Proxy Generator)
</footer>
<script>{_JS}</script>
</body>
</html>
"""


def write_html(index: DecupagemIndex, path: Path, title: str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(index, title), encoding="utf-8")
    return path

"""Look and feel shared with the author's other dashboards (Freddie Mac vintage analysis):
cream background, purple accent, gold mono eyebrow, DM Sans / Inter / JetBrains Mono."""
from __future__ import annotations

import plotly.graph_objects as go

ACCENT, INK, MUTED, LINE, RED, AMBER = "#7a5c9e", "#2f2f2f", "#8a8a8a", "#e3dfd7", "#b8432f", "#b67e00"
COMPARE = "#b3ada3"
SEQ = ["#efe9df", "#e3d8ea", "#cbb5db", "#ab8bc8", "#8a67b0", "#65468e", "#3f2763"]

CSS = """
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700&family=Inter:wght@600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
  .stApp { background:#f7f5f0; }
  html, body, .stMarkdown, .stText, label, p, button, input { font-family:"DM Sans",-apple-system,"Segoe UI",sans-serif; color:#2f2f2f; }
  h1, h2, h3, h4 { font-family:Inter,"DM Sans",sans-serif !important; letter-spacing:-0.02em; color:#2f2f2f; }
  header[data-testid="stHeader"] { background:transparent; }
  [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] { display:none; }
  .block-container { padding-top:2.2rem; padding-bottom:1rem; max-width:1440px; }
  /* no grey-out while the engine reruns: the page stays still, values swap in place */
  [data-stale="true"], .stale-element, [data-testid="stElementContainer"][data-stale] { opacity:1 !important; transition:none !important; }
  .stTabs [data-baseweb="tab-list"] { gap:24px; border-bottom:0; }
  .stTabs [data-baseweb="tab-border"] { display:none; }
  .stTabs [role="tab"] { padding:4px 0 6px; }
  .stTabs [role="tab"] p { font-size:17px; font-weight:500; color:#9a9a9a; }
  .stTabs [aria-selected="true"] p { color:#2f2f2f; }
  .stTabs [data-baseweb="tab-highlight"] { background:#2f2f2f; height:2px; }
  [data-testid="stBaseButton-segmented_control"], [data-testid="stBaseButton-segmented_controlActive"] {
      border-radius:999px !important; border:1px solid #d6d1c8 !important; margin-right:6px; background:#fbfaf7; padding:2px 14px; }
  [data-testid="stButtonGroup"] > div { gap:0; }
  /* newer Streamlit: segmented-control buttons carry data-variant and aria-checked */
  [data-testid="stButtonGroup"] [role="radiogroup"] { gap:6px; }
  [data-testid="stButtonGroup"] button[data-variant="segmented_control"] { border-radius:999px !important;
      border:1px solid #d6d1c8 !important; background:#fbfaf7 !important; padding:2px 16px; margin:0 !important; }
  [data-testid="stButtonGroup"] button[data-variant="segmented_control"][aria-checked="true"] {
      background:#2f2f2f !important; border-color:#2f2f2f !important; }
  [data-testid="stButtonGroup"] button[data-variant="segmented_control"][aria-checked="true"] p { color:#fff !important; }
  [data-testid="stBaseButton-segmented_controlActive"] { background:#2f2f2f !important; border-color:#2f2f2f !important; }
  [data-testid="stBaseButton-segmented_controlActive"] p { color:#fff !important; }
  [data-baseweb="select"] > div { background:transparent; border-color:#d6d1c8; border-radius:999px; }
  [data-testid="stPopover"] button, .stButton button { border-radius:999px; border:1px solid #d6d1c8; background:#fbfaf7; }
  [data-testid="stPlotlyChart"] { background:transparent; }
  .eyebrow { font-family:"JetBrains Mono",ui-monospace,Consolas,monospace; color:#96762d; font-size:12px; letter-spacing:.18em;
      text-transform:uppercase; margin:0 0 2px; }
  .vs-label { font-size:13px; color:#8a8a8a; text-align:right; }
  .vs-label p, [data-testid="stColumn"] .vs-label { margin:0; }
  [data-testid="stCaptionContainer"] { color:#8a8a8a !important; }
  [data-testid="stMarkdownContainer"] h5 { font-size:14.5px; font-weight:600; margin:0; padding:0; }
  iframe { border:0 !important; }
  /* the synthetic-data mark under the eyebrow: a few quiet words, the detail on hover */
  .disclose-line, .disclose-line span { margin:0; font-size:12.5px !important; line-height:1.3; }
  .disclose { position:relative; color:#a09a90; cursor:help; }
  .disclose i { display:inline-flex; width:13px; height:13px; border-radius:50%; border:1px solid #c4beb3;
      font:600 9px/1 "DM Sans",sans-serif; font-style:normal; align-items:center; justify-content:center; vertical-align:1px;
      letter-spacing:0; text-transform:none; color:#a09a90; margin-left:2px; }
  .disclose:hover::after { content:attr(data-tip); position:absolute; left:0; top:22px; z-index:99; width:340px;
      background:#2f2f2f; color:#fff; border-radius:9px; padding:9px 12px; font:400 12.5px/1.45 "DM Sans",sans-serif;
      letter-spacing:0; text-transform:none; box-shadow:0 8px 24px rgba(0,0,0,.18); white-space:normal; }
</style>
"""


def as_at(iso: str) -> str:
    """'2026-11-30' -> '30 Nov 2026'."""
    y, m, d = str(iso)[:10].split("-")
    return f"{int(d)} {('Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec')[int(m) - 1]} {y}"


def quarter_label(period: str) -> str:
    """'2028Q1' -> 'Mar 2028': the quarter named by the month it ends in, as the ABS and RBA
    write it. Avoids 'Q1', which in Australia can mean Jul-Sep (the first quarter of the
    financial year)."""
    return f"{('Mar', 'Jun', 'Sep', 'Dec')[int(period[5]) - 1]} {period[:4]}"


def layout(fig: go.Figure, height: int = 250, fmt: str | None = None, **kw) -> go.Figure:
    """House chart style: no box, light grid, no legend (lines are labelled at their ends)."""
    fig.update_layout(
        height=height, margin=dict(l=6, r=90, t=8, b=6), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="DM Sans, sans-serif", size=12, color=INK), showlegend=False, hovermode="x unified",
        hoverlabel=dict(bgcolor=INK, font=dict(color="#fff", family="DM Sans")),
        xaxis=dict(showgrid=False, linecolor=LINE, tickfont=dict(color=MUTED)),
        yaxis=dict(gridcolor="#ebe8e2", zeroline=False, tickfont=dict(color=MUTED), tickformat=fmt), **kw)
    return fig


def lines(x, series, height: int = 250, fmt: str | None = None, hlines=()) -> go.Figure:
    """series: [(name, y, colour, dashed)]. Each line is labelled at its right end."""
    fig = go.Figure()
    for name, y, colour, dashed in series:
        y = list(y)
        fig.add_scatter(x=list(x), y=y, name=name, mode="lines",
                        line=dict(color=colour, width=2.2, dash="dash" if dashed else None),
                        hovertemplate=f"{name}: %{{y:{fmt or ''}}}<extra></extra>" if fmt else None)
        fig.add_annotation(x=list(x)[-1], y=y[-1], text=f"<b>{name}</b>", showarrow=False, xanchor="left", xshift=6,
                           font=dict(color=colour, size=12))
    for val, label, colour in hlines:
        fig.add_hline(y=val, line=dict(color=colour, width=1, dash="dot"), annotation_text=label,
                      annotation_font=dict(color=colour, size=11), annotation_position="bottom left")
    return layout(fig, height, fmt)

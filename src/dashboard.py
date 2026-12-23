"""Phase 6 dashboard (Streamlit): Home + ETF detail.

Run: uv run streamlit run src/dashboard.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.db import get_connection  # noqa: E402

VERDICT_ORDER = {"invest_now": 0, "invest_half": 1, "wait": 2, "not_enough_data": 3}
VERDICT_LABELS = {
    "invest_now": "Invest now",
    "invest_half": "Invest half",
    "wait": "Wait",
    "not_enough_data": "Not enough data",
}
VERDICT_COLORS = {
    "invest_now": "#16A34A",
    "invest_half": "#D97706",
    "wait": "#64748B",
    "not_enough_data": "#6B7280",
}
CURRENCY_SYMBOL = {"AUD": "A$", "USD": "$"}


def inject_css() -> None:
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600&display=swap');
        html, body, [class*="css"]  { font-family: 'Inter', system-ui, sans-serif; }
        .block-container { max-width: 1100px; padding-top: 1.5rem; }
        .etf-card {
            background: #FFFFFF; border-radius: 12px; padding: 20px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.06); border: 1px solid #ECEFF3;
            margin-bottom: 12px;
        }
        .verdict-pill {
            display: inline-block; padding: 4px 12px; border-radius: 999px;
            color: white; font-weight: 600; font-size: 13px;
        }
        .muted { color: #6B7280; font-size: 13px; }
        .big-price { font-size: 32px; font-weight: 600; color: #1F2937; font-variant-numeric: tabular-nums; }
        .label { color: #6B7280; font-size: 13px; margin-bottom: 2px; }
        .value { color: #1F2937; font-size: 16px; font-variant-numeric: tabular-nums; }
        .disclaimer { color: #6B7280; font-size: 13px; margin-top: 16px; }
        .stale-tag {
            display:inline-block; background:#FEF3C7; color:#92400E; padding:2px 8px;
            border-radius:999px; font-size:12px; margin-left:8px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def money(value: float | None, currency: str) -> str:
    if value is None:
        return "—"
    sym = CURRENCY_SYMBOL.get(currency, "$")
    return f"{sym}{value:,.2f}"


def pct_gap(price: float | None, target: float | None) -> str:
    if price is None or target is None or price == 0:
        return "—"
    gap = ((price - target) / price) * 100
    if gap <= 0:
        return "At or below target"
    return f"{gap:.1f}% above target"


def load_watchlist() -> pd.DataFrame:
    conn = get_connection()
    try:
        q = """
        SELECT e.id, e.ticker, e.name, e.market, e.currency, e.etf_type,
               p.date as price_date, p.adj_close as price,
               v.date as verdict_date, v.verdict, v.confidence, v.target_price, v.reason, v.stale_data,
               v.score
        FROM etf e
        LEFT JOIN (
            SELECT p1.* FROM price_daily p1
            INNER JOIN (SELECT etf_id, MAX(date) as max_date FROM price_daily GROUP BY etf_id) p2
            ON p1.etf_id=p2.etf_id AND p1.date=p2.max_date
        ) p ON p.etf_id=e.id
        LEFT JOIN (
            SELECT v1.* FROM verdict v1
            INNER JOIN (SELECT etf_id, MAX(date) as max_date FROM verdict GROUP BY etf_id) v2
            ON v1.etf_id=v2.etf_id AND v1.date=v2.max_date
        ) v ON v.etf_id=e.id
        WHERE e.active = 1
        ORDER BY e.ticker
        """
        return pd.read_sql_query(q, conn)
    finally:
        conn.close()


def load_price_history(etf_id: int) -> pd.DataFrame:
    conn = get_connection()
    try:
        return pd.read_sql_query(
            """
            SELECT p.date, p.adj_close, i.sma_200, i.drawdown_12m, i.rsi_14
            FROM price_daily p
            LEFT JOIN indicator_daily i ON i.etf_id=p.etf_id AND i.date=p.date
            WHERE p.etf_id = ?
            ORDER BY p.date ASC
            """,
            conn,
            params=(etf_id,),
        )
    finally:
        conn.close()


def last_updated_text(df: pd.DataFrame) -> str:
    dates = [d for d in df["price_date"].dropna().tolist() if d]
    return max(dates) if dates else "No data yet"


def market_status(df: pd.DataFrame) -> str:
    parts = []
    for market in ["ASX", "US"]:
        sub = df[df["market"] == market]
        if sub.empty:
            continue
        d = sub["price_date"].dropna()
        parts.append(f"{market}: {d.max() if len(d) else 'no data'}")
    return " · ".join(parts) if parts else "No market data"


def verdict_badge(verdict: str | None) -> str:
    v = verdict or "not_enough_data"
    label = VERDICT_LABELS.get(v, v)
    color = VERDICT_COLORS.get(v, "#6B7280")
    return f'<span class="verdict-pill" style="background:{color};">{label}</span>'


def render_home(df: pd.DataFrame) -> int | None:
    st.markdown('<p class="label">Last updated</p>', unsafe_allow_html=True)
    st.markdown(f"**{last_updated_text(df)}**  <span class='muted'>({market_status(df)})</span>", unsafe_allow_html=True)

    st.markdown("## Watchlist")
    if df.empty:
        st.info("Add your first ETF to get started. (Setup flow comes in Phase 10; for now use config/watchlist.yaml + DB setup.)")
        return None

    # Optional amount-to-invest suggestion (simple/transparent; decision aid only)
    with st.expander("Amount to invest (optional suggestion)", expanded=False):
        amount = st.number_input("Amount to invest", min_value=0.0, value=0.0, step=100.0)
        profile = st.selectbox("Risk profile", ["Balanced", "Conservative", "Growth"], index=0)
        if amount > 0:
            st.caption("Simple suggestion (decision aid, not advice). Broad ETFs weighted evenly; narrow ETFs weighted lower. Not a personalised recommendation.")
            weights = []
            for _, row in df.iterrows():
                base = 1.0 if row.get("etf_type") == "broad" else 0.5
                # mild profile tilt: conservative favors broad more, growth allows narrow more
                if profile == "Conservative" and row.get("etf_type") == "narrow":
                    base *= 0.6
                if profile == "Growth" and row.get("etf_type") == "narrow":
                    base *= 1.2
                weights.append(base)
            total_w = sum(weights) or 1.0
            alloc = df[["ticker", "etf_type", "currency"]].copy()
            alloc["ratio"] = [w / total_w for w in weights]
            alloc["amount"] = alloc["ratio"] * amount
            for _, a in alloc.iterrows():
                sym = CURRENCY_SYMBOL.get(a["currency"], "$")
                st.write(f"- **{a['ticker']}** ({a['etf_type']}): {a['ratio']*100:.0f}% — {sym}{a['amount']:,.2f}")

    view = df.copy()
    view["vsort"] = view["verdict"].map(lambda v: VERDICT_ORDER.get(v, 9))
    view = view.sort_values(["vsort", "ticker"])

    selected = st.session_state.get("selected_etf_id")

    cols = st.columns(3)
    for i, (_, row) in enumerate(view.iterrows()):
        col = cols[i % 3]
        with col:
            stale = ""
            if row.get("stale_data") == 1:
                stale = '<span class="stale-tag">Stale data</span>'
            card_html = f"""
            <div class="etf-card">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
                    <div style="font-size:20px; font-weight:600; color:#1F2937;">{row['ticker']}</div>
                    {verdict_badge(row.get('verdict'))}
                </div>
                <div class="muted" style="margin-bottom:10px;">{row.get('name','')}{stale}</div>
                <div class="label">Current price</div>
                <div class="value" style="font-size:20px; font-weight:600;">{money(row.get('price'), row.get('currency','USD'))}</div>
                <div style="display:flex; gap:16px; margin-top:10px;">
                    <div><div class="label">Confidence</div><div class="value">{int(row['confidence']) if pd.notna(row.get('confidence')) else '—'}%</div></div>
                    <div><div class="label">Target entry</div><div class="value">{money(row.get('target_price'), row.get('currency','USD'))}</div></div>
                </div>
            </div>
            """
            st.markdown(card_html, unsafe_allow_html=True)
            if st.button("View details", key=f"view_{row['id']}", use_container_width=True):
                selected = int(row["id"])
                st.session_state["selected_etf_id"] = selected
    return selected


def range_filter(hist: pd.DataFrame, range_key: str) -> pd.DataFrame:
    if hist.empty:
        return hist
    df = hist.copy()
    df["date"] = pd.to_datetime(df["date"])
    max_date = df["date"].max()
    if range_key == "1Y":
        start = max_date - pd.DateOffset(years=1)
    elif range_key == "5Y":
        start = max_date - pd.DateOffset(years=5)
    elif range_key == "10Y":
        start = max_date - pd.DateOffset(years=10)
    else:
        return df
    return df[df["date"] >= start]


def render_detail(row: pd.Series) -> None:
    st.markdown(f"## {row['ticker']}")
    st.caption(row.get("name", ""))

    top1, top2, top3, top4 = st.columns(4)
    with top1:
        st.markdown('<div class="label">Price</div>', unsafe_allow_html=True)
        st.markdown(f"<div class='big-price'>{money(row.get('price'), row.get('currency','USD'))}</div>", unsafe_allow_html=True)
    with top2:
        st.markdown('<div class="label">Verdict</div>', unsafe_allow_html=True)
        st.markdown(verdict_badge(row.get("verdict")), unsafe_allow_html=True)
        if row.get("stale_data") == 1:
            st.markdown('<span class="stale-tag">Stale data</span>', unsafe_allow_html=True)
    with top3:
        st.markdown('<div class="label">Confidence</div>', unsafe_allow_html=True)
        conf = int(row["confidence"]) if pd.notna(row.get("confidence")) else 0
        st.markdown(f"<div class='big-price'>{conf}%</div>", unsafe_allow_html=True)
        st.progress(conf / 100)
    with top4:
        st.markdown('<div class="label">Target entry</div>', unsafe_allow_html=True)
        st.markdown(f"<div class='big-price'>{money(row.get('target_price'), row.get('currency','USD'))}</div>", unsafe_allow_html=True)
        st.caption(pct_gap(row.get("price"), row.get("target_price")))

    st.markdown("### Verdict and reason")
    reason = row.get("reason") or "No verdict yet. Run the data pipeline first."
    st.write(reason)

    st.markdown("### Target entry price")
    st.write(
        f"Target: **{money(row.get('target_price'), row.get('currency','USD'))}**. "
        f"Current price is **{pct_gap(row.get('price'), row.get('target_price'))}**."
    )

    hist = load_price_history(int(row["id"]))
    if hist.empty:
        st.info("No price history loaded yet. Run `uv run python -m src.fetch_prices`.")
        return

    st.markdown("### Price chart")
    range_key = st.radio("Range", ["1Y", "5Y", "10Y", "Max"], horizontal=True, index=2)
    h = range_filter(hist, range_key)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=h["date"], y=h["adj_close"], name="Price", line=dict(color="#2563EB", width=2)))
    fig.add_trace(go.Scatter(x=h["date"], y=h["sma_200"], name="200-day average", line=dict(color="#D97706", width=2)))
    if pd.notna(row.get("target_price")):
        fig.add_hline(y=float(row["target_price"]), line_dash="dash", line_color="#64748B",
                      annotation_text="Target entry", annotation_position="top left")
    fig.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=380,
                      legend=dict(orientation="h"), paper_bgcolor="white", plot_bgcolor="white")
    fig.update_yaxes(gridcolor="#EEF1F4")
    st.plotly_chart(fig, use_container_width=True)

    st.markdown("### Drawdown")
    d = h.copy()
    fig2 = go.Figure()
    fig2.add_trace(go.Scatter(x=d["date"], y=d["drawdown_12m"], name="Drawdown from 12m high",
                              fill="tozeroy", line=dict(color="#64748B"), fillcolor="rgba(100,116,139,0.2)"))
    fig2.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=260, paper_bgcolor="white", plot_bgcolor="white")
    fig2.update_yaxes(title_text="% below 12m high", gridcolor="#EEF1F4")
    st.plotly_chart(fig2, use_container_width=True)

    st.markdown("### Overheated gauge (RSI 14)")
    latest_rsi = d["rsi_14"].dropna().iloc[-1] if not d["rsi_14"].dropna().empty else None
    if latest_rsi is None:
        st.caption("RSI not available yet.")
    else:
        fig3 = go.Figure(go.Indicator(
            mode="gauge+number",
            value=float(latest_rsi),
            number={"suffix": ""},
            gauge={
                "axis": {"range": [0, 100]},
                "bar": {"color": "#2563EB"},
                "steps": [
                    {"range": [0, 25], "color": "#DCFCE7"},
                    {"range": [25, 35], "color": "#F0FDF4"},
                    {"range": [35, 65], "color": "#F8FAFC"},
                    {"range": [65, 75], "color": "#FEF3C7"},
                    {"range": [75, 100], "color": "#FEE2E2"},
                ],
                "threshold": {"line": {"color": "#64748B", "width": 2}, "thickness": 0.75, "value": float(latest_rsi)},
            },
            title={"text": "RSI (14-day)"},
        ))
        fig3.update_layout(height=280, margin=dict(l=20, r=20, t=40, b=10), paper_bgcolor="white")
        st.plotly_chart(fig3, use_container_width=True)
        st.caption("Plain meaning: lower RSI can mean oversold; higher RSI can mean overheated. It is only one signal.")

    st.markdown("### News panel")
    st.info("News and sentiment come in Phase 9. No news data yet.")

    st.markdown(
        '<div class="disclaimer">This is a decision aid, not financial advice. You make the final call.</div>',
        unsafe_allow_html=True,
    )


def main() -> None:
    st.set_page_config(page_title="ETF Decision Aid", page_icon="📈", layout="wide")
    inject_css()

    with st.sidebar:
        st.markdown("### ETF Decision Aid")
        page = st.radio("Navigation", ["Home", "News", "History", "Settings"], label_visibility="collapsed")
        st.markdown("---")
        st.caption("Decision aid, not financial advice.")

    if page != "Home":
        st.title(page)
        if page == "News":
            st.info("No major news in the last 7 days. (News feed is added in Phase 9.)")
        elif page == "History":
            st.info("Verdicts will appear here after the first daily run. (History screen is added in Phase 10.)")
        elif page == "Settings":
            st.info("Settings UI comes in Phase 10. Config lives in config/thresholds.yaml and config/watchlist.yaml.")
        return

    st.title("Home")
    st.caption("Calm, long-term ETF decision aid.")

    df = load_watchlist()
    selected = render_home(df)

    if selected:
        match = df[df["id"] == selected]
        if not match.empty:
            st.divider()
            render_detail(match.iloc[0])
            if st.button("Back to top"):
                st.session_state["selected_etf_id"] = None
                st.rerun()


if __name__ == "__main__":
    main()

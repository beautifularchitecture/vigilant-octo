"""Phase 6+9+10 dashboard (Streamlit): Home, News, History, Settings, first-time setup.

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

from src.db import (  # noqa: E402
    deactivate_etf,
    ensure_db,
    get_connection,
    get_setting,
    set_setting,
    upsert_etf,
)
from src.fetch_news import run_fetch_news  # noqa: E402
from src.fetch_prices import run_fetch_prices  # noqa: E402
from src.indicators import run_indicators  # noqa: E402
from src.verdict import run_verdicts  # noqa: E402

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
QUICK_PICKS = [
    {"ticker": "IVV.AX", "name": "iShares S&P 500 (ASX)", "market": "ASX", "currency": "AUD", "etf_type": "broad"},
    {"ticker": "VOO", "name": "Vanguard S&P 500 ETF", "market": "US", "currency": "USD", "etf_type": "broad"},
    {"ticker": "VTI", "name": "Vanguard Total US Market ETF", "market": "US", "currency": "USD", "etf_type": "broad"},
]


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

def load_news(market: str | None = None, limit: int = 30) -> pd.DataFrame:
    conn = get_connection()
    try:
        if market:
            return pd.read_sql_query(
                """
                SELECT published_at, source, title, url, topic, sentiment, event_flag, market
                FROM news_item
                WHERE market = ? OR market = 'both'
                ORDER BY published_at DESC
                LIMIT ?
                """,
                conn,
                params=(market, limit),
            )
        return pd.read_sql_query(
            """
            SELECT published_at, source, title, url, topic, sentiment, event_flag, market
            FROM news_item
            ORDER BY published_at DESC
            LIMIT ?
            """,
            conn,
            params=(limit,),
        )
    finally:
        conn.close()


def load_history() -> pd.DataFrame:
    conn = get_connection()
    try:
        return pd.read_sql_query(
            """
            SELECT e.ticker, e.currency, v.date, v.score, v.verdict, v.confidence, v.target_price, v.reason,
                   p.adj_close as price
            FROM verdict v
            JOIN etf e ON e.id = v.etf_id
            LEFT JOIN price_daily p ON p.etf_id = v.etf_id AND p.date = v.date
            WHERE e.active = 1
            ORDER BY v.date DESC, e.ticker
            """,
            conn,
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


def _conn():
    return get_connection()


def run_setup_pipeline(progress_cb=None) -> list[str]:
    messages: list[str] = []
    steps = [
        ("Fetching prices (ASX)", lambda: run_fetch_prices(market="ASX")),
        ("Fetching prices (US)", lambda: run_fetch_prices(market="US")),
        ("Computing indicators (ASX)", lambda: run_indicators(market="ASX")),
        ("Computing indicators (US)", lambda: run_indicators(market="US")),
        ("Fetching news", lambda: run_fetch_news()),
        ("Computing verdicts (ASX)", lambda: run_verdicts(market="ASX")),
        ("Computing verdicts (US)", lambda: run_verdicts(market="US")),
    ]
    total = len(steps)
    for i, (label, fn) in enumerate(steps, start=1):
        if progress_cb:
            progress_cb(i - 1, total, label)
        try:
            fn()
            messages.append(f"OK: {label}")
        except Exception as e:  # noqa: BLE001
            messages.append(f"Warning: {label} failed ({e})")
    if progress_cb:
        progress_cb(total, total, "Done")
    return messages


def render_setup() -> None:
    st.title("Welcome")
    st.write("This app helps you decide when to add to long-term ETF investments. It shows a target entry price, a verdict, and a confidence level.")
    st.caption("This is a decision aid, not financial advice. It never places trades.")

    conn = ensure_db()
    try:
        current = pd.read_sql_query("SELECT ticker, name, market, currency, etf_type FROM etf WHERE active=1 ORDER BY ticker", conn)
    finally:
        conn.close()

    st.markdown("### 1. Add ETFs")
    st.write("Choose quick picks or add your own. Broad ETFs track diversified indexes; narrow ETFs track a sector/country and can be riskier.")
    picks = st.multiselect(
        "Quick picks",
        options=[p["ticker"] for p in QUICK_PICKS],
        default=[p["ticker"] for p in QUICK_PICKS] if current.empty else current["ticker"].tolist(),
        format_func=lambda t: next((f"{p['ticker']} — {p['name']} ({p['etf_type']})" for p in QUICK_PICKS if p["ticker"] == t), t),
    )
    with st.expander("Add a custom ETF"):
        c1, c2, c3, c4 = st.columns(4)
        custom_ticker = c1.text_input("Ticker (ASX tickers end with .AX)", key="custom_ticker")
        custom_name = c2.text_input("Name", key="custom_name")
        custom_market = c3.selectbox("Market", ["US", "ASX"], key="custom_market")
        custom_type = c4.selectbox("Type", ["broad", "narrow"], key="custom_type")
        if st.button("Add custom ETF"):
            t = custom_ticker.strip().upper()
            if not t:
                st.warning("Enter a ticker.")
            elif custom_market == "ASX" and not t.endswith(".AX"):
                st.error("We couldn’t find that ticker format. ASX tickers need .AX on the end.")
            else:
                currency = "AUD" if custom_market == "ASX" else "USD"
                name = custom_name.strip() or t
                conn = _conn()
                try:
                    upsert_etf(conn, ticker=t, name=name, market=custom_market, currency=currency, etf_type=custom_type)
                finally:
                    conn.close()
                st.success(f"Added {t}.")
                st.rerun()

    st.markdown("### 2. Monthly amount and fallback")
    conn = _conn()
    try:
        monthly_default = float(get_setting(conn, "monthly_amount", "0") or 0)
        fallback_default = int(get_setting(conn, "fallback_days", "30") or 30)
        risk_default = get_setting(conn, "risk_profile", "Balanced") or "Balanced"
    finally:
        conn.close()
    monthly_amount = st.number_input("Monthly investment amount (optional)", min_value=0.0, value=monthly_default, step=100.0)
    fallback_days = st.number_input("Fallback days (buy anyway after waiting)", min_value=7, max_value=90, value=fallback_default, step=1)
    risk_profile = st.selectbox("Risk profile (for split suggestion)", ["Conservative", "Balanced", "Growth"], index=["Conservative","Balanced","Growth"].index(risk_default) if risk_default in ["Conservative","Balanced","Growth"] else 1)

    st.markdown("### 3. Connect Telegram (optional)")
    st.write("1) In Telegram open @BotFather, send /newbot, copy the bot token. 2) Message your bot. 3) Get chat id via getUpdates. You can skip this and set TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID env vars later.")
    tcol1, tcol2 = st.columns(2)
    token_input = tcol1.text_input("Bot token (session only, not saved)", type="password", key="setup_token")
    chat_input = tcol2.text_input("Chat ID (session only, not saved)", key="setup_chat")
    if st.button("Send test message"):
        token = token_input.strip() or os_environ("TELEGRAM_BOT_TOKEN")
        chat = chat_input.strip() or os_environ("TELEGRAM_CHAT_ID")
        if not token or not chat:
            st.error("Provide token/chat ID or set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID env vars.")
        else:
            try:
                send_test_telegram(token=token, chat_id=chat)
                st.success("Test message sent.")
            except Exception as e:  # noqa: BLE001
                st.error(f"Could not send Telegram message: {e}")

    st.markdown("### 4. Load history and finish setup")
    st.write("This downloads price history (yfinance, Stooq fallback), computes indicators/verdicts, and fetches news. It can take a minute.")
    if st.button("Save setup and load data", type="primary"):
        if not picks and current.empty:
            st.error("Add at least one ETF first.")
            return
        conn = _conn()
        try:
            # save settings (no secrets)
            set_setting(conn, "monthly_amount", str(monthly_amount))
            set_setting(conn, "fallback_days", str(int(fallback_days)))
            set_setting(conn, "risk_profile", risk_profile)
            # upsert selected quick picks
            for p in QUICK_PICKS:
                if p["ticker"] in picks:
                    upsert_etf(conn, **p)
            # deactivate quick picks not selected (only those managed by quick picks)
            for p in QUICK_PICKS:
                if p["ticker"] not in picks:
                    row = conn.execute("SELECT 1 FROM etf WHERE ticker=? AND active=1", (p["ticker"],)).fetchone()
                    if row:
                        deactivate_etf(conn, p["ticker"], delete_history=False)
            set_setting(conn, "setup_complete", "1")
        finally:
            conn.close()

        progress = st.progress(0)
        status = st.empty()
        def cb(done, total, label):
            progress.progress(int((done / total) * 100))
            status.write(f"Loading: {label}")
        messages = run_setup_pipeline(progress_cb=cb)
        progress.progress(100)
        status.write("Setup finished.")
        for m in messages:
            if m.startswith("Warning"):
                st.warning(m)
            else:
                st.write(m)
        st.success("Setup complete. Open Home from the sidebar.")
        st.session_state["setup_complete"] = True
        st.rerun()


def os_environ(name: str) -> str:
    import os
    return os.environ.get(name, "").strip()


def send_test_telegram(*, token: str, chat_id: str) -> None:
    import requests
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": "ETF decision aid: test message. Decision aid, not financial advice."},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API error: {data.get('description','unknown')}")


def render_home(df: pd.DataFrame) -> int | None:
    top_l, top_r = st.columns([3, 1])
    with top_l:
        st.markdown('<p class="label">Last updated</p>', unsafe_allow_html=True)
        st.markdown(f"**{last_updated_text(df)}**  <span class='muted'>({market_status(df)})</span>", unsafe_allow_html=True)
    with top_r:
        if st.button("Refresh data", use_container_width=True):
            with st.spinner("Running daily pipeline..."):
                msgs = run_setup_pipeline()
            for m in msgs:
                if m.startswith("Warning"):
                    st.warning(m)
            st.success("Refresh complete.")
            st.rerun()

    st.markdown("## Watchlist")
    if df.empty:
        st.info("Add your first ETF to get started.")
        if st.button("Open setup", type="primary"):
            st.session_state["force_setup"] = True
            st.rerun()
        return None

    with st.expander("Amount to invest (optional suggestion)", expanded=False):
        conn = _conn()
        try:
            default_amount = float(get_setting(conn, "monthly_amount", "0") or 0)
            default_profile = get_setting(conn, "risk_profile", "Balanced") or "Balanced"
        finally:
            conn.close()
        amount = st.number_input("Amount to invest", min_value=0.0, value=default_amount, step=100.0)
        profile = st.selectbox("Risk profile", ["Conservative", "Balanced", "Growth"], index=["Conservative","Balanced","Growth"].index(default_profile) if default_profile in ["Conservative","Balanced","Growth"] else 1)
        if amount > 0:
            st.caption("Simple suggestion (decision aid, not advice). Broad ETFs weighted evenly; narrow ETFs weighted lower. Not a personalised recommendation.")
            weights = []
            for _, row in df.iterrows():
                base = 1.0 if row.get("etf_type") == "broad" else 0.5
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
    if row.get("verdict") == "not_enough_data":
        st.info("Not enough data yet. The verdict needs at least 250 trading days of price history.")

    st.markdown("### Target entry price")
    st.write(
        f"Target: **{money(row.get('target_price'), row.get('currency','USD'))}**. "
        f"Current price is **{pct_gap(row.get('price'), row.get('target_price'))}**."
    )

    hist = load_price_history(int(row["id"]))
    if hist.empty:
        st.info("Loading history / no price history loaded yet. Use Refresh data or run setup.")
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
    news = load_news(market=row.get("market"), limit=8)
    if news.empty:
        st.info("No recent news loaded yet. Run `uv run python -m src.fetch_news` or use Refresh data.")
    else:
        for _, n in news.iterrows():
            sent = n.get("sentiment")
            label = "neutral"
            if pd.notna(sent):
                if sent >= 0.05:
                    label = "positive"
                elif sent <= -0.05:
                    label = "negative"
            flag = f" · flag: {n['event_flag']}" if pd.notna(n.get('event_flag')) and n.get('event_flag') else ""
            st.markdown(
                f"- **{n.get('source','')}** ({str(n.get('published_at',''))[:10]}): "
                f"[{n.get('title','')}]({n.get('url','')})  "
                f"<span class='muted'>topic: {n.get('topic','other')} · sentiment: {label}{flag}</span>",
                unsafe_allow_html=True,
            )

    st.markdown(
        '<div class="disclaimer">This is a decision aid, not financial advice. You make the final call.</div>',
        unsafe_allow_html=True,
    )


def render_history() -> None:
    st.title("History")
    hist = load_history()
    if hist.empty:
        st.info("Verdicts will appear here after the first daily run.")
        return

    tickers = ["All"] + sorted(hist["ticker"].unique().tolist())
    ticker = st.selectbox("ETF", tickers)
    view = hist if ticker == "All" else hist[hist["ticker"] == ticker]

    st.markdown("### Verdict history")
    display = view.copy()
    display["verdict"] = display["verdict"].map(lambda v: VERDICT_LABELS.get(v, v))
    st.dataframe(
        display[["date", "ticker", "price", "verdict", "confidence", "target_price", "score", "reason"]],
        use_container_width=True,
        hide_index=True,
    )

    if ticker != "All":
        chart_df = view.sort_values("date").copy()
        chart_df["date"] = pd.to_datetime(chart_df["date"])
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=chart_df["date"], y=chart_df["price"], name="Price", line=dict(color="#2563EB")))
        # mark verdict changes as dots
        colors = chart_df["verdict"].map(lambda v: VERDICT_COLORS.get(v, "#6B7280"))
        fig.add_trace(go.Scatter(
            x=chart_df["date"], y=chart_df["price"], mode="markers", name="Verdict",
            marker=dict(color=colors, size=8),
            text=chart_df["verdict"].map(lambda v: VERDICT_LABELS.get(v, v)),
            hovertemplate="%{x|%Y-%m-%d}<br>%{text}<br>Price: %{y}<extra></extra>",
        ))
        fig.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10), paper_bgcolor="white", plot_bgcolor="white")
        fig.update_yaxes(gridcolor="#EEF1F4")
        st.markdown("### Verdicts against price")
        st.plotly_chart(fig, use_container_width=True)
        st.caption("Dots show recorded verdicts. Colours match the verdict badge.")


def render_settings() -> None:
    st.title("Settings")
    conn = ensure_db()
    try:
        monthly_default = float(get_setting(conn, "monthly_amount", "0") or 0)
        fallback_default = int(get_setting(conn, "fallback_days", "30") or 30)
        risk_default = get_setting(conn, "risk_profile", "Balanced") or "Balanced"
        notify_default = get_setting(conn, "notify_verdict_changes", "1") or "1"
    finally:
        conn.close()

    st.markdown("### Watchlist")
    df = load_watchlist()
    if df.empty:
        st.info("No active ETFs.")
    else:
        for _, row in df.iterrows():
            c1, c2, c3 = st.columns([3, 1, 1])
            c1.write(f"**{row['ticker']}** — {row['name']} ({row['market']}, {row['etf_type']})")
            if c2.button("Remove", key=f"rm_{row['ticker']}"):
                st.session_state[f"confirm_rm_{row['ticker']}"] = True
            if st.session_state.get(f"confirm_rm_{row['ticker']}"):
                st.warning(f"Remove {row['ticker']}? History is kept unless you choose delete.")
                keep = st.button("Remove (keep history)", key=f"keep_{row['ticker']}")
                delete = st.button("Remove and delete history", key=f"del_{row['ticker']}")
                if keep:
                    conn = _conn()
                    try:
                        deactivate_etf(conn, row["ticker"], delete_history=False)
                    finally:
                        conn.close()
                    st.session_state[f"confirm_rm_{row['ticker']}"] = False
                    st.rerun()
                if delete:
                    conn = _conn()
                    try:
                        deactivate_etf(conn, row["ticker"], delete_history=True)
                    finally:
                        conn.close()
                    st.session_state[f"confirm_rm_{row['ticker']}"] = False
                    st.rerun()

    with st.expander("Add ETF"):
        c1, c2, c3, c4 = st.columns(4)
        tkr = c1.text_input("Ticker", key="set_ticker")
        name = c2.text_input("Name", key="set_name")
        market = c3.selectbox("Market", ["US", "ASX"], key="set_market")
        etf_type = c4.selectbox("Type", ["broad", "narrow"], key="set_type")
        if st.button("Add ETF"):
            t = tkr.strip().upper()
            if not t:
                st.warning("Enter a ticker.")
            elif market == "ASX" and not t.endswith(".AX"):
                st.error("We couldn’t find that ticker. ASX tickers need .AX on the end.")
            else:
                conn = _conn()
                try:
                    upsert_etf(conn, ticker=t, name=name.strip() or t, market=market,
                               currency="AUD" if market == "ASX" else "USD", etf_type=etf_type)
                finally:
                    conn.close()
                st.success(f"Added {t}. Run Refresh data to load history.")
                st.rerun()

    st.markdown("### Preferences")
    monthly_amount = st.number_input("Monthly investment amount", min_value=0.0, value=monthly_default, step=100.0)
    fallback_days = st.number_input("Fallback days", min_value=7, max_value=90, value=fallback_default, step=1)
    risk_profile = st.selectbox("Risk profile", ["Conservative", "Balanced", "Growth"],
                                index=["Conservative","Balanced","Growth"].index(risk_default) if risk_default in ["Conservative","Balanced","Growth"] else 1)
    notify_changes = st.checkbox("Notify on verdict change (Telegram)", value=(notify_default == "1"))
    st.caption("Telegram credentials come from environment variables (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID). Secrets are never stored in the database.")
    if st.button("Save settings"):
        conn = _conn()
        try:
            set_setting(conn, "monthly_amount", str(monthly_amount))
            set_setting(conn, "fallback_days", str(int(fallback_days)))
            set_setting(conn, "risk_profile", risk_profile)
            set_setting(conn, "notify_verdict_changes", "1" if notify_changes else "0")
        finally:
            conn.close()
        st.success("Settings saved. Verdict/threshold changes take effect on the next run.")

    st.markdown("### Update schedule")
    st.write("Use the scheduler to run daily after market close:")
    st.code("uv run python -m src.scheduler --market ASX\nuv run python -m src.scheduler --market US")
    st.caption("Dates/times are shown in Sydney time; each market uses its own close.")

    st.markdown("### Setup")
    if st.button("Reopen setup wizard"):
        st.session_state["force_setup"] = True
        st.rerun()

    st.markdown(
        '<div class="disclaimer">This is a decision aid, not financial advice. You make the final call.</div>',
        unsafe_allow_html=True,
    )


def main() -> None:
    st.set_page_config(page_title="ETF Decision Aid", page_icon="📈", layout="wide")
    inject_css()
    ensure_db()

    conn = _conn()
    try:
        setup_complete = get_setting(conn, "setup_complete", "0") == "1"
        etf_count = conn.execute("SELECT COUNT(*) FROM etf WHERE active=1").fetchone()[0]
    finally:
        conn.close()

    force_setup = st.session_state.get("force_setup", False)
    if force_setup or (not setup_complete and etf_count == 0):
        # allow exiting setup if already has data
        if setup_complete or etf_count > 0:
            if st.sidebar.button("Back to app"):
                st.session_state["force_setup"] = False
                st.rerun()
        render_setup()
        return

    with st.sidebar:
        st.markdown("### ETF Decision Aid")
        page = st.radio("Navigation", ["Home", "News", "History", "Settings"], label_visibility="collapsed")
        st.markdown("---")
        st.caption("Decision aid, not financial advice.")

    if page == "News":
        st.title("News")
        st.caption("Recent headlines used as a weak signal (sentiment + event flags). Not financial advice.")
        news = load_news(limit=50)
        if news.empty:
            st.info("No news loaded yet. Run `uv run python -m src.fetch_news` or use Refresh data on Home.")
        else:
            for _, n in news.iterrows():
                sent = n.get("sentiment")
                label = "neutral"
                if pd.notna(sent):
                    if sent >= 0.05:
                        label = "positive"
                    elif sent <= -0.05:
                        label = "negative"
                flag = f" · flag: {n['event_flag']}" if pd.notna(n.get('event_flag')) and n.get('event_flag') else ""
                st.markdown(
                    f"- **{n.get('source','')}** ({str(n.get('published_at',''))[:10]}) [{n.get('market','')}]  "
                    f"[{n.get('title','')}]({n.get('url','')})  "
                    f"<span class='muted'>topic: {n.get('topic','other')} · sentiment: {label}{flag}</span>",
                    unsafe_allow_html=True,
                )
        return

    if page == "History":
        render_history()
        return

    if page == "Settings":
        render_settings()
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

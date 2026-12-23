"""Dashboard: monthly plan, ETFs, holdings, news, history, learn and settings.

Run: uv run streamlit run src/dashboard.py
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import llm  # noqa: E402
from src.db import deactivate_etf, ensure_db, get_setting, set_setting, setup, upsert_etf  # noqa: E402
from src.discover import load_funds, load_scan, public_facts, save_scan, scan  # noqa: E402
from src.env import load_env  # noqa: E402
from src.fetch_news import run_fetch_news  # noqa: E402
from src.fetch_prices import run_fetch_prices  # noqa: E402
from src.glossary import TERMS, VERDICT_LABELS, signal_lines, what_would_change  # noqa: E402
from src.indicators import run_indicators  # noqa: E402
from src.notify import send_test_message  # noqa: E402
from src.planner import (  # noqa: E402
    add_purchase,
    delete_purchase,
    holdings,
    latest_snapshot,
    list_purchases,
    load_portfolio,
    plan_month,
    risk_warnings,
)
from src.verdict import load_thresholds, run_verdicts  # noqa: E402

SYDNEY = ZoneInfo("Australia/Sydney")
BADGE = {"invest_now": "green", "invest_half": "orange", "wait": "gray", "not_enough_data": "gray"}
DISCLAIMER = "A decision aid, not financial advice. It never places trades. You make the final call."


def money(value: float | None, currency: str = "AUD") -> str:
    if value is None:
        return "—"
    return f"{'-' if value < 0 else ''}{'A$' if currency == 'AUD' else 'US$'}{abs(value):,.2f}"


def md(text: str) -> str:
    """Stop Streamlit reading two dollar signs as a maths formula."""
    return text.replace("$", "\\$")


def refresh_data() -> None:
    problems: list[str] = []
    with st.status("Updating prices and news (about a minute the first time)...") as status:
        steps = [
            ("Prices", run_fetch_prices),
            ("Indicators", run_indicators),
            ("News", run_fetch_news),
            ("Price signals", run_verdicts),
        ]
        for label, step in steps:
            status.write(label)
            try:
                result = step()
                if label == "Prices":
                    problems += [f"Price for {r.ticker} failed: {r.error}" for r in result if r.error]
                if label == "News":
                    problems += [f"News source failed: {e}" for e in result["errors"]]
            except Exception as e:  # noqa: BLE001 - show the problem, keep going
                problems.append(f"{label} failed: {e}")
        status.update(label="Update finished" if not problems else "Update finished with problems")
    st.session_state["problems"] = problems
    st.rerun()


def snapshot_or_stop(conn) -> list[dict]:
    snapshot = latest_snapshot(conn)
    if not any(s["price"] is not None for s in snapshot):
        st.info("No market data yet. Press **Update data** in the sidebar. The first time downloads 10 years of prices.", icon=":material/download:")
        st.stop()
    return snapshot


def freshness(snapshot: list[dict]) -> None:
    dates = [s["price_date"] for s in snapshot if s["price_date"]]
    st.caption(f"Prices up to {max(dates)}. Oldest price shown: {min(dates)}. These are end-of-day prices, not live.")
    old = (datetime.now(SYDNEY).date() - timedelta(days=5)).isoformat()
    if min(dates) < old:
        st.warning("Some prices are more than 5 days old. Press **Update data** before relying on this.", icon=":material/schedule:")


def page_month() -> None:
    st.title("This month")
    st.write("Tell the app how much you are investing. It suggests what to buy so your mix stays on plan.")
    conn = ensure_db()
    snapshot = snapshot_or_stop(conn)
    freshness(snapshot)

    for ticker, text in risk_warnings(conn, snapshot, load_thresholds()).items():
        st.warning(md(text), title=f"{ticker}: worth reviewing", icon=":material/visibility:")

    config = load_portfolio(conn)
    default = float(get_setting(conn, "monthly_amount") or 2000)
    amount = st.number_input("Amount to invest this month (A$)", min_value=0.0, value=default, step=500.0,
                             help="Only money you won't need for at least 5 years. Keep emergency savings separate.")
    plan = plan_month(amount, snapshot, holdings(conn), config)
    for note in plan.notes:
        st.info(md(note), icon=":material/info:")

    if plan.orders:
        st.subheader("Suggested orders", help="Money goes to whatever is furthest below your target share. The price signal only tilts the split a little.")
        st.caption("Follow the plan even if an ETF's price signal says 'Wait': the signal only changes the split slightly.")
        by_ticker = {s["ticker"]: s for s in snapshot}
        for order in plan.orders:
            with st.container(border=True):
                st.markdown(md(f"**Buy {order.units} units of {order.ticker}** at about {money(order.price)} each, "
                               f"total about {money(order.cost)} including a {money(config['brokerage_aud'])} fee."))
                st.caption(md(f"{by_ticker[order.ticker]['name']}. {order.why}"))
        st.caption(md(f"Left over: about {money(plan.leftover)} (you can only buy whole units). Add it to next month."))

        with st.expander("I bought something: record it", icon=":material/edit_note:"):
            st.write("After ordering at your broker, enter what you actually got. This is used for your mix, reminders and tax records.")
            with st.form("record_plan"):
                entries = []
                for order in plan.orders:
                    c1, c2, c3 = st.columns(3)
                    units = c1.number_input(f"{order.ticker} units", min_value=0.0, value=float(order.units), step=1.0)
                    price = c2.number_input(f"{order.ticker} price paid per unit", min_value=0.01, value=round(order.price, 2), step=0.01)
                    fee = c3.number_input(f"{order.ticker} brokerage", min_value=0.0, value=float(config["brokerage_aud"]), step=1.0)
                    entries.append((by_ticker[order.ticker]["id"], units, price, fee))
                if st.form_submit_button("Record purchases"):
                    for etf_id, units, price, fee in entries:
                        if units > 0:
                            add_purchase(conn, etf_id=etf_id, date=datetime.now(SYDNEY).date().isoformat(), units=units, price=price, brokerage=fee)
                    st.success("Recorded. See My holdings.")

    with st.expander("Why invest every month instead of waiting for a dip?"):
        st.write("Nobody can reliably tell when prices are lowest, and money left waiting misses dividends and any rise. "
                 "Replaying this app's price rules over past data did not reliably beat simply buying every month. "
                 "So the plan always invests your amount; the price signal only shifts it between funds.")
    with st.expander("Before your first investment"):
        st.markdown(
            "1. Keep a few months of living costs in savings, separate from this.\n"
            "2. Pay off expensive debt, such as credit cards, first.\n"
            "3. Only invest money you can leave for 5 to 10 years.\n"
            "4. Ask yourself: if this fell 30% in a year, would I keep going? If not, ask a licensed financial adviser about a calmer mix.\n"
            "5. The default mix is shares only, with no bonds or cash. It can fall a lot."
        )
    st.caption(DISCLAIMER)


def price_chart(history: pd.DataFrame, target: float | None) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=history["date"], y=history["adj_close"], name="Price"))
    fig.add_trace(go.Scatter(x=history["date"], y=history["sma_200"], name="200-day average", line={"dash": "dot"}))
    if target is not None:
        fig.add_hline(y=target, line_dash="dash", annotation_text="Target price")
    fig.update_layout(height=360, margin={"l": 10, "r": 10, "t": 10, "b": 10}, legend={"orientation": "h"})
    return fig


def page_etfs() -> None:
    st.title("ETFs")
    st.caption("The price signal says how the price compares with its past. It does not say whether to follow your plan.")
    conn = ensure_db()
    snapshot = snapshot_or_stop(conn)
    freshness(snapshot)

    st.dataframe(
        pd.DataFrame([{
            "Ticker": s["ticker"], "Name": s["name"], "Price": money(s["price"], s["currency"]),
            "Price signal": VERDICT_LABELS.get(s["verdict"] or "not_enough_data"),
            "Score": s["score"], "Signal agreement %": s["confidence"],
        } for s in snapshot]),
        hide_index=True,
        column_config={name: st.column_config.Column(help=TERMS[name.removesuffix(" %")])
                       for name in ("Ticker", "Price", "Price signal", "Score", "Signal agreement %")},
        alt="Latest price and price signal for each watched ETF",
    )

    ticker = st.selectbox("Look closer at", [s["ticker"] for s in snapshot], help=TERMS["ETF"])
    row = next(s for s in snapshot if s["ticker"] == ticker)
    if row["price"] is None:
        st.info("No price data for this one yet.")
        return
    verdict = row["verdict"] or "not_enough_data"
    st.subheader(row["name"])
    st.badge(VERDICT_LABELS[verdict], color=BADGE[verdict])
    if row["stale_data"]:
        st.badge("Stale data", color="orange", help=TERMS["Stale data"])
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Price", money(row["price"], row["currency"]), help=TERMS["Price"])
    c2.metric("Score", "—" if row["score"] is None else f"{row['score']}/100", help=TERMS["Score"])
    c3.metric("Signal agreement", "—" if row["confidence"] is None else f"{row['confidence']}%", help=TERMS["Signal agreement"])
    c4.metric("Target price", money(row["target_price"], row["currency"]), help=TERMS["Target price"])

    st.subheader("Why", help="Each line adds or removes points from a starting score of 50.")
    for name, points, text in signal_lines(row):
        st.markdown(md(f"- **{name}** ({points:+d} points): {text}"))
    st.markdown(md(f"**What would change this:** {what_would_change(row, load_thresholds())}"))

    st.subheader("Explain it with AI", help="Optional. The AI rewrites public facts in plain words. It can be wrong and never changes the numbers.")
    st.caption("Sends this ETF's public numbers and headlines to your AI provider. Your holdings and amounts are not sent.")
    a, b = st.columns(2)
    wanted = None
    if a.button("Explain today's numbers", width="stretch"):
        wanted = "explain"
    if b.button("Summarise the news", width="stretch"):
        wanted = "news"
    question = st.text_input("Ask a question about this ETF", placeholder="What is drawdown telling me here?")
    try:
        if wanted:
            with st.spinner("Asking the AI..."):
                llm.make_note(conn, row, wanted)
        for kind, title in (("explain", "Explanation"), ("news", "News summary")):
            note = llm.cached_note(conn, row["id"], row["price_date"], kind)
            if note:
                with st.container(border=True):
                    st.markdown(f"**{title}** (written by AI, check anything important)")
                    st.markdown(md(note))
        if st.button("Ask") and question.strip():
            with st.spinner("Asking the AI..."):
                st.markdown(md(llm.complete(f"Answer this question: {question.strip()}", llm.etf_facts(conn, row))))
    except llm.LLMUnavailable as e:
        st.info(str(e), icon=":material/key:")

    history = pd.read_sql_query(
        """SELECT p.date, p.adj_close, i.sma_200, i.drawdown_12m, i.rsi_14 FROM price_daily p
           LEFT JOIN indicator_daily i ON i.etf_id=p.etf_id AND i.date=p.date WHERE p.etf_id=? ORDER BY p.date""",
        conn, params=(row["id"],),
    )
    history["date"] = pd.to_datetime(history["date"])
    years = st.segmented_control("Chart range", [1, 5, 10], default=5, format_func=lambda y: f"{y}Y") or 5
    history = history[history["date"] >= history["date"].max() - pd.DateOffset(years=years)]

    st.subheader("Price", help=TERMS["200-day average"])
    st.plotly_chart(price_chart(history, row["target_price"]), alt=f"{ticker} price and 200-day average over {years} years")
    st.caption("Solid line: price. Dotted: its 200-day average. Dashed: target price. Price above the dotted line means above its recent average.")

    st.subheader("Drawdown", help=TERMS["Drawdown"])
    fall = go.Figure(go.Scatter(x=history["date"], y=history["drawdown_12m"], fill="tozeroy", name="Drawdown"))
    fall.update_layout(height=220, margin={"l": 10, "r": 10, "t": 10, "b": 10}, yaxis_title="% below past-year high")
    st.plotly_chart(fall, alt=f"{ticker} fall from its past-year high")
    st.caption(f"Deepest fall shown: {abs(history['drawdown_12m'].min()):.0f}%. Expect falls like this to happen again.")

    st.subheader("RSI", help=TERMS["RSI"])
    if row["rsi_14"] is not None:
        st.progress(int(row["rsi_14"]), text=f"{row['rsi_14']:.0f} out of 100 (below 35 fell fast, above 65 rose fast)")
    st.caption(DISCLAIMER)


FIT_MEANING = {
    "In your plan": "You already have a target share for this.",
    "Adds some variety": "Its ups and downs differ from your plan, so it may spread your risk.",
    "Similar to your plan": "It moves almost the same as what you have, so it adds little. Compare fees instead.",
    "Higher-risk extra": "One theme, region or sector. If you want it, keep it small (about 10% or less).",
    "Cushion": "Bonds. Useful if big falls worry you or you may need the money sooner.",
    "Not compared": "Not enough shared history to compare with your plan.",
}


def fee_text(row: dict) -> str:
    return "not checked" if row["fee_pct"] is None else f"{row['fee_pct']:.2f}%"


def page_discover() -> None:
    st.title("Discover")
    st.write("Look through more ETFs. This helps you compare them; it cannot tell which will earn the most.")
    conn = ensure_db()
    targets = load_portfolio(conn)["targets"]
    if st.button("Scan funds now", type="primary", icon=":material/search:"):
        with st.spinner("Downloading prices for each fund..."):
            fresh = scan(targets)
        if fresh["funds"]:
            save_scan(conn, fresh)
        else:
            st.error("Nothing could be downloaded. Check your internet connection and try again.")
    result = load_scan(conn)
    if not result:
        st.info("Press **Scan funds now**. It takes under a minute.")
        return
    scanned = datetime.fromisoformat(result["scanned_at"]).astimezone(SYDNEY)
    st.caption(f"Scanned {scanned:%d %b %Y %H:%M} Sydney time. 'Similar' and 'variety' use your plan at that time. News is not included.")
    for problem in result["problems"]:
        st.warning(md(f"Could not scan {problem}"))

    with st.expander("How to choose, in order", expanded=True):
        st.markdown(
            "1. **What it holds.** Does it give you something you don't already have?\n"
            "2. **Worst fall.** Could you keep investing through a fall like that?\n"
            "3. **Yearly fee.** Lower leaves more for you, every year.\n"
            "4. **Price signal, last.** It only says cheap or stretched against its own past. A big fall can mean a bargain or a real problem."
        )

    funds = result["funds"]
    st.dataframe(
        pd.DataFrame([{
            "Ticker": f["ticker"], "Fit": f["fit"], "Price signal": VERDICT_LABELS[f["verdict"]],
            "Below past-year high %": None if f["drawdown_12m"] is None else abs(f["drawdown_12m"]),
            "Worst fall %": abs(f["worst_fall"]), "Yearly fee": fee_text(f),
            "Past yearly return %": f["yearly_return"], "Years of history": f["years"],
            "Moves with your plan": f["similarity"], "Closest to": f.get("closest_to"), "Name": f["name"],
        } for f in funds]),
        hide_index=True,
        column_config={
            **{name: st.column_config.Column(help=TERMS[name]) for name in ("Ticker", "Fit", "Price signal", "Yearly fee", "Closest to")},
            **{name: st.column_config.NumberColumn(help=TERMS[name.removesuffix(" %")], format=fmt) for name, fmt in (
                ("Below past-year high %", "%.1f"), ("Worst fall %", "%.0f"), ("Past yearly return %", "%.1f"),
                ("Years of history", "%.1f"), ("Moves with your plan", "%.2f"))},
        },
        alt="Scanned ETFs with fit, price signal, falls, fees and past returns",
    )
    st.caption("Past returns do not predict future ones, and funds with different lengths of history are not comparable. Click a column to sort.")

    ticker = st.selectbox("Look closer at", [f["ticker"] for f in funds], format_func=lambda t: f"{t} — {next(f['name'] for f in funds if f['ticker'] == t)}")
    f = next(f for f in funds if f["ticker"] == ticker)
    with st.container(border=True):
        st.subheader(f["name"])
        st.badge(VERDICT_LABELS[f["verdict"]], color=BADGE[f["verdict"]])
        st.markdown(md(f"**What it holds:** {f['holds']}"))
        st.markdown(md(f"**Fit: {f['fit']}.** {FIT_MEANING[f['fit']]}"))
        c1, c2, c3 = st.columns(3)
        c1.metric("Price", money(f["price"]), help=TERMS["Price"])
        c2.metric("Worst fall", f"{abs(f['worst_fall']):.0f}%", help=TERMS["Worst fall"])
        c3.metric("Yearly fee", fee_text(f), help=TERMS["Yearly fee"])
        if f["fee_pct"] is not None:
            yearly = f["fee_pct"] * 100
            st.caption(md(f"On A$10,000 the fee is about A${yearly:,.0f} a year. Source: {f['fee_source']}."))
        st.markdown(md(f"**Why this price signal:** {f['why']}"))
        for name, link in load_funds()["links"].items():
            if f["name"].startswith(name):
                st.link_button(f"Check details at {name}", link)

        watched = {r["ticker"] for r in conn.execute("SELECT ticker FROM etf WHERE active=1").fetchall()}
        if ticker in watched:
            st.caption("Already on your watched list. Set its target share in Settings.")
        elif st.button(f"Watch {ticker}", icon=":material/add:"):
            upsert_etf(conn, ticker=ticker, name=f["name"], market="ASX", currency="AUD",
                       etf_type="narrow" if f["role"] == "narrow" else "broad")
            st.success("Added. Press Update data, then give it a target share in Settings if you want to buy it.")

        st.caption("The AI receives only this fund's public facts. It can be wrong.")
        if st.button("Explain this fund with AI", icon=":material/smart_toy:"):
            try:
                with st.spinner("Asking the AI..."):
                    st.session_state[f"about_{ticker}"] = llm.complete(
                        "Explain this fund to a beginner: what it holds, its main risks, and what the numbers mean.", public_facts(f))
            except llm.LLMUnavailable as e:
                st.info(str(e), icon=":material/key:")
        if f"about_{ticker}" in st.session_state:
            st.markdown(md(st.session_state[f"about_{ticker}"]))
    st.caption(DISCLAIMER)


def page_holdings() -> None:
    st.title("My holdings")
    st.write("What you have bought, as recorded here. The app is not connected to your broker.")
    conn = ensure_db()
    held = holdings(conn)
    if held:
        warned = risk_warnings(conn, latest_snapshot(conn), load_thresholds())
        for currency in sorted({h["currency"] for h in held}):
            rows = [h for h in held if h["currency"] == currency and h["value"] is not None]
            cost, value = sum(h["cost"] for h in rows), sum(h["value"] for h in rows)
            c1, c2, c3 = st.columns(3)
            c1.metric(f"Paid ({currency})", money(cost, currency), help=TERMS["Cost"])
            c2.metric(f"Worth now ({currency})", money(value, currency), help=TERMS["Price"])
            c3.metric(f"Gain or loss ({currency})", money(value - cost, currency), help=TERMS["Gain or loss"])
        total_aud = sum(h["value"] or 0 for h in held if h["currency"] == "AUD")
        targets = load_portfolio(conn)["targets"]
        st.dataframe(
            pd.DataFrame([{
                "Ticker": h["ticker"], "Units": h["units"], "Paid": money(h["cost"], h["currency"]),
                "Worth now": money(h["value"], h["currency"]),
                "Your share %": round(100 * (h["value"] or 0) / total_aud) if h["currency"] == "AUD" and total_aud else None,
                "Target share %": targets.get(h["ticker"], 0),
                "Status": "Hold, worth reviewing" if h["ticker"] in warned else "Hold",
            } for h in held]),
            hide_index=True,
            column_config={"Units": st.column_config.Column(help=TERMS["Units"]),
                           "Target share %": st.column_config.Column(help=TERMS["Target share"]),
                           "Status": st.column_config.Column(help=TERMS["Worth reviewing"])},
            alt="Your holdings with cost, value and target share",
        )
        st.caption("'Hold' is the normal state for long-term investing. The app never suggests selling on its own.")
    else:
        st.info("Nothing recorded yet. Add purchases below, including any you made before using this app.")

    st.subheader("Add a purchase")
    etfs = {s["ticker"]: s for s in latest_snapshot(conn)}
    with st.form("add_purchase", clear_on_submit=True):
        ticker = st.selectbox("ETF", list(etfs), help=TERMS["Ticker"])
        when = st.date_input("Date bought", value=datetime.now(SYDNEY).date(), max_value=date.today() + timedelta(days=1))
        c1, c2, c3 = st.columns(3)
        units = c1.number_input("Units", min_value=0.0, step=1.0, help=TERMS["Units"])
        price = c2.number_input("Price paid per unit", min_value=0.0, step=0.01, help="In the ETF's own currency.")
        fee = c3.number_input("Brokerage", min_value=0.0, step=1.0, help=TERMS["Brokerage"])
        if st.form_submit_button("Save purchase"):
            if units > 0 and price > 0:
                add_purchase(conn, etf_id=etfs[ticker]["id"], date=when.isoformat(), units=units, price=price, brokerage=fee)
                st.rerun()
            st.error("Enter units and price above zero.")

    purchases = list_purchases(conn)
    if purchases:
        st.subheader("Purchase records")
        frame = pd.DataFrame(purchases)
        st.dataframe(frame.drop(columns="id"), hide_index=True, alt="Every recorded purchase")
        st.download_button("Download as CSV (for tax records)", frame.drop(columns="id").to_csv(index=False), "purchases.csv", "text/csv")
        labels = {p["id"]: f"{p['date']} {p['ticker']} {p['units']:g} units" for p in purchases}
        chosen = st.selectbox("Remove a wrong entry", list(labels), format_func=labels.get, index=None)
        if chosen and st.button("Remove this entry"):
            delete_purchase(conn, chosen)
            st.rerun()


def page_news() -> None:
    st.title("News")
    st.write("Headlines explain what is happening. They are a weak guide to what happens next, so they move the score very little.")
    conn = ensure_db()
    topic = st.segmented_control("Topic", ["all", "rates", "war", "tariffs", "oil", "crash"], default="all") or "all"
    rows = conn.execute(
        """SELECT published_at, source, title, url, event_flag FROM news_item
           WHERE ? = 'all' OR topic = ? ORDER BY published_at DESC LIMIT 60""",
        (topic, topic),
    ).fetchall()
    if not rows:
        st.info("No headlines for this yet.")
    for n in rows:
        title = n["title"].replace("[", "(").replace("]", ")")
        link = f"[{title}]({n['url']})" if n["url"].startswith(("http://", "https://")) else title
        flag = f" :orange-badge[{n['event_flag'].replace('_', ' ')}]" if n["event_flag"] else ""
        st.markdown(md(f"- {link}{flag}  \n  {n['source']}, {n['published_at'][:10]}"))


def page_history() -> None:
    st.title("History")
    st.write("Past price signals, so you can check how they turned out before trusting them.")
    conn = ensure_db()
    frame = pd.read_sql_query(
        """SELECT v.date, e.ticker, p.adj_close AS price, v.verdict, v.score, v.confidence AS agreement, v.reason
           FROM verdict v JOIN etf e ON e.id=v.etf_id LEFT JOIN price_daily p ON p.etf_id=v.etf_id AND p.date=v.date
           ORDER BY v.date DESC, e.ticker""",
        conn,
    )
    if frame.empty:
        st.info("Signals appear here after the first update.")
        return
    frame["verdict"] = frame["verdict"].map(VERDICT_LABELS)
    st.dataframe(frame, hide_index=True, alt="Past price signals for each ETF",
                 column_config={"verdict": st.column_config.Column("price signal", help=TERMS["Price signal"]),
                                "score": st.column_config.Column(help=TERMS["Score"]),
                                "agreement": st.column_config.Column(help=TERMS["Signal agreement"])})


GUIDE = {
    "First time (about 15 minutes, once)": """
1. Press **Update data** in the sidebar and wait for it to finish.
2. Read **Before your first investment** at the bottom of **This month**.
3. Open **Settings**. Check your target mix, your broker's fee per order and your usual monthly amount, then **Save**.
4. Open **My holdings** and add anything you already own, so the plan starts from the truth.
5. Optional: add your Telegram and AI keys to the `.env` file, restart the app, and send a test message from **Settings**.
""",
    "Every month (about 10 minutes)": """
1. Press **Update data**.
2. Open **This month** and type how much you are investing.
3. Read the suggested orders and any **worth reviewing** warning.
4. Place the order yourself at your broker. This app cannot trade. Check the live price there, as it will differ a little.
5. Come back, open **I bought something: record it**, and enter the units, price and fee you actually got.

That is the whole routine. You do not need to check prices every day.
""",
    "When you get a phone alert": """
- **Price signal changed** or **price reached a lower level:** information only. Keep to your plan.
- **Major news:** read it if you like. One headline is not a reason to act.
- **Monthly reminder:** do the monthly routine above, or record a purchase you forgot to enter.
- **Data problem:** press **Update data**. If it keeps failing, don't rely on the numbers.

Alerts arrive only if the daily schedule is installed and the computer is on (see `docs/setup-guide.md`, section 10).
""",
    "Which screen answers which question?": """
| Your question | Screen |
|---|---|
| What should I buy now? | **This month** |
| Why does a fund say Wait? | **ETFs**, under **Why** |
| Is there another fund worth a look? | **Discover** |
| What do I own, and am I on target? | **My holdings** |
| What is happening in the world? | **News** |
| Were past signals any good? | **History** |
| What does this word mean? | The **?** beside it, or the list below |
""",
    "Adding a new fund to your plan": """
1. In **Discover**, press **Scan funds now** and compare: what it holds, worst fall, fee, then price signal.
2. Choose the fund and press **Watch**.
3. Press **Update data**.
4. In **Settings**, give it a target share. All shares must add up to 100, so lower another one.

Change your mix rarely, for a reason you could explain to someone else.
""",
    "Habits that help (and ones that hurt)": """
**Helpful:** invest regularly, keep orders few, record every purchase, download your records at tax time, and review your mix once a year.

**Harmful:** checking daily, selling because prices fell, buying only because something fell or rose a lot, and treating a score or an AI answer as a prediction.
""",
}


def page_learn() -> None:
    st.title("Learn")
    st.subheader("How to use this app")
    for title, text in GUIDE.items():
        with st.expander(title, expanded=title.startswith("First time")):
            st.markdown(text)
    st.subheader("The idea in four lines")
    st.markdown(
        "- Buy broad funds, so you own hundreds of companies at once.\n"
        "- Invest regularly, whatever the headlines say.\n"
        "- Keep fees and the number of orders low.\n"
        "- Hold for 5 to 10 years or more, and expect some bad years."
    )
    st.subheader("Words used in this app")
    for term, meaning in TERMS.items():
        with st.expander(term):
            st.write(meaning)
    st.subheader("Buying single companies (such as CBA or TSMC)")
    st.write("This app's rules are built for funds. A broad fund that falls a lot has often recovered; a single company may not. "
             "A common rule of thumb is to keep single companies to 5-10% of your money. The app does not assess them.")
    st.subheader("What this app does not know")
    st.write("Your tax position, debts, other savings or goals. It does not predict prices, and its free data can be late or wrong.")


def page_settings() -> None:
    st.title("Settings")
    conn = ensure_db()
    config = load_portfolio(conn)
    snapshot = latest_snapshot(conn)

    st.subheader("Your target mix", help=TERMS["Target share"])
    st.write("The default (40% Australian, 60% international developed markets) is a starting example, not advice. "
             "IVV.AX is only watched by default because VGS.AX already holds many of the same US companies.")
    with st.form("mix"):
        targets = {s["ticker"]: st.number_input(f"{s['ticker']} — {s['name']} (%)", 0, 100, int(config["targets"].get(s["ticker"], 0)), step=5)
                   for s in snapshot if s["currency"] == "AUD"}
        brokerage = st.number_input("Brokerage per order (A$)", min_value=0.0, value=float(config["brokerage_aud"]), step=1.0, help=TERMS["Brokerage"])
        monthly = st.number_input("Usual monthly amount (A$)", min_value=0.0, value=float(get_setting(conn, "monthly_amount") or 2000), step=500.0)
        days = st.number_input("Remind me if I record no purchase for (days)", 7, 90, int(get_setting(conn, "fallback_days") or 30))
        notify = st.checkbox("Alert me when a price signal changes", value=(get_setting(conn, "notify_verdict_changes") or "1") == "1")
        if st.form_submit_button("Save"):
            if sum(targets.values()) != 100:
                st.error(f"Target shares must add up to 100. They add up to {sum(targets.values())}.")
            else:
                for key, value in (("targets", json.dumps(targets)), ("brokerage_aud", str(brokerage)), ("monthly_amount", str(monthly)),
                                   ("fallback_days", str(int(days))), ("notify_verdict_changes", "1" if notify else "0")):
                    set_setting(conn, key, value)
                st.success("Saved.")

    st.subheader("Phone alerts (Telegram)")
    ready = bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))
    st.write("Set up: in Telegram, message **@BotFather**, send `/newbot`, and put the token and your chat ID in `.env`. "
             "Full steps are in `docs/setup-guide.md`. Status: " + ("**configured**." if ready else "**not configured**."))
    if st.button("Send a test message", disabled=not ready):
        try:
            send_test_message()
            st.success("Sent. Check your phone.")
        except Exception as e:  # noqa: BLE001 - the error text can contain the bot token
            st.error(f"Could not send ({type(e).__name__}). Check the token and chat ID.")

    st.subheader("AI explanations")
    st.write(("Configured, using model `" + llm.model_name() + "`.") if llm.api_key()
             else "Not configured. Add `OPENROUTER_API_KEY=...` to `.env` and restart the app.")
    st.caption("Free AI services may keep what you send them. Don't type personal details into questions.")

    st.subheader("Watched ETFs")
    for s in snapshot:
        c1, c2 = st.columns([4, 1], vertical_alignment="center")
        c1.write(f"**{s['ticker']}** — {s['name']}")
        if c2.button("Remove", key=f"remove_{s['id']}"):
            deactivate_etf(conn, s["ticker"])
            st.rerun()
    with st.form("add_etf", clear_on_submit=True):
        ticker = st.text_input("Ticker of an ETF (not a single company)", help=TERMS["Ticker"]).strip().upper()
        name = st.text_input("Name")
        market = st.selectbox("Market", ["ASX", "US"])
        kind = st.selectbox("Type", ["broad", "narrow"], help=TERMS["Broad / narrow"])
        if st.form_submit_button("Add ETF"):
            if not ticker or (market == "ASX" and not ticker.endswith(".AX")):
                st.error("Enter a ticker. ASX tickers end in .AX.")
            else:
                upsert_etf(conn, ticker=ticker, name=name.strip() or ticker, market=market,
                           currency="AUD" if market == "ASX" else "USD", etf_type=kind)
                st.success(f"Added {ticker}. Press Update data.")


def main() -> None:
    st.set_page_config(page_title="ETF decision aid", page_icon=":material/savings:")
    load_env()
    conn = ensure_db()
    if not conn.execute("SELECT 1 FROM etf LIMIT 1").fetchone():
        setup()
    pages = st.navigation([
        st.Page(page_month, title="This month", icon=":material/calendar_month:", default=True),
        st.Page(page_etfs, title="ETFs", icon=":material/monitoring:"),
        st.Page(page_discover, title="Discover", icon=":material/search:"),
        st.Page(page_holdings, title="My holdings", icon=":material/account_balance_wallet:"),
        st.Page(page_news, title="News", icon=":material/newspaper:"),
        st.Page(page_history, title="History", icon=":material/history:"),
        st.Page(page_learn, title="Learn", icon=":material/school:"),
        st.Page(page_settings, title="Settings", icon=":material/settings:"),
    ])
    with st.sidebar:
        if st.button("Update data", icon=":material/refresh:", width="stretch"):
            refresh_data()
        for problem in st.session_state.get("problems", []):
            st.warning(md(problem))
        st.caption("Decision aid, not financial advice.")
    pages.run()


if __name__ == "__main__":
    main()

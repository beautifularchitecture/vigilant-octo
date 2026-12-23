"""Plain-English wording used by the dashboard tooltips, Learn screen and alerts."""

from __future__ import annotations

from typing import Any

VERDICT_LABELS = {
    "invest_now": "Invest now",
    "invest_half": "Invest a little",
    "wait": "Wait",
    "not_enough_data": "Not enough data",
}

TERMS = {
    "ETF": "Exchange-traded fund. One thing you buy that holds many companies, so one bad company hurts less.",
    "Ticker": "The short code you type at your broker. '.AX' means it trades on the Australian exchange (ASX).",
    "Price": "Latest end-of-day price of one unit, adjusted for dividends. Your broker's live price can differ.",
    "Price signal": "How cheap or stretched the price looks compared with its own past. It only nudges the monthly plan.",
    "Score": "Starts at 50. Falls in price raise it, fast rises lower it. 65+ is 'Invest now', 40-64 'Invest a little', below 40 'Wait'.",
    "Signal agreement": "How many of the four signals point the same way (40% to 90%). It is NOT the chance of making money.",
    "Target price": "A nearby lower price level taken from past prices. It is not a forecast; the price may never get there.",
    "200-day average": "The average price over about the last 10 months. It shows the general direction.",
    "Drawdown": "How far the price is below its highest point of the past 12 months.",
    "RSI": "Relative Strength Index, 0 to 100: how one-sided the last couple of weeks have been. Above 65 ran up fast; below 35 fell fast.",
    "News signal": "A small adjustment from recent headlines, never more than 10 points.",
    "Stale data": "The latest price is more than a few days old, so treat the screen with caution.",
    "Target share": "How much of your plan you want in each ETF. New money goes to whatever is furthest below it.",
    "Brokerage": "The fee your broker charges for each order. Many small orders cost more.",
    "Units": "The number of ETF 'shares' you own. You buy whole units.",
    "Cost": "Everything you paid, including brokerage.",
    "Gain or loss": "Current value minus what you paid. Dividends and tax are not included. It is only realised if you sell.",
    "Dividend": "Cash a fund pays you from the profits of the companies it holds.",
    "Broad / narrow": "Broad funds hold many companies across industries. Narrow ones hold one industry or country and swing more.",
    "Fit": "How a fund relates to your plan: already in it, adds variety, much the same, a riskier extra, or bonds.",
    "Yearly fee": "What the fund charges each year, taken out of its value. 0.10% is A$10 a year on A$10,000.",
    "Worst fall": "The biggest drop from a high point to a later low in the history shown.",
    "Below past-year high": "How far the price is under its highest point of the past 12 months.",
    "Past yearly return": "Average growth per year over the history shown, with dividends. It does not predict the future.",
    "Years of history": "How long the data covers. A short, lucky period can make a fund look better than it is.",
    "Moves with your plan": "1.0 means weekly ups and downs match exactly; lower means more different. The closest match with your plan or any fund in it, over up to 3 years. It is not a list of shared companies.",
    "Closest to": "The part of your plan this fund behaves most like.",
    "Worth reviewing": "A warning shown when the price has fallen well below trend and serious news is around. It does not mean sell.",
}


def signal_lines(row: dict[str, Any]) -> list[tuple[str, int, str]]:
    """(name, points, plain explanation) for each of the four signals."""
    lines: list[tuple[str, int, str]] = []
    if row.get("pct_from_sma_200") is not None:
        pct = row["pct_from_sma_200"]
        where = "above" if pct >= 0 else "below"
        lines.append(("200-day average", int(row.get("signal_a") or 0), f"The price is {abs(pct):.1f}% {where} its average of the last 10 months or so."))
    if row.get("drawdown_12m") is not None:
        lines.append(("Drawdown", int(row.get("signal_b") or 0), f"The price is {abs(row['drawdown_12m']):.1f}% below its highest point of the past year."))
    if row.get("rsi_14") is not None:
        rsi = row["rsi_14"]
        mood = "has been rising fast" if rsi >= 65 else "has been falling fast" if rsi <= 35 else "has moved normally"
        lines.append(("RSI", int(row.get("signal_c") or 0), f"RSI is {rsi:.0f}: the price {mood} lately."))
    points = int(row.get("signal_d") or 0)
    news = "Recent headlines add some weight to buying." if points > 0 else "Headlines look euphoric, which counts against." if points < 0 else "Recent headlines changed nothing."
    lines.append(("News signal", points, news))
    return lines


def what_would_change(row: dict[str, Any], thresholds: dict[str, Any]) -> str:
    score, verdict = row.get("score"), row.get("verdict")
    if score is None or verdict == "not_enough_data":
        return "More price history is needed."
    now_min = thresholds["verdict"]["invest_now_min"]
    half_min = thresholds["verdict"]["invest_half_min"]
    if verdict == "invest_now":
        return "A quick price rise would lower the score and could change this."
    if verdict == "invest_half":
        return f"The score is {score}. It needs {now_min - score} more points (usually a price fall) for 'Invest now'; below {half_min} it becomes 'Wait'."
    return f"The score is {score}. It needs {half_min - score} more points (usually a price fall or a calmer RSI) for 'Invest a little'."

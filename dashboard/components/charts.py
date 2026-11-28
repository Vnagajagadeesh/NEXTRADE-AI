"""NEXTRADE AI - Plotly Financial Charts Component."""

import plotly.graph_objects as go
from plotly.subplots import make_subplots
import pandas as pd
from typing import Dict, Any, List


def create_candlestick_chart(
    df: pd.DataFrame,
    symbol: str,
    indicators: Dict[str, Any] = None,
) -> go.Figure:
    """Create an interactive Candlestick chart with Volume and Indicator Overlays."""
    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=[0.75, 0.25],
    )

    # 1. Candlestick
    fig.add_trace(
        go.Candlestick(
            x=df.index,
            open=df["Open"],
            high=df["High"],
            low=df["Low"],
            close=df["Close"],
            name="Price",
            increasing_line_color="#10B981",
            decreasing_line_color="#EF4444",
        ),
        row=1,
        col=1,
    )

    # 2. Moving Average Overlays
    if len(df) >= 20:
        sma20 = df["Close"].rolling(20, min_periods=1).mean()
        fig.add_trace(
            go.Scatter(
                x=df.index,
                y=sma20,
                name="SMA 20",
                line=dict(color="#00F0FF", width=1.5),
            ),
            row=1,
            col=1,
        )

    if len(df) >= 50:
        sma50 = df["Close"].rolling(50, min_periods=1).mean()
        fig.add_trace(
            go.Scatter(
                x=df.index,
                y=sma50,
                name="SMA 50",
                line=dict(color="#F59E0B", width=1.5),
            ),
            row=1,
            col=1,
        )

    # 3. Volume Bar Chart
    colors = [
        "#10B981" if c >= o else "#EF4444"
        for c, o in zip(df["Close"], df["Open"])
    ]
    fig.add_trace(
        go.Bar(
            x=df.index,
            y=df["Volume"],
            name="Volume",
            marker_color=colors,
            opacity=0.6,
        ),
        row=2,
        col=1,
    )

    # Styling for Dark Navy theme
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="#0A1128",
        plot_bgcolor="#101F42",
        margin=dict(l=20, r=20, t=30, b=20),
        xaxis_rangeslider_visible=False,
        height=520,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
            font=dict(color="#CBD5E1"),
        ),
        font=dict(family="sans-serif", color="#CBD5E1"),
    )
    fig.update_xaxes(showgrid=True, gridcolor="#1E293B")
    fig.update_yaxes(showgrid=True, gridcolor="#1E293B")

    return fig


def create_rsi_macd_chart(df: pd.DataFrame) -> go.Figure:
    """Create dedicated RSI and MACD subplots."""
    from app.core.indicators.technical import TechnicalIndicators

    rsi = TechnicalIndicators.calculate_rsi(df["Close"], 14)
    macd_res = TechnicalIndicators.calculate_macd(df["Close"])

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.08,
        subplot_titles=("RSI (14)", "MACD (12, 26, 9)"),
    )

    # RSI
    fig.add_trace(
        go.Scatter(x=df.index, y=rsi, name="RSI", line=dict(color="#00F0FF", width=1.5)),
        row=1,
        col=1,
    )
    # Overbought / Oversold reference lines
    fig.add_hline(y=70, line_dash="dash", line_color="#EF4444", opacity=0.7, row=1, col=1)
    fig.add_hline(y=30, line_dash="dash", line_color="#10B981", opacity=0.7, row=1, col=1)

    # MACD Line & Signal
    fig.add_trace(
        go.Scatter(x=df.index, y=macd_res["macd"], name="MACD", line=dict(color="#3B82F6", width=1.5)),
        row=2,
        col=1,
    )
    fig.add_trace(
        go.Scatter(x=df.index, y=macd_res["signal"], name="Signal", line=dict(color="#F59E0B", width=1.5)),
        row=2,
        col=1,
    )
    # Histogram
    hist_colors = ["#10B981" if v >= 0 else "#EF4444" for v in macd_res["histogram"]]
    fig.add_trace(
        go.Bar(x=df.index, y=macd_res["histogram"], name="Hist", marker_color=hist_colors),
        row=2,
        col=1,
    )

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="#0A1128",
        plot_bgcolor="#101F42",
        margin=dict(l=20, r=20, t=30, b=20),
        height=380,
        showlegend=False,
    )
    fig.update_xaxes(showgrid=True, gridcolor="#1E293B")
    fig.update_yaxes(showgrid=True, gridcolor="#1E293B")
    return fig


def create_asset_allocation_chart(cash: float = 0.0, holdings_value: float = 0.0) -> go.Figure:
    """Donut chart for Portfolio Capital Allocation."""
    from typing import Optional
    if cash is None or cash <= 0:
        labels = ["Equities Holdings"]
        values = [max(0.0, holdings_value)]
        colors = ["#3B82F6"]
    elif holdings_value <= 0:
        labels = ["Available Cash"]
        values = [max(0.0, cash)]
        colors = ["#00F0FF"]
    else:
        labels = ["Available Cash", "Equities Holdings"]
        values = [max(0.0, cash), max(0.0, holdings_value)]
        colors = ["#00F0FF", "#3B82F6"]

    fig = go.Figure(
        data=[
            go.Pie(
                labels=labels,
                values=values,
                hole=0.6,
                marker_colors=colors,
                textinfo="label+percent",
            )
        ]
    )
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="#0A1128",
        plot_bgcolor="#0A1128",
        margin=dict(l=10, r=10, t=10, b=10),
        height=240,
        showlegend=False,
    )
    return fig

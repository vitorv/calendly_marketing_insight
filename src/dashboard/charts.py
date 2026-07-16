"""Altair chart builders (pure: DataFrame -> alt.Chart).

Applies the validated design tokens from ``settings``: categorical color bound to
the channel *entity* (fixed domain→range, never cycled), a single-hue sequential
ramp for the time-slot heatmap, thin marks with rounded data-ends, recessive
grid, legends for multi-series, and direct value labels (the relief rule for the
lower-contrast categorical slots). Tables/KPIs live in ``app.py``.
"""

from __future__ import annotations

import altair as alt
import pandas as pd

from settings import (
    CATEGORICAL_PALETTE,
    CHANNEL_COLORS,
    CHANNEL_LABELS,
    CHANNEL_ORDER,
    DOW_ORDER,
    GRID,
    INK_MUTED,
    INK_PRIMARY,
    SEQUENTIAL_BLUE,
)

CHANNEL_LABEL_ORDER = [CHANNEL_LABELS[c] for c in CHANNEL_ORDER]
CHANNEL_LABEL_COLORS = [CHANNEL_COLORS[c] for c in CHANNEL_ORDER]

_COLOR = alt.Color(
    "Channel:N",
    scale=alt.Scale(domain=CHANNEL_LABEL_ORDER, range=CHANNEL_LABEL_COLORS),
    # Bottom-oriented so labels are never clipped at the right edge inside the
    # narrow st.columns(2) layouts (trend / cumulative); labelLimit=0 = no truncation.
    legend=alt.Legend(title="Channel", orient="bottom", direction="horizontal", labelLimit=0),
)


def _label_channels(df: pd.DataFrame, col: str) -> pd.DataFrame:
    d = df.copy()
    d["Channel"] = d[col].map(CHANNEL_LABELS).fillna(d[col])
    return d


def _style(chart: alt.Chart) -> alt.Chart:
    return (
        chart.configure_view(strokeOpacity=0)
        .configure_axis(gridColor=GRID, domainColor=GRID, tickColor=GRID, labelColor=INK_MUTED, titleColor=INK_MUTED)
        .configure_legend(labelColor=INK_PRIMARY, titleColor=INK_MUTED)
    )


# --- 1.1 Daily calls by source ----------------------------------------------

def daily_calls_line(df: pd.DataFrame) -> alt.Chart:
    d = _label_channels(df, "source")
    return _style(
        alt.Chart(d)
        .mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=45))
        .encode(
            x=alt.X("booking_date:T", title="Booking date"),
            y=alt.Y("bookings:Q", title="Bookings"),
            color=_COLOR,
            tooltip=["booking_date:T", "Channel:N", alt.Tooltip("bookings:Q")],
        )
        .properties(height=340)
    )


# --- 1.2 CPB by channel ------------------------------------------------------

def cpb_bar(df: pd.DataFrame) -> alt.Chart:
    d = _label_channels(df, "channel")
    base = alt.Chart(d).encode(
        x=alt.X("Channel:N", sort=CHANNEL_LABEL_ORDER, title=None),
        y=alt.Y("cpb:Q", title="Cost per booking (USD)"),
    )
    bars = base.mark_bar(cornerRadiusEnd=4).encode(
        color=_COLOR,
        tooltip=["Channel:N", alt.Tooltip("cpb:Q", format="$.2f"),
                 alt.Tooltip("total_bookings:Q"), alt.Tooltip("total_spend:Q", format="$,.0f")],
    )
    labels = base.mark_text(dy=-6, color=INK_PRIMARY).encode(
        text=alt.Text("cpb:Q", format="$.0f")
    )
    return _style((bars + labels).properties(height=340))


# --- 1.3 Bookings trend ------------------------------------------------------

def trend_line(df: pd.DataFrame) -> alt.Chart:
    d = _label_channels(df, "source")
    return _style(
        alt.Chart(d)
        .mark_line(strokeWidth=2)
        .encode(
            x=alt.X("booking_date:T", title="Booking date"),
            y=alt.Y("bookings:Q", title="Bookings / day"),
            color=_COLOR,
            tooltip=["booking_date:T", "Channel:N", "bookings:Q"],
        )
        .properties(height=300)
    )


def cumulative_area(df: pd.DataFrame) -> alt.Chart:
    d = _label_channels(df, "source")
    return _style(
        alt.Chart(d)
        .mark_area(opacity=0.85, stroke="white", strokeWidth=1)
        .encode(
            x=alt.X("booking_date:T", title="Booking date"),
            y=alt.Y("cumulative_bookings:Q", title="Cumulative bookings", stack=True),
            color=_COLOR,
            tooltip=["booking_date:T", "Channel:N", "cumulative_bookings:Q"],
        )
        .properties(height=300)
    )


# --- 1.4 Channel attribution -------------------------------------------------

def attribution_bar(df: pd.DataFrame) -> alt.Chart:
    d = _label_channels(df, "source")
    return _style(
        alt.Chart(d)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            y=alt.Y("Channel:N", sort="-x", title=None),
            x=alt.X("bookings:Q", title="Bookings"),
            color=_COLOR,
            tooltip=["Channel:N", "campaign:N", "bookings:Q",
                     alt.Tooltip("spend:Q", format="$,.0f"), alt.Tooltip("cpb:Q", format="$.2f")],
        )
        .properties(height=260)
    )


# --- 1.5 Volume by time slot -------------------------------------------------

def timeslot_heatmap(df: pd.DataFrame) -> alt.Chart:
    return _style(
        alt.Chart(df)
        .mark_rect()
        .encode(
            x=alt.X("meeting_hour:O", title="Hour of day (ET)"),
            y=alt.Y("meeting_dow:N", sort=DOW_ORDER, title=None),
            color=alt.Color("sum(bookings):Q", title="Bookings",
                            scale=alt.Scale(range=SEQUENTIAL_BLUE)),
            tooltip=["meeting_dow:N", "meeting_hour:O", alt.Tooltip("sum(bookings):Q", title="bookings")],
        )
        .properties(height=280)
    )


def bookings_by_hour(df: pd.DataFrame) -> alt.Chart:
    return _style(
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=3, color=SEQUENTIAL_BLUE[3])
        .encode(
            x=alt.X("meeting_hour:O", title="Hour of day (ET)"),
            y=alt.Y("sum(bookings):Q", title="Bookings"),
            tooltip=["meeting_hour:O", alt.Tooltip("sum(bookings):Q", title="bookings")],
        )
        .properties(height=260)
    )


def bookings_by_dow_donut(df: pd.DataFrame) -> alt.Chart:
    grouped = df.groupby("meeting_dow", as_index=False)["bookings"].sum()
    return _style(
        alt.Chart(grouped)
        .mark_arc(innerRadius=60, stroke="white", strokeWidth=1)
        .encode(
            theta=alt.Theta("bookings:Q", stack=True),
            color=alt.Color("meeting_dow:N", sort=DOW_ORDER, title="Day",
                            scale=alt.Scale(domain=DOW_ORDER, range=CATEGORICAL_PALETTE[:7])),
            tooltip=["meeting_dow:N", "bookings:Q"],
        )
        .properties(height=280)
    )


# --- 1.6 Meeting load per employee ------------------------------------------

def meeting_load_bar(df: pd.DataFrame) -> alt.Chart:
    # Single series (employees) -> one hue, no legend, direct labels.
    base = alt.Chart(df).encode(
        y=alt.Y("host_name:N", sort="-x", title=None),
        x=alt.X("avg_meetings_per_week:Q", title="Avg meetings / week"),
    )
    bars = base.mark_bar(cornerRadiusEnd=4, color=CHANNEL_COLORS["facebook_paid_ads"]).encode(
        tooltip=["host_name:N", alt.Tooltip("avg_meetings_per_week:Q", format=".2f"),
                 "total_meetings:Q", "weeks:Q"],
    )
    labels = base.mark_text(dx=5, align="left", color=INK_PRIMARY).encode(
        text=alt.Text("avg_meetings_per_week:Q", format=".1f")
    )
    return _style((bars + labels).properties(height=320))

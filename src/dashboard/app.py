"""Calendly Marketing Insights — Streamlit dashboard (Phase 5, FR6).

Reads the six Gold metric tables from Athena and renders the visualizations from
`requirements.md`. Run locally:  streamlit run src/dashboard/app.py
(uses your AWS credential chain; on ECS it uses the task role — Phase 6).
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

import athena
import charts
import settings
import queries

st.set_page_config(page_title="Calendly Marketing Insights", page_icon="📅", layout="wide")


@st.cache_data(ttl=settings.QUERY_CACHE_TTL_SECONDS, show_spinner="Querying Athena…")
def _cached_query(sql: str) -> pd.DataFrame:
    return athena.run_query(sql)


def load(sql: str) -> pd.DataFrame:
    """Query Athena, degrading gracefully to an empty frame.

    A freshly-provisioned pipeline (or one whose Gold tables have been purged and
    not yet recomputed) has no `gold_*` tables — the per-tab empty-state message
    then handles it, instead of the whole app erroring.
    """
    try:
        return _cached_query(sql)
    except Exception:  # noqa: BLE001 - missing/empty table -> show the empty state
        return pd.DataFrame()


def _filter_channels(df: pd.DataFrame, col: str, selected_codes: list[str]) -> pd.DataFrame:
    if col in df.columns and selected_codes:
        return df[df[col].isin(selected_codes)]
    return df


def _empty(df: pd.DataFrame) -> bool:
    return df is None or df.empty


st.title("📅 Calendly Marketing Insights")
st.caption(
    "Bookings ⋈ marketing spend across Facebook / YouTube / TikTok paid campaigns — "
    "served from the Gold medallion layer via Athena."
)

# --- Sidebar controls --------------------------------------------------------
with st.sidebar:
    st.header("Controls")
    if st.button("↻ Refresh data", width="stretch"):
        st.cache_data.clear()
        st.rerun()
    label_to_code = {v: k for k, v in settings.CHANNEL_LABELS.items()}
    picked_labels = st.multiselect(
        "Channels",
        options=list(settings.CHANNEL_LABELS.values()),
        default=list(settings.CHANNEL_LABELS.values()),
        help="Filters the charts. Colors stay bound to each channel.",
    )
    picked = [label_to_code[l] for l in picked_labels]
    st.caption(f"DB `{settings.GLUE_DATABASE}` · region `{settings.AWS_REGION}`")

tabs = st.tabs([
    "1.1 Daily calls", "1.2 Cost per booking", "1.3 Bookings trend",
    "1.4 Attribution", "1.5 Time slots", "1.6 Meeting load",
])

# --- 1.1 Daily calls booked by source ---------------------------------------
with tabs[0]:
    st.subheader("Daily calls booked by source")
    df = _filter_channels(load(queries.daily_calls_sql()), "source", picked)
    if _empty(df):
        st.info("No booking data yet — waiting on the live webhook (or run the seed + transforms).")
    else:
        c1, c2 = st.columns(2)
        c1.metric("Total bookings", int(df["bookings"].sum()))
        c2.metric("Days covered", df["booking_date"].nunique())
        st.altair_chart(charts.daily_calls_line(df), width="stretch")
        st.dataframe(df, width="stretch", hide_index=True)

# --- 1.2 Cost per booking by channel ----------------------------------------
with tabs[1]:
    st.subheader("Cost per booking (CPB) by channel")
    df = _filter_channels(load(queries.cpb_sql()), "channel", picked)
    if _empty(df):
        st.info("No CPB data yet.")
    else:
        total_bookings = int(df["total_bookings"].sum())
        total_spend = float(df["total_spend"].sum())
        blended = total_spend / total_bookings if total_bookings else float("nan")
        k1, k2, k3 = st.columns(3)
        k1.metric("Total bookings", total_bookings)
        k2.metric("Total spend", f"${total_spend:,.0f}")
        k3.metric("Blended CPB", f"${blended:,.2f}")
        st.altair_chart(charts.cpb_bar(df), width="stretch")
        st.dataframe(
            df.rename(columns={"total_bookings": "bookings", "total_spend": "spend"}),
            width="stretch", hide_index=True,
        )

# --- 1.3 Bookings trend over time -------------------------------------------
with tabs[2]:
    st.subheader("Bookings trend over time")
    df = _filter_channels(load(queries.trend_sql()), "source", picked)
    if _empty(df):
        st.info("No trend data yet.")
    else:
        left, right = st.columns(2)
        with left:
            st.markdown("**Daily bookings by source**")
            st.altair_chart(charts.trend_line(df), width="stretch")
        with right:
            st.markdown("**Cumulative bookings**")
            st.altair_chart(charts.cumulative_area(df), width="stretch")
        st.dataframe(df, width="stretch", hide_index=True)

# --- 1.4 Channel attribution ------------------------------------------------
with tabs[3]:
    st.subheader("Channel attribution")
    df = _filter_channels(load(queries.attribution_sql()), "source", picked)
    if _empty(df):
        st.info("No attribution data yet.")
    else:
        st.caption("UTM is currently absent, so attribution is channel-level (campaign = channel).")
        st.altair_chart(charts.attribution_bar(df), width="stretch")
        st.dataframe(
            df.rename(columns={"rank": "Rank"}).sort_values("Rank"),
            width="stretch", hide_index=True,
        )

# --- 1.5 Booking volume by time slot ----------------------------------------
with tabs[4]:
    st.subheader("Booking volume by time slot / day of week")
    df = _filter_channels(load(queries.timeslot_sql()), "source", picked)
    if _empty(df):
        st.info("No time-slot data yet.")
    else:
        st.altair_chart(charts.timeslot_heatmap(df), width="stretch")
        left, right = st.columns(2)
        with left:
            st.markdown("**Bookings by hour**")
            st.altair_chart(charts.bookings_by_hour(df), width="stretch")
        with right:
            st.markdown("**Bookings by day of week**")
            st.altair_chart(charts.bookings_by_dow_donut(df), width="stretch")

# --- 1.6 Meeting load per employee ------------------------------------------
with tabs[5]:
    st.subheader("Meeting load per employee")
    df = load(queries.meeting_load_sql())  # employee-grained; no channel filter
    if _empty(df):
        st.info("No meeting-load data yet.")
    else:
        k1, k2, k3 = st.columns(3)
        k1.metric("Total meetings", int(df["total_meetings"].sum()))
        k2.metric("Busiest (avg/wk)", f"{df['avg_meetings_per_week'].max():.1f}")
        k3.metric("Lightest (avg/wk)", f"{df['avg_meetings_per_week'].min():.1f}")
        st.altair_chart(charts.meeting_load_bar(df), width="stretch")
        st.dataframe(df, width="stretch", hide_index=True)

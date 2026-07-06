"""Athena SQL for each of the six metrics (pure — unit tested without a connection).

Each function returns the SQL string for one Gold table. Fully-qualified with the
database so the app needs no `USE`. Kept trivial (Gold already holds the computed
measures); the dashboard only reads + orders for display.
"""

from __future__ import annotations

from settings import GLUE_DATABASE, GOLD


def _t(key: str) -> str:
    return f"{GLUE_DATABASE}.{GOLD[key]}"


def daily_calls_sql() -> str:  # 1.1
    return f"SELECT booking_date, source, bookings FROM {_t('daily_calls')} ORDER BY booking_date, source"


def cpb_sql() -> str:  # 1.2
    return (
        f"SELECT channel, total_bookings, total_spend, cpb "
        f"FROM {_t('cpb')} ORDER BY total_bookings DESC"
    )


def trend_sql() -> str:  # 1.3
    return (
        f"SELECT booking_date, source, bookings, cumulative_bookings, iso_week "
        f"FROM {_t('trend')} ORDER BY booking_date, source"
    )


def attribution_sql() -> str:  # 1.4
    return (
        f"SELECT source, campaign, bookings, spend, cpb, rank "
        f"FROM {_t('attribution')} ORDER BY rank"
    )


def timeslot_sql() -> str:  # 1.5
    return (
        f"SELECT meeting_dow, dow_index, meeting_hour, source, bookings "
        f"FROM {_t('timeslot')}"
    )


def meeting_load_sql() -> str:  # 1.6
    return (
        f"SELECT host_uri, host_name, total_meetings, weeks, avg_meetings_per_week "
        f"FROM {_t('meeting_load')} ORDER BY avg_meetings_per_week DESC"
    )

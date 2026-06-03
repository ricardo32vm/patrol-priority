# -*- coding: utf-8 -*-
"""
temporal_analysis.py  –  PatrolPriority
-----------------------------------------
Analyses crime data across time dimensions:
  - Hourly distribution (24 franjas)
  - Day-of-week distribution
  - Monthly trends
  - Peak detection

Used to populate the temporal charts in the UI and to build
the optional time_filter passed to scoring_engine.compute_scores().
"""

from collections import defaultdict
from datetime import datetime


DAYS_ES = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
MONTHS_ES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun",
             "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


def _parse_datetime(feat, date_field, time_field=None):
    """
    Attempts to parse a datetime from a feature.
    Returns (hour: int | None, weekday: int | None, month: int | None)
    """
    hour = weekday = month = None

    date_val = None
    if date_field:
        try:
            date_val = feat[date_field]
        except KeyError:
            pass

    if date_val is not None:
        date_str = str(date_val)[:19]
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
                    "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
                    "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(date_str, fmt)
                weekday = dt.weekday()   # 0=Monday
                month = dt.month - 1     # 0-indexed
                if len(date_str) > 10:   # has time component
                    hour = dt.hour
                break
            except ValueError:
                continue

    # Separate time field overrides hour
    if time_field and hour is None:
        try:
            t_val = str(feat[time_field])[:5]
            hour = int(t_val[:2])
        except (KeyError, ValueError, TypeError):
            pass

    return hour, weekday, month


def compute_temporal_distribution(
    crime_layer,
    date_field: str = None,
    time_field: str = None,
    type_field: str = None,
    type_filter: list = None,
) -> dict:
    """
    Returns a dict with temporal distributions for charting:

    {
        "hourly":   [count_0h, count_1h, ..., count_23h],   # 24 values
        "weekday":  [count_Mon, ..., count_Sun],             # 7 values
        "monthly":  [count_Jan, ..., count_Dec],             # 12 values
        "peak_hour":    int,
        "peak_weekday": int,
        "peak_month":   int,
        "total":        int,
        "night_ratio":  float,   # crimes between 20:00-06:00 / total
    }
    """
    hourly  = [0] * 24
    weekday = [0] * 7
    monthly = [0] * 12
    total   = 0

    for feat in crime_layer.getFeatures():
        # Type filter
        if type_filter and type_field:
            try:
                if feat[type_field] not in type_filter:
                    continue
            except KeyError:
                pass

        h, wd, mo = _parse_datetime(feat, date_field, time_field)
        total += 1

        if h is not None and 0 <= h < 24:
            hourly[h] += 1
        if wd is not None and 0 <= wd < 7:
            weekday[wd] += 1
        if mo is not None and 0 <= mo < 12:
            monthly[mo] += 1

    # Peak detection
    peak_hour    = hourly.index(max(hourly))    if any(hourly)   else 0
    peak_weekday = weekday.index(max(weekday))  if any(weekday)  else 0
    peak_month   = monthly.index(max(monthly))  if any(monthly)  else 0

    # Night ratio (20:00–06:00)
    night_crimes = sum(hourly[20:]) + sum(hourly[:7])
    night_ratio  = (night_crimes / total) if total > 0 else 0.0

    return {
        "hourly":        hourly,
        "weekday":       weekday,
        "monthly":       monthly,
        "peak_hour":     peak_hour,
        "peak_weekday":  peak_weekday,
        "peak_month":    peak_month,
        "total":         total,
        "night_ratio":   round(night_ratio, 3),
        "days_labels":   DAYS_ES,
        "months_labels": MONTHS_ES,
    }


def suggest_patrol_windows(temporal_data: dict, top_n: int = 3) -> list:
    """
    Returns top_n recommended patrol time windows based on hourly distribution.
    Each window is a dict:
      {"label": "22:00–02:00", "from": 22, "to": 2, "weight": float}
    """
    hourly = temporal_data["hourly"]
    total  = sum(hourly)
    if total == 0:
        return []

    # Score each 4-hour window
    windows = []
    for start in range(0, 24, 2):
        indices = [(start + i) % 24 for i in range(4)]
        count   = sum(hourly[i] for i in indices)
        end     = (start + 4) % 24
        windows.append({
            "label":  f"{start:02d}:00–{end:02d}:00",
            "from":   start,
            "to":     end,
            "count":  count,
            "weight": count / total if total > 0 else 0,
        })

    windows.sort(key=lambda w: w["weight"], reverse=True)
    return windows[:top_n]

"""Firmware-tolerant value parsing for UniFi Mobility."""

from __future__ import annotations

from datetime import UTC, date, datetime, tzinfo
from typing import Any


def as_bool(value: Any) -> bool | None:
    """Convert common UMR boolean representations without truthiness surprises."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on", "enabled", "connected"}:
            return True
        if normalized in {"0", "false", "no", "off", "disabled", "disconnected", ""}:
            return False
    return None


def as_int(value: Any) -> int | None:
    """Convert a numeric UMR value to an integer."""
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def first(data: Any, *keys: str) -> Any:
    """Return the first present value from a firmware-dependent mapping."""
    if not isinstance(data, dict):
        return None
    return next((data[key] for key in keys if data.get(key) is not None), None)


def nested(data: dict[str, Any], section: str, *keys: str) -> Any:
    """Safely read a nested value."""
    value: Any = data.get(section, {})
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def data_usage(data: dict[str, Any]) -> int | None:
    return as_int(first(data.get("medium"), "total_usage", "data_usage", "usage"))


def data_limit(data: dict[str, Any]) -> int | None:
    usage = nested(data, "networks", "data_usage")
    return as_int(first(usage, "limit", "data_limit", "quota"))


def data_remaining(data: dict[str, Any]) -> int | None:
    used, limit = data_usage(data), data_limit(data)
    if used is None or limit is None or limit <= 0:
        return None
    return max(limit - used, 0)


def data_usage_percent(data: dict[str, Any]) -> float | None:
    used, limit = data_usage(data), data_limit(data)
    if used is None or limit is None or limit <= 0:
        return None
    return round(min(used / limit * 100, 100), 1)


def billing_date(
    data: dict[str, Any],
    today: date | None = None,
    timezone: tzinfo | None = None,
) -> date | None:
    """Convert epoch, ISO, or day-of-month billing values to a date."""
    raw = nested(data, "networks", "data_usage", "billing_cycle_date")
    if raw is None:
        return None
    today = today or date.today()
    if isinstance(raw, str) and "-" in raw:
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    numeric = as_int(raw)
    if numeric is None:
        return None
    if numeric > 31:
        try:
            return datetime.fromtimestamp(numeric, UTC).astimezone(timezone).date()
        except (OverflowError, OSError, ValueError):
            return None
    day = numeric
    if day is None or not 1 <= day <= 31:
        return None
    for month_offset in (0, 1):
        month = today.month + month_offset
        year = today.year + (month - 1) // 12
        month = (month - 1) % 12 + 1
        try:
            target = date(year, month, day)
        except ValueError:
            continue
        if target >= today:
            return target
    return None


def days_until_billing(
    data: dict[str, Any],
    today: date | None = None,
    timezone: tzinfo | None = None,
) -> int | None:
    """Calculate calendar days until the next billing date."""
    today = today or date.today()
    target = billing_date(data, today, timezone)
    return max((target - today).days, 0) if target else None


SERVING_LTE = "lte"
SERVING_UMTS = "umts"
SERVING_UNKNOWN = "unknown"
SERVING_CONFLICTING = "conflicting"
SERVING_TECHNOLOGIES = (
    SERVING_LTE,
    SERVING_UMTS,
    SERVING_UNKNOWN,
    SERVING_CONFLICTING,
)

# Explicit registration fields only. ``mode`` is not used: on this firmware it
# can describe a configured allowance rather than the camped cell.
_REGISTRATION_KEYS = (
    "network_type",
    "rat",
    "access_technology",
    "registration_type",
)
_LTE_TOKENS = frozenset({"lte", "eutran", "e-utran", "e-utra", "e_utran", "eutra"})
_UMTS_TOKENS = frozenset({"umts", "wcdma", "w-cdma", "utran", "utra"})

# 3GPP TS 36.101 Table 5.7.3-1. FDD uplink EARFCN is downlink + 18000 for every
# band this modem reports. TDD uses one EARFCN for both directions.
_LTE_FDD_DOWNLINK = (
    (1, 0, 599),
    (2, 600, 1199),
    (3, 1200, 1949),
    (4, 1950, 2399),
    (5, 2400, 2649),
    (7, 2750, 3449),
    (8, 3450, 3799),
    (12, 5010, 5179),
    (13, 5180, 5279),
    (18, 5850, 5999),
    (19, 6000, 6149),
    (20, 6150, 6449),
    (25, 8040, 8689),
    (26, 8690, 9039),
    (28, 9210, 9659),
)
_LTE_FDD_OFFSET = 18000
_LTE_TDD = (
    (34, 36200, 36349),
    (38, 37750, 38249),
    (39, 38250, 38649),
    (40, 38650, 39649),
    (41, 39650, 41589),
)

# 3GPP TS 25.101 primary UARFCN ranges. The duplex offset is DL - UL.
# Additional sparse UARFCNs are omitted: a pair outside the primary range
# stays inconclusive instead of being forced into a band.
_UMTS_FDD = (
    (1, 10562, 10838, 9612, 9888, 950),
    (2, 9662, 9938, 9262, 9538, 400),
    (4, 1537, 1738, 1312, 1513, 225),
    (5, 4357, 4458, 4132, 4233, 225),
    (6, 4387, 4413, 4162, 4188, 225),
    (8, 2937, 3088, 2712, 2863, 225),
    (19, 712, 763, 312, 363, 400),
)
_WCDMA_BANDS = {
    "wcdma-2100": 1,
    "wcdma-pcs-1900": 2,
    "wcdma-1700-us": 4,
    "wcdma-850-us": 5,
    "wcdma-800": 6,
    "wcdma-900": 8,
    "wcdma-850-japan": 19,
}


def infer_serving_technology(data: dict[str, Any]) -> str | None:
    """Return the camped technology only when the available evidence agrees.

    This is an inference, not a modem registration field. It does not read
    configured radio preference, network source, or APN data. ``None`` means
    those inputs are absent; the entity still exists and waits for a later
    poll. A torn band/channel snapshot is ``unknown``, never a conflict.
    """
    return _serving_technology(data)[0]


def serving_technology_attributes(data: dict[str, Any]) -> dict[str, Any]:
    """Return the raw readings used to accept or refuse a technology."""
    return _serving_technology(data)[1]


def _serving_technology(
    data: dict[str, Any],
) -> tuple[str | None, dict[str, Any]]:
    status = data.get("status") if isinstance(data.get("status"), dict) else {}
    lte = status.get("lte") if isinstance(status.get("lte"), dict) else {}
    high = data.get("high") if isinstance(data.get("high"), dict) else {}
    low = data.get("low") if isinstance(data.get("low"), dict) else {}

    registration_raw = first(lte, *_REGISTRATION_KEYS)
    registration = _normalize_technology(registration_raw)
    reported_mode_raw = first(high, "lte_mode") or first(low, "lte_mode")
    reported_mode = _normalize_technology(reported_mode_raw)
    band_raw = lte.get("band")
    band = _parse_band_label(band_raw)
    rx = as_int(high.get("rx_channel"))
    tx = as_int(high.get("tx_channel"))
    channel = _match_channel_pair(rx, tx)

    attributes = {
        "registration": registration_raw,
        "lte_mode": reported_mode_raw,
        "band": band_raw,
        "rx_channel": rx,
        "tx_channel": tx,
        "channel_match": _channel_label(channel),
        "reason": "insufficient",
    }
    if all(
        value is None
        for value in (registration_raw, band_raw, rx, tx, reported_mode_raw)
    ):
        return None, attributes

    # status and high are separate RPCs. A new band with the previous
    # channels, or the reverse, is one torn snapshot — not a conflict.
    if band is not None and channel is not None and band != channel:
        attributes["reason"] = "band_channel_mismatch"
        return SERVING_UNKNOWN, attributes

    agreed = band is not None and channel is not None and band == channel
    if registration is not None and agreed and registration != channel[0]:
        attributes["reason"] = "registration_contradicts_channels"
        return SERVING_CONFLICTING, attributes

    if registration is not None and channel is not None and channel[0] != registration:
        attributes["reason"] = "incomplete_transition"
        return SERVING_UNKNOWN, attributes

    if registration is not None and band is not None and band[0] != registration:
        attributes["reason"] = "registration_band_mismatch"
        return SERVING_UNKNOWN, attributes

    if registration is not None:
        attributes["reason"] = (
            "registration_confirmed" if channel is not None else "registration"
        )
        return registration, attributes

    if band is not None and channel is not None and band == channel:
        attributes["reason"] = (
            "earfcn_matches_band"
            if channel[0] == SERVING_LTE
            else "uarfcn_matches_band"
        )
        return channel[0], attributes

    if reported_mode is not None and not _contradicts(reported_mode, band, channel):
        attributes["reason"] = "reported_mode"
        return reported_mode, attributes

    return SERVING_UNKNOWN, attributes


def _normalize_technology(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    token = value.strip().lower().replace("_", "-")
    if token in _LTE_TOKENS:
        return SERVING_LTE
    if token in _UMTS_TOKENS:
        return SERVING_UMTS
    return None


def _parse_band_label(value: Any) -> tuple[str, int] | None:
    if not isinstance(value, str):
        return None
    label = value.strip().lower().replace("_", "-")
    if label in _WCDMA_BANDS:
        return SERVING_UMTS, _WCDMA_BANDS[label]
    for prefix in ("eutran-", "e-utran-", "b"):
        if label.startswith(prefix) and label.removeprefix(prefix).isdigit():
            return SERVING_LTE, int(label.removeprefix(prefix))
    return None


def _match_channel_pair(rx: int | None, tx: int | None) -> tuple[str, int] | None:
    """Return one technology and band, or nothing if the pair is incomplete."""
    if rx is None or tx is None:
        return None
    lte_band = _lte_fdd_band(rx, tx)
    if lte_band is None and rx == tx:
        lte_band = _lte_tdd_band(rx)
    umts_bands = _umts_bands(rx, tx)
    if lte_band is not None and umts_bands:
        return None
    if lte_band is not None:
        return SERVING_LTE, lte_band
    if len(umts_bands) == 1:
        return SERVING_UMTS, umts_bands[0]
    return None


def _lte_fdd_band(rx: int, tx: int) -> int | None:
    if tx - rx != _LTE_FDD_OFFSET:
        return None
    matches = [band for band, low, high in _LTE_FDD_DOWNLINK if low <= rx <= high]
    return matches[0] if len(matches) == 1 else None


def _lte_tdd_band(channel: int) -> int | None:
    matches = [band for band, low, high in _LTE_TDD if low <= channel <= high]
    return matches[0] if len(matches) == 1 else None


def _umts_bands(rx: int, tx: int) -> tuple[int, ...]:
    return tuple(
        band
        for band, low_dl, high_dl, low_ul, high_ul, offset in _UMTS_FDD
        if low_dl <= rx <= high_dl and low_ul <= tx <= high_ul and rx - tx == offset
    )


def _contradicts(
    technology: str,
    band: tuple[str, int] | None,
    channel: tuple[str, int] | None,
) -> bool:
    if band is not None and band[0] != technology:
        return True
    return channel is not None and channel[0] != technology


def _channel_label(channel: tuple[str, int] | None) -> str | None:
    if channel is None:
        return None
    return f"{channel[0]}-{channel[1]}"

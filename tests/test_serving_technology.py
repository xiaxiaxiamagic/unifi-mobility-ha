"""Regression tests for inferred serving technology.

The original cellular-network-type sensor stays a raw modem field. The new
sensor may say LTE or UMTS only when the evidence in one snapshot agrees.
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path

import pytest

from custom_components.unifi_mobility import parser
from custom_components.unifi_mobility.parser import (
    infer_serving_technology,
    serving_technology_attributes,
)
from custom_components.unifi_mobility.sensor import SENSORS

_INFERENCE_FUNCTIONS = (
    parser.infer_serving_technology,
    parser.serving_technology_attributes,
    parser._serving_technology,
    parser._normalize_technology,
    parser._parse_band_label,
    parser._match_channel_pair,
    parser._lte_fdd_band,
    parser._lte_tdd_band,
    parser._umts_bands,
    parser._contradicts,
    parser._channel_label,
)


def _sample(
    *,
    lte_mode: str | None = None,
    band: str | None = None,
    rx: int | None = None,
    tx: int | None = None,
    registration: dict[str, str] | None = None,
    network_source: str | None = None,
    radio_preference: dict[str, list[str]] | None = None,
) -> dict:
    lte: dict = {}
    if band is not None:
        lte["band"] = band
    if registration:
        lte.update(registration)
    high: dict = {}
    low: dict = {}
    if lte_mode is not None:
        high["lte_mode"] = lte_mode
        low["lte_mode"] = lte_mode
    if rx is not None:
        high["rx_channel"] = rx
    if tx is not None:
        high["tx_channel"] = tx
    if network_source is not None:
        low["network_source"] = network_source
    data: dict = {"high": high, "low": low, "status": {"lte": lte}}
    if radio_preference is not None:
        data["radio_preference"] = radio_preference
    return data


def _network_type(data: dict):
    sensor = next(item for item in SENSORS if item.key == "network_type")
    return sensor.value_fn(data)


def test_inference_source_does_not_read_preference_or_apn() -> None:
    """The inference must not consult configured preference, source, or APN."""
    forbidden = ("radio_preference", "network_source", "apn")
    for function in _INFERENCE_FUNCTIONS:
        source = inspect.getsource(function)
        for word in forbidden:
            assert word not in source


def test_runtime_does_not_touch_radio_preference() -> None:
    class _Guard(dict):
        def get(self, key, default=None):
            if key == "radio_preference":
                raise AssertionError(key)
            return super().get(key, default)

    data = _Guard(
        _sample(
            lte_mode="umts",
            band="eutran-1",
            rx=250,
            tx=18250,
            radio_preference={"mode": ["umts"]},
        )
    )
    assert infer_serving_technology(data) == "lte"


@pytest.mark.parametrize(
    ("band", "rx", "tx"),
    [
        ("eutran-1", 250, 18250),
        ("eutran-7", 2950, 20950),
        ("eutran-3", 1575, 19575),
    ],
)
def test_ultra_earfcn_pairs_are_lte_while_reported_mode_stays_umts(
    band: str, rx: int, tx: int
) -> None:
    data = _sample(
        lte_mode="umts",
        band=band,
        rx=rx,
        tx=tx,
        network_source="4g",
        radio_preference={"mode": ["umts", "lte"], "lte_band": ["AUTO"]},
    )
    assert infer_serving_technology(data) == "lte"
    assert _network_type(data) == "umts"
    assert serving_technology_attributes(data)["reason"] == "earfcn_matches_band"


def test_umts_requires_wcdma_label_and_matching_uarfcn() -> None:
    data = _sample(lte_mode="umts", band="wcdma-2100", rx=10700, tx=9750)
    assert infer_serving_technology(data) == "umts"
    assert serving_technology_attributes(data)["reason"] == "uarfcn_matches_band"


def test_eutran_label_without_channels_does_not_override_umts_mode() -> None:
    data = _sample(lte_mode="umts", band="eutran-1")
    assert infer_serving_technology(data) == "unknown"


def test_network_source_alone_is_not_a_technology() -> None:
    """4G as a WAN label is ignored, so the sensor is not created from it."""
    assert infer_serving_technology(_sample(network_source="4g")) is None


def test_band_transition_is_not_called_lte_or_umts() -> None:
    """A new band label with the previous cell's channels is inconclusive."""
    data = _sample(lte_mode="umts", band="eutran-7", rx=250, tx=18250)
    assert infer_serving_technology(data) == "unknown"
    assert serving_technology_attributes(data)["reason"] == "band_channel_mismatch"


def test_partial_channel_pair_is_unknown() -> None:
    data = _sample(lte_mode="umts", band="eutran-1", rx=250)
    assert infer_serving_technology(data) == "unknown"


def test_torn_band_and_channels_are_not_a_false_conflict() -> None:
    """status and high update separately. Disagreement is inconclusive."""
    data = _sample(
        lte_mode="umts",
        band="eutran-7",
        rx=250,
        tx=18250,
        registration={"rat": "UMTS"},
    )
    assert infer_serving_technology(data) == "unknown"
    assert serving_technology_attributes(data)["reason"] == "band_channel_mismatch"


def test_channels_without_matching_band_do_not_conflict() -> None:
    data = _sample(registration={"rat": "UMTS"}, rx=250, tx=18250)
    assert infer_serving_technology(data) == "unknown"
    assert serving_technology_attributes(data)["reason"] == "incomplete_transition"


def test_registration_contradicted_by_earfcn_is_conflicting() -> None:
    data = _sample(
        lte_mode="umts",
        band="eutran-1",
        rx=250,
        tx=18250,
        registration={"rat": "UMTS"},
    )
    assert infer_serving_technology(data) == "conflicting"
    attributes = serving_technology_attributes(data)
    assert attributes["registration"] == "UMTS"
    assert attributes["channel_match"] == "lte-1"
    assert attributes["lte_mode"] == "umts"
    assert attributes["reason"] == "registration_contradicts_channels"


def test_uncontradicted_registration_remains_available_without_channels() -> None:
    data = _sample(band="B20", registration={"rat": "LTE"})
    assert infer_serving_technology(data) == "lte"
    assert _network_type(data) == "LTE"


def test_english_file_must_carry_serving_technology_when_present() -> None:
    """PR #16 adds translations/en.json. After that merge, copy this key into it.

    strings.json is the source. en.json, once it exists, must match that
    object exactly. Until the file exists this branch stays independent.
    """
    root = Path(__file__).parents[1] / "custom_components" / "unifi_mobility"
    strings = json.loads((root / "strings.json").read_text(encoding="utf-8"))
    chinese = json.loads(
        (root / "translations" / "zh-Hans.json").read_text(encoding="utf-8")
    )
    expected = strings["entity"]["sensor"]["serving_technology"]
    assert set(expected["state"]) == set(
        chinese["entity"]["sensor"]["serving_technology"]["state"]
    )
    english = root / "translations" / "en.json"
    if not english.exists():
        return
    loaded = json.loads(english.read_text(encoding="utf-8"))
    assert loaded["entity"]["sensor"]["serving_technology"] == expected


def test_reported_lte_mode_is_kept_when_nothing_contradicts_it() -> None:
    data = _sample(lte_mode="LTE")
    assert infer_serving_technology(data) == "lte"
    assert serving_technology_attributes(data)["reason"] == "reported_mode"

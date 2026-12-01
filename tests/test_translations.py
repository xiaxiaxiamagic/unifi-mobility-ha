"""Custom integrations load translations/en.json, not strings.json."""

import json
from pathlib import Path

from custom_components.unifi_mobility.binary_sensor import BINARY_SENSORS
from custom_components.unifi_mobility.button import BUTTONS
from custom_components.unifi_mobility.select import SELECTS
from custom_components.unifi_mobility.sensor import SENSORS
from custom_components.unifi_mobility.switch import SWITCHES

COMPONENT = Path(__file__).parents[1] / "custom_components" / "unifi_mobility"
PLATFORMS = {
    "binary_sensor": BINARY_SENSORS,
    "button": BUTTONS,
    "select": SELECTS,
    "sensor": SENSORS,
    "switch": SWITCHES,
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text())


def test_english_translations_match_source_strings() -> None:
    """English runtime strings must be the shipped fallback, not only strings.json."""
    english = _load(COMPONENT / "translations" / "en.json")
    assert english == _load(COMPONENT / "strings.json")
    assert "[%key:" not in json.dumps(english)


def test_entity_translation_keys_have_names() -> None:
    """Every entity translation key needs a name in English and Chinese."""
    english = _load(COMPONENT / "translations" / "en.json")
    chinese = _load(COMPONENT / "translations" / "zh-Hans.json")
    for platform, descriptions in PLATFORMS.items():
        for description in descriptions:
            key = description.translation_key
            assert english["entity"][platform][key]["name"]
            assert chinese["entity"][platform][key]["name"]
            assert set(english["entity"][platform][key]) == set(
                chinese["entity"][platform][key]
            )

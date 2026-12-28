"""Mould risk, an open window without a sensor, and heating compared with the weather."""

from datetime import date, timedelta

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache_with_extra_data,
)

from custom_components.smart_trv.insight import (
    DraftDetector,
    HeatingHistory,
    MoldRisk,
    surface_humidity,
)

from .test_climate import ENTITY, set_trv, trv_calls  # noqa: F401 - fixture
from .test_smart_features import OUTDOOR, SCHEDULE, set_target, setup_room, tick

ROOM = "sensor.stue_temperatur"
HUMIDITY = "sensor.stue_fugt"


def attrs(hass):
    return hass.states.get(ENTITY).attributes


def explanation(hass) -> str:
    return hass.states.get("sensor.stue_status").attributes["explanation"]


def add_humidity_sensor(hass: HomeAssistant, humidity: float) -> None:
    esphome = MockConfigEntry(domain="esphome")
    esphome.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=esphome.entry_id, identifiers={("esphome", "stue")}
    )
    reg = er.async_get(hass)
    reg.async_get_or_create(
        "sensor", "esphome", "t", device_id=device.id, suggested_object_id="stue_temperatur"
    )
    reg.async_get_or_create(
        "sensor", "esphome", "h", device_id=device.id, suggested_object_id="stue_fugt",
        original_device_class="humidity",
    )
    hass.states.async_set(HUMIDITY, str(humidity))


def restore(hass: HomeAssistant, day: float = 21.0, **extra) -> None:
    mock_restore_cache_with_extra_data(
        hass, [(State(ENTITY, "heat", {"day_temperature": day}), extra)]
    )


# ------------------------------------------------------------------- mould


def test_wall_humidity() -> None:
    assert abs(surface_humidity(21, 50, 21) - 50) < 0.01  # no colder outside: same as the room
    assert 70 < surface_humidity(21, 50, 0) < 78
    assert surface_humidity(17, 60, 0) > 80  # a cold room is worse, at the same humidity
    assert surface_humidity(21, 90, -10) == 100  # wet


def test_mould_risk_needs_a_week_and_ignores_a_shower() -> None:
    mold = MoldRisk()
    for _ in range(6 * 48):
        mold.observe(20, 65, 0, 0.5)
    assert mold.risk is False  # not a full week yet
    for _ in range(48):
        mold.observe(20, 65, 0, 0.5)
    assert mold.risk is True
    for _ in range(14 * 48):
        mold.observe(21, 40, 0, 0.5)
    assert mold.risk is False

    before = mold.average
    for _ in range(2):  # an hour's shower on a dry day
        mold.observe(22, 90, 0, 0.5)
    assert mold.risk is False and mold.average < before + 1


def test_one_damp_day_is_no_mould_risk() -> None:
    mold = MoldRisk()
    for _ in range(7 * 48):
        mold.observe(21, 45, 5, 0.5)
    for _ in range(48):
        mold.observe(21, 65, 5, 0.5)
    assert mold.risk is False


def test_verdict_from_a_single_day_is_dropped() -> None:
    """0.14.0 warned after a day, in every room of a normal house: gone after the update."""
    mold = MoldRisk()
    mold.load({"average": 86.0, "hours": 24.0, "risk": True})
    assert mold.risk is False
    mold.observe(21, 65, 6, 0.5)
    assert mold.risk is False and mold.average > 80


async def test_mould_risk_warns_and_halves_the_night_setback(hass: HomeAssistant, trv_calls, freezer) -> None:  # noqa: F811
    restore(hass, mold={"average": 84.0, "hours": 167.0, "risk": False})
    add_humidity_sensor(hass, 68)
    hass.states.async_set(OUTDOOR, "0")
    hass.states.async_set(SCHEDULE, "on")
    await setup_room(hass, night_entity=SCHEDULE, outdoor_sensor=OUTDOOR, preheat=False, room="19.5")
    assert attrs(hass)["temperature"] == 19  # default night temperature
    assert hass.states.get("binary_sensor.stue_mold_risk").state == "off"
    for _ in range(3):
        await tick(hass, freezer, 30)
    assert hass.states.get("binary_sensor.stue_mold_risk").state == "on"
    assert float(hass.states.get("sensor.stue_wall_humidity").state) >= 80
    assert "⚠️ Skimmelrisiko: rummet måler 68 % fugt nu. Inde ved" in explanation(hass)
    assert "hævet fra 19,0 °C" in explanation(hass)
    assert attrs(hass)["temperature"] == 20  # halfway between 19 and 21

    # Turning the thermostat wins for the rest of the night...
    await set_target(hass, 18.5)
    assert attrs(hass)["temperature"] == 18.5
    hass.states.async_set(SCHEDULE, "off")
    await hass.async_block_till_done()
    assert attrs(hass)["temperature"] == 21
    hass.states.async_set(SCHEDULE, "on")  # ...but not the next one
    await hass.async_block_till_done()
    assert attrs(hass)["temperature"] == 20


async def test_mould_protection_can_be_turned_off(hass: HomeAssistant, trv_calls, freezer) -> None:  # noqa: F811
    restore(hass, mold={"average": 90.0, "hours": 168.0, "risk": True})
    add_humidity_sensor(hass, 75)
    hass.states.async_set(OUTDOOR, "0")
    hass.states.async_set(SCHEDULE, "on")
    await setup_room(hass, night_entity=SCHEDULE, outdoor_sensor=OUTDOOR, mold_protection=False)
    assert attrs(hass)["temperature"] == 19
    assert "⚠️ Skimmelrisiko" in explanation(hass)  # still warns, and survived the restart


async def test_no_mould_entities_without_humidity(hass: HomeAssistant, trv_calls) -> None:  # noqa: F811
    hass.states.async_set(OUTDOOR, "0")
    await setup_room(hass, outdoor_sensor=OUTDOOR)
    assert hass.states.get("binary_sensor.stue_mold_risk").state == "unavailable"


# ------------------------------------------------------------------- open window


def test_draft_detector() -> None:
    draft = DraftDetector()
    for k in range(24):  # cooling 0.5 °C/h with the valve shut: a cold night, not a window
        draft.observe(k / 12, 21 - 0.5 * k / 12)
    assert not draft.open
    draft.observe(2.0, 19.3)
    assert draft.open
    draft.observe(2.1, 18.5)
    assert draft.open
    draft.observe(2.2, 18.7)  # warming again: shut
    assert not draft.open

    draft.observe(3.0, 21.0)
    draft.observe(3.1, 20.0, ignore=True)  # cooling back after a shower
    assert not draft.open


async def test_sudden_drop_turns_the_trvs_off(hass: HomeAssistant, trv_calls, freezer) -> None:  # noqa: F811
    await setup_room(hass, windows=[])
    await tick(hass, freezer)
    hass.states.async_set(ROOM, "20.7")
    await tick(hass, freezer)
    assert attrs(hass)["window_open"] is True and attrs(hass)["hvac_action"] == "off"
    assert trv_calls[-1] == ("set_hvac_mode", "climate.tv02_stue", {"hvac_mode": "off"})
    assert explanation(hass).startswith("🪟 Temperaturen faldt hurtigt")

    set_trv(hass, state="off")
    hass.states.async_set(ROOM, "20.4")
    await tick(hass, freezer)
    assert attrs(hass)["window_open"] is True
    hass.states.async_set(ROOM, "20.7")  # closed: the walls warm the air again
    await tick(hass, freezer)
    assert attrs(hass)["window_open"] is False
    assert ("set_hvac_mode", "climate.tv02_stue", {"hvac_mode": "heat"}) in trv_calls


async def test_guessed_window_heats_again_after_half_an_hour(hass: HomeAssistant, trv_calls, freezer) -> None:  # noqa: F811
    await setup_room(hass, windows=[])
    await tick(hass, freezer)
    hass.states.async_set(ROOM, "20.5")
    await tick(hass, freezer)
    assert attrs(hass)["window_open"] is True
    for _ in range(6):
        await tick(hass, freezer)
    assert attrs(hass)["window_open"] is False


async def test_no_guessing_with_a_window_sensor_mild_weather_or_turned_off(hass: HomeAssistant, trv_calls, freezer) -> None:  # noqa: F811
    hass.states.async_set(OUTDOOR, "18")
    for extra in ({}, {"windows": [], "outdoor_sensor": OUTDOOR}, {"windows": [], "window_detection": False}):
        entry = await setup_room(hass, **extra)
        await tick(hass, freezer)
        hass.states.async_set(ROOM, "20.5")
        await tick(hass, freezer)
        assert attrs(hass)["window_open"] is False, extra
        assert await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()


# ------------------------------------------------------------------- heating vs the weather


def history(heat, last_week=1.0, inactive=(), start=date(2026, 1, 1), days=36) -> HeatingHistory:
    h = HeatingHistory()
    for k in range(days):
        out = -2 + (k * 7) % 11  # -2..8 °C
        hours = heat(out) * (last_week if k >= days - 8 else 1.0)
        for _ in range(24):
            h.observe((start + timedelta(days=k)).isoformat(), 1.0, (hours / 24,) * 2, out, k in inactive)
    return h


def test_colder_weather_is_not_using_more() -> None:
    percent, _ = history(lambda out: 0.5 * (19 - out)).compare()
    assert abs(percent) < 3


def test_using_more_for_the_weather_is_noticed() -> None:
    more = history(lambda out: 0.5 * (19 - out), last_week=1.5)
    assert 40 < more.uses_more() < 60
    less = history(lambda out: 0.5 * (19 - out), last_week=0.8)
    assert -25 < less.compare()[0] < -15 and less.uses_more() is None


def test_bands_that_disagree_say_nothing() -> None:
    h = history(lambda out: 0.5 * (19 - out))
    for day in h.days[-7:]:
        day[2] *= 0.9
        day[3] *= 1.5  # only the wide guess says more, e.g. a new night setback
    assert h.compare() == (0.0, 0.0) and h.uses_more() is None


def test_holiday_and_short_history_do_not_count() -> None:
    away = history(lambda out: 0.5 * (19 - out), inactive=range(10, 20))
    assert len(away.days) == 25
    assert history(lambda out: 5.0, days=12).compare() is None  # too few days to compare with
    assert history(lambda out: 0.0).compare() is None  # no heat needed


async def test_using_more_shows_in_the_room_and_survives_a_restart(hass: HomeAssistant, trv_calls, freezer) -> None:  # noqa: F811
    today = dt_util.as_local(dt_util.utcnow()).date()
    data = history(lambda out: 0.5 * (19 - out), last_week=1.5, start=today - timedelta(days=35)).to_dict()
    restore(hass, heating_history=data)
    hass.states.async_set(OUTDOOR, "0")
    await setup_room(hass, outdoor_sensor=OUTDOOR)
    assert 40 <= float(hass.states.get("sensor.stue_heating_vs_normal").state) <= 60
    assert "mere varme end normalt for vejret" in explanation(hass)
    saved = hass.data["restore_state"].entities[ENTITY].extra_restore_state_data.as_dict()
    assert len(saved["heating_history"]["days"]) == len(data["days"])


async def test_unknown_until_there_is_enough_history(hass: HomeAssistant, trv_calls, freezer) -> None:  # noqa: F811
    hass.states.async_set(OUTDOOR, "0")
    await setup_room(hass, outdoor_sensor=OUTDOOR)
    await tick(hass, freezer)
    assert hass.states.get("sensor.stue_heating_vs_normal").state == "unknown"

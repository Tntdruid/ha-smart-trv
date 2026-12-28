"""The 21-22 Oct case: TRV asked for full heat all night, but the radiator stays cold."""

from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.smart_trv.controller import PIController

from .test_climate import ENTITY, set_trv, setup_entry, trv_calls  # noqa: F401 - fixture


def test_no_learning_while_valve_is_fully_open() -> None:
    pi = PIController(kp=3.0, ki=1.0, max_boost=6.0, max_cut=3.0)
    for _ in range(12 * 8):  # 8 hours, 5 min steps; TRV reads 21 (cold radiator), room 21.5
        pi.update(22.0, 21.5, 5 / 60, trv_temp=21.0)
    assert pi.valve_saturated
    assert pi.integral == 0.0

    # Same night without the TRV reading: the old behaviour winds up.
    old = PIController(kp=3.0, ki=1.0, max_boost=6.0, max_cut=3.0)
    for _ in range(12 * 8):
        old.update(22.0, 21.5, 5 / 60)
    assert old.integral > 2


def test_still_learns_when_trv_is_regulating() -> None:
    pi = PIController(kp=3.0, ki=1.0, max_boost=6.0, max_cut=3.0)
    for _ in range(12 * 2):  # TRV reads close to its setpoint: valve is part open, keep learning
        pi.update(22.0, 21.7, 5 / 60, trv_temp=23.5)
    assert not pi.valve_saturated
    assert pi.integral > 0.5


async def test_warns_when_radiator_stays_cold(hass: HomeAssistant, trv_calls, freezer) -> None:  # noqa: F811
    await setup_entry(hass)
    set_trv(hass, local=21.0)
    hass.states.async_set("sensor.stue_temperatur", "21.5")
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": ENTITY, "temperature": 22.0}, blocking=True
    )
    await hass.async_block_till_done()
    start = float(hass.states.get("sensor.stue_integral").state)

    for k in range(30):  # 2.5 hours, and the room slowly cools
        hass.states.async_set("sensor.stue_temperatur", f"{21.5 - 0.02 * k:.2f}")
        freezer.tick(timedelta(minutes=5))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()

    explanation = hass.states.get("sensor.stue_status").attributes["explanation"]
    assert "radiatoren er nok kold" in explanation
    assert float(hass.states.get("sensor.stue_integral").state) == start  # didn't wind up


def test_valve_position_decides_when_reported() -> None:
    """Alrum/Stue, 30 Oct: lukewarm radiator, TRV only ~1 °C above the room while its valve is
    part open. With the TRV's own position Smart TRV keeps learning; at 100 % it stops."""
    pi = PIController(kp=3.0, ki=1.0, max_boost=6.0, max_cut=3.0)
    for _ in range(24):
        pi.update(21.5, 21.2, 5 / 60, trv_temp=19.0, valve_position=40)  # far below, but only 40 %
    assert not pi.valve_saturated and pi.integral > 0.3

    frozen = pi.integral
    for _ in range(24):
        pi.update(21.5, 21.2, 5 / 60, trv_temp=22.0, valve_position=100)  # really fully open
    assert pi.valve_saturated and pi.integral == frozen


def test_lukewarm_trv_without_position_keeps_learning() -> None:
    """Without a position: setpoint 1.3 °C above the TRV reading is not 'fully open' any more."""
    pi = PIController(kp=3.0, ki=1.0, max_boost=6.0, max_cut=3.0)
    for _ in range(24):
        pi.update(21.5, 21.2, 5 / 60, trv_temp=21.6)  # setpoint ~22.4 -> 0.8-1.3 above
    assert not pi.valve_saturated and pi.integral > 0.3


async def test_trv_in_cold_air_warming_up_is_not_a_cold_radiator(hass: HomeAssistant, trv_calls, freezer) -> None:  # noqa: F811
    """A TRV under a window reads below the room even on a hot radiator; its reading still rises."""
    await setup_entry(hass)
    set_trv(hass, local=19.5)
    hass.states.async_set("sensor.stue_temperatur", "21.5")
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": ENTITY, "temperature": 22.0}, blocking=True
    )
    await hass.async_block_till_done()
    for k in range(30):  # 2.5 hours, TRV warms from 19.5 to 20.7 while still below the room
        set_trv(hass, local=19.5 + 0.04 * k, setpoint=27.0)
        freezer.tick(timedelta(minutes=5))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
    assert "radiatoren er nok kold" not in hass.states.get("sensor.stue_status").attributes["explanation"]


async def full_open_for(hass, freezer, hours: float, room: float, target: float) -> str:
    """The valve fully open with a steady room and TRV reading; returns the explanation."""
    await setup_entry(hass)
    set_trv(hass, local=21.0)
    hass.states.async_set("sensor.stue_temperatur", str(room))
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": ENTITY, "temperature": target}, blocking=True
    )
    await hass.async_block_till_done()
    for _ in range(int(hours * 12)):
        freezer.tick(timedelta(minutes=5))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
    assert hass.states.get(ENTITY).attributes["trv_setpoint"] >= 23  # really fully open
    return hass.states.get("sensor.stue_status").attributes["explanation"]


async def test_radiator_that_was_already_warm_is_not_cold(hass: HomeAssistant, trv_calls, freezer) -> None:  # noqa: F811
    """Køkken, 28 Dec: open 10.5 h, TRV 21.0 all along, room steady at 21.1 of 21.5, radiator warm."""
    assert "radiatoren er nok kold" not in await full_open_for(hass, freezer, 10.5, 21.1, 21.7)


async def test_room_stuck_far_below_the_target_still_warns(hass: HomeAssistant, trv_calls, freezer) -> None:  # noqa: F811
    assert "radiatoren er nok kold" in await full_open_for(hass, freezer, 2.5, 20.5, 22.0)

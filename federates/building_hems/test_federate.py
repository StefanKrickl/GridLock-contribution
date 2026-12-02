"""The HEMS federate without a HELICS federation: keys, settings and one round of talk.

Needs cosim-toolbox and helics, so it runs in the image's `test` stage and is skipped
on a bare host.
"""

import json

import pytest

pytest.importorskip("cosim_toolbox")

from contract import BatteryState, EnvelopeState, to_json  # noqa: E402
from main import HemsFederate, report_record, settings_from_document  # noqa: E402
from adapters import HelicsIn, HelicsOut  # noqa: E402
from hems import Hems, Report  # noqa: E402
from strategy import BandStrategy  # noqa: E402

ENVELOPE_KEY = "g/hems_6/envelope_state"
BATTERY_KEY = "g/battery_6/state"
REQUEST_KEY = "g/hems_6/request"
LOAD_KEY = "g/load_6/active_power"
REACTIVE_KEY = "g/load_6/reactive_power"
STATE_KEY = "g/hems_6/state"


def _federate(iterate: bool = True) -> HemsFederate:
    """A HEMS wired to plain dicts instead of HELICS, band 350..350 W."""
    federate = HemsFederate("g.hems_6")
    federate.period = 3600
    federate.iterate = iterate
    federate.granted_time = 0
    federate.data_from_federation = {"inputs": {ENVELOPE_KEY: None, BATTERY_KEY: None}}
    federate.data_to_federation = {
        "publications": {
            LOAD_KEY: None,
            REACTIVE_KEY: None,
            REQUEST_KEY: None,
            STATE_KEY: None,
        }
    }
    federate.load_key, federate.reactive_power_key = LOAD_KEY, REACTIVE_KEY
    federate.state_key = STATE_KEY
    federate.hems = Hems(
        BandStrategy(350, 350),
        HelicsIn(federate._inputs, ENVELOPE_KEY, EnvelopeState),
        HelicsIn(federate._inputs, BATTERY_KEY, BatteryState),
        HelicsOut(federate._publications, REQUEST_KEY),
    )
    return federate


def test_settings_need_a_strategy_and_a_real_bool() -> None:
    settings = settings_from_document("h", {"strategy": {"name": "band"}})
    assert settings.iterate is True

    with pytest.raises(ValueError, match="strategy"):
        settings_from_document("h", {})
    with pytest.raises(ValueError, match="iterate"):
        settings_from_document("h", {"strategy": {"name": "band"}, "iterate": "no"})


def test_find_key_takes_exactly_one_match() -> None:
    federate = HemsFederate("g.hems_6")
    keys = {LOAD_KEY: 0, REACTIVE_KEY: 0}

    assert federate.find_key(keys, "active_power") == LOAD_KEY
    with pytest.raises(ValueError, match="exactly one"):
        federate.find_key(keys, "request")
    with pytest.raises(ValueError, match="exactly one"):
        federate.find_key(keys, "power")  # the suffix must start after a '/'


def test_a_round_asks_the_battery_and_tells_the_grid_the_sum() -> None:
    federate = _federate()
    inputs = federate.data_from_federation["inputs"]
    publications = federate.data_to_federation["publications"]
    federate.begin_step()

    inputs[ENVELOPE_KEY] = to_json(EnvelopeState(0.0, 1000.0, 20.0, 80.0))
    federate.update_internal_model()
    # Round 0: no battery answer yet. It asks for -650 W and reports the house alone.
    assert publications[REQUEST_KEY] == -650.0
    assert publications[LOAD_KEY] == 1000.0
    assert publications[REACTIVE_KEY] == 80.0

    inputs[BATTERY_KEY] = to_json(BatteryState(0.0, -650.0, -650.0, 0.4, 900, 800))
    publications[REQUEST_KEY] = None  # what `publish_once` does after sending
    federate.update_internal_model()
    # Round 1: the battery answered this step to this request. Settled, no new request.
    assert publications[LOAD_KEY] == pytest.approx(350.0)
    assert publications[REQUEST_KEY] is None
    record = json.loads(publications[STATE_KEY])
    assert record["hems"] == {"settled": True, "rounds": 2, "mode": "iterate"}
    assert record["loads_w"] == {
        "house": 1000.0,
        "battery": -650.0,
        "grid_total": 350.0,
    }


def test_a_stale_battery_answer_is_not_settled() -> None:
    federate = _federate(iterate=False)
    federate.granted_time = 3600
    inputs = federate.data_from_federation["inputs"]
    federate.begin_step()
    inputs[ENVELOPE_KEY] = to_json(EnvelopeState(3600.0, 1000.0, 20.0))
    inputs[BATTERY_KEY] = to_json(BatteryState(0.0, 0.0, 0.0, 0.5, 900, 800))

    federate.update_internal_model()

    assert federate.hems is not None and federate.hems.settled is False
    record = json.loads(federate.data_to_federation["publications"][STATE_KEY])
    assert record["hems"]["mode"] == "lag"


def test_report_record_has_the_house_federate_envelope() -> None:
    report = Report(3600.0, 350.0, 1000.0, -650.0, True, 2)
    record = report_record(report, "hems_6", 3600, 80.0, None, None, True)

    assert record["grid_exchange"]["total_load_w"] == 350.0
    assert record["battery"]["soc"] is None

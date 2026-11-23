"""The messages the HEMS and its devices exchange: the device contract, in code.

Sign convention everywhere: positive power = consumption (a battery charging counts
as consumption). Every state carries `time`, the simulation time it was made for, so
a reader can tell how old it is.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class EnvelopeState:
    """What the house (the thermal envelope) reports for one step."""

    time: float
    house_load_w: float  # the house's own power, without the battery
    indoor_c: float


@dataclass(frozen=True)
class BatteryState:
    """What the battery did in one step, and what it could still do."""

    time: float
    requested_w: float  # the request this answers, echoed back so the sender can check
    power_w: float  # what really flowed; the request cut to the limits
    soc: float  # 0 to 1, after the step
    max_charge_w: float  # most it could take in the next step
    max_discharge_w: float  # most it could give in the next step, as a positive number


@dataclass(frozen=True)
class Commands:
    """What a strategy asks the devices to do."""

    battery_request_w: float  # positive charges, negative discharges

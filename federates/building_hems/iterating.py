"""A CST federate that settles a same-step exchange with another federate by iterating.

CST's time loop asks HELICS for the next time and gets one answer. That cannot close a
loop between two federates inside one step: whoever runs first reads the other's value
from the step before. This subclass asks for the next time *iteratively*. HELICS then
grants the same time again while any federate has published something new at it, and
only moves on once the exchange has stopped changing.

A federate built on it provides two things:

- `begin_step()`, run once when a new time is granted: advance the model, commit what
  the last iteration of the previous step settled on.
- `update_internal_model()`, run on every iteration, including the first: read the
  inputs, publish. It has to be a function of the inputs and the state `begin_step`
  left, so running it again with the other side's new value gives the settled answer.

Publications go out on every iteration, but are logged once, with the values of the
last iteration, so the results database holds one row per federate and time.

A value that asks something of the other side (a request) must go out once per step,
or the other side would answer it again and the iteration would never end. Name such
keys in `publish_once`: they are sent when set and cleared afterwards, and are still
logged at the end of the step.

With `iterate = False` the same loop runs on plain HELICS time requests: one round per
step, and a value another federate publishes at the same time arrives one step late.
That is the lag the HEMS playground (`playground/play.py --mode lag`) shows, in the real stack.

This file lives here, in `federates/building_hems/`. The other federate images take it
with `COPY --from=hems iterating.py` (a Compose additional context, like
`grid_files.py` for infdb), so there is one copy.
"""

from __future__ import annotations

import helics as h
from cosim_toolbox.sims import Federate


class IteratingFederate(Federate):
    """A `Federate` whose time steps iterate until the federation stops changing."""

    def __init__(self, federate_name: str):
        """Bind to a federate name; HELICS objects are made in `create_federate`."""
        super().__init__(federate_name)
        self.publish_once: set[str] = set()
        # False: plain HELICS time requests, one round per step (see the module doc).
        self.iterate = True
        # What went out in the current step, and the time it is not yet logged for.
        self._sent: dict[str, object] = {}
        self._unlogged_time: float | None = None

    def find_key(self, keys: object, suffix: str) -> str:
        """The one registered key ending in `suffix`.

        Keys are discovered from the CST federation config rather than built, since
        composegen derives the HELICS key names from the experiment tree.
        """
        matches = [k for k in keys if k == suffix or k.endswith(f"/{suffix}")]  # type: ignore[attr-defined]
        if len(matches) != 1:
            raise ValueError(
                f"'{self.federate_name}' needs exactly one key ending in '{suffix}', "
                f"found {matches} among {list(keys)}"  # type: ignore[call-overload]
            )
        return matches[0]

    def begin_step(self) -> None:
        """Called once per granted time, before the first `update_internal_model`."""

    def enter_executing_mode(self) -> None:
        """Enter executing mode, which grants time 0 and starts that step."""
        super().enter_executing_mode()
        self.begin_step()

    def on_enter_executing_mode(self) -> None:
        """Publish the first iteration of t=0, before the first time step."""
        self.update_internal_model()
        self._publish()

    def simulate_next_step(self) -> None:
        """Ask for the next time; a grant of the current one means iterate again."""
        status_time, status = self._request_next_time()
        if status == h.HELICS_ITERATION_RESULT_NEXT_STEP:
            self.log_publications()
            self.granted_time = status_time
            self.get_data_from_federation()
            self.begin_step()
        else:
            self.get_data_from_federation()
        self.update_internal_model()
        self._publish()

    def _request_next_time(self) -> tuple[float, int]:
        """The granted time and whether it is a new step or another round of this one."""
        next_time = self.granted_time + self.period
        if not self.iterate:
            return (
                self.hfed.request_time(next_time),
                h.HELICS_ITERATION_RESULT_NEXT_STEP,
            )
        return self.hfed.request_time_iterative(
            next_time, h.HELICS_ITERATION_REQUEST_ITERATE_IF_NEEDED
        )

    def _publish(self) -> None:
        """Send the queued values to HELICS without logging them yet."""
        publications = self.data_to_federation["publications"]
        for key, value in publications.items():
            if value is None:
                continue
            self.hfed.get_publication_by_name(key).publish(value)
            self._sent[key] = value
            if key in self.publish_once:
                publications[key] = None
        self._unlogged_time = self.granted_time

    def log_publications(self) -> None:
        """Log the values last published, at the time they were published for."""
        if self._unlogged_time is None:
            return
        for key, value in self._sent.items():
            tags = self.pubs[key].get("tags", {})
            if tags.get("logger", "maybe") == "yes" or (
                tags.get("logger", "maybe") == "maybe" and self.fed_collect != "no"
            ):
                self.write_to_logger(
                    self.federate_name,
                    key,
                    value,
                    table=f"hdt_{self.pubs[key]['type'].lower()}",
                    message_time=self._unlogged_time,
                )
        self._unlogged_time = None

    def destroy_federate(self) -> None:
        """Log the last step, which no later grant would have logged, then leave."""
        self.log_publications()
        super().destroy_federate()

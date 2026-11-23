# building_hems: the HEMS idea in plain Python

A playground, no HELICS, no Docker. It shows the structure the federates will have:

```
envelope ──state──► HEMS ──request──► battery
   (house)            ▲  │               │
                      └──┴───state───────┘      HEMS ──total──► grid
```

- **The HEMS is the only role that talks to the grid.** It reads the devices, asks its
  strategy what to do, sends the commands, checks the answers, and reports house +
  battery as one number.
- **A strategy is the part you swap.** `strategy.py` has the rule of OCHRE's aggregator
  (`BandStrategy`): keep the meter inside a band.
- **A device is anything with the contract's messages** (`contract.py`). `devices.py`
  has stand-ins; OCHRE's Battery or a lab battery are further implementations.
- **A `Link` is a HELICS publication.** `delay=1` is the case where the reader sees the
  step before; that is where delays in the real simulation come from.

```
python play.py                      # settle inside each step (iterate)
python play.py --mode lag           # one round per step, every link one step behind
python play.py --target 500 --quiet # summary table only
pytest -q
```

Read the trace top to bottom. `lag=3600s STALE` marks data that is one step old; the
`settle` line says whether the HEMS got an answer to its current request (`ack=OK`),
and `report` is what the grid gets.

| File | What it holds |
|---|---|
| `contract.py` | the messages (`EnvelopeState`, `BatteryState`, `Commands`) |
| `strategy.py` | `Strategy` and `BandStrategy` |
| `devices.py` | `Envelope` and `Battery` stand-ins |
| `link.py` | `Link(delay)` |
| `hems.py` | `Hems.turn` (one round) and `Hems.report` |
| `steplog.py` | the one trace line format |
| `play.py` | runs a day; `run()` is also what the tests use |

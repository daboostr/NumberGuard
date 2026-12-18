# NumberGuard accelerator

Private, synthetic-only carrier operations demo package. It contains a
configurable simulated carrier event stream and a local operations dashboard.
It is an accelerator scaffold, not a production fraud-control service.

## Run locally

Requirements: Python 3.12 or later. The application uses the Python standard
library and SQLite; it has no external package or cloud-service dependency.

```powershell
python -m numberguard.app
```

The application binds to localhost by default. The dashboard will expose
start/stop controls, synthetic line states, risk evidence, and a live event
queue. See [deployment and safety notes](deploy/README.md) before running it
outside a local development machine. If selecting an explicit database path,
use a non-synchronized directory; do not put SQLite state in this checkout.

## Verify

```powershell
python -m unittest discover -s tests -v
python scripts\validate_contract_vectors.py
```

The simulator defaults to a 50-minute run and can be set from 1 to 60 minutes
in the dashboard. The accelerated one-minute run is suitable for a demo; its
event schedule and risk correlation remain synthetic.

## Synthetic-data boundary

- The only phone numbers and identities are generated demo fixtures in the
  reserved 555-0100 range.
- SIM-swap and port-out events are simulated; no carrier, bank, customer,
  Foundry agent, Contact Center, voice biometric, or notification integration
  is made by this package.
- Risk scores and insider-collusion correlations are deterministic demo
  signals. They do not grant, authorize, or execute a carrier operation.
- Do not add real subscriber data, secrets, tenant identifiers, or production
  credentials to this repository or local database.

## Relationship to the capstone

The detailed product story and shared transaction-policy contract remain in
the private [AMA-Capstone repository](https://github.com/daboostr/AMA-Capstone).
This repository contains only the reusable simulator/dashboard package, not a
copy of that capstone narrative.

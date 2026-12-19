# NumberGuard accelerator

Private, synthetic-only carrier operations demo package. It contains a
configurable simulated carrier event stream and a local operations dashboard.
It is an accelerator scaffold, not a production fraud-control service.

## Run locally

Requirements: Python 3.12 or later. Offline mode uses the Python standard
library and SQLite; it has no cloud-service dependency.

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

On 2026-12-18, a local dashboard run using the Azure CLI sign-in delivered one
generated synthetic insider-access event to all four deployed agents. The
dashboard displayed four completed, event-linked advisory responses. These
model calls may incur charges. This check did not establish end-to-end voice
enrollment, customer portal integration, or production readiness.

On the same date, a separate direct Foundry invocation used a generated
high-risk SIM-swap event and its related synthetic insider event: all four
pinned agents returned completed responses. No calls or carrier actions were
performed. This was not a hosted-dashboard or managed-identity verification.

The separate cloud dashboard uses the Azure Table stream, scheduler and outbox.
Its deployment evidence and outstanding recovery limitations are documented in
[deployment notes](deploy/README.md); the local dashboard continues to use SQLite.

The simulator defaults to a 50-minute run and can be set from 1 to 60 minutes
in the dashboard. The accelerated one-minute run is suitable for a demo; its
event schedule and risk correlation remain synthetic.

## Optional Foundry activity

This mode sends synthetic event summaries to existing prompt agents and can
incur model charges. It is **off by default**; enabling it is explicit consent
for this transmission. It does not create or modify any Azure resources.
Choose one authorized token source:

- `--foundry-auth az-accounts` (the default): install Az.Accounts and use its
  existing `Connect-AzAccount` context in PowerShell 7.
- `--foundry-auth azure-cli`: install Azure CLI and use its existing `az login`
  context, including the correct account and subscription. The application
  uses a noninteractive `az account get-access-token` for
  `https://ai.azure.com` through PowerShell 7, which must also be installed.
- `--foundry-auth managed-identity`: install the optional dependencies in
  `deploy/requirements-managed-identity.txt` and run on an Azure host with an
  appropriately scoped managed identity. This uses only
  `ManagedIdentityCredential`, without developer-credential fallback. See the
  deployment notes for the scope of the hosted managed-identity verification.

No option initiates sign-in or falls back to another. The application
does not put tokens in arguments, logs, or its files; Azure CLI and Az.Accounts
manage their own sign-in caches. Credentials are held in memory and refreshed
after five minutes. If access or token retrieval fails, event outcomes show an
unavailable diagnostic; no event is sent using another credential. No tenant
is hardcoded. Grant only the project permissions needed for reading the pinned
agents and invoking them.

```powershell
$env:NUMBERGUARD_FOUNDRY_ENDPOINT = 'https://<your-resource>.services.ai.azure.com/api/projects/<your-project>'
python -m numberguard.app --foundry --foundry-auth azure-cli
```

Open `http://127.0.0.1:8000/` and start a synthetic run. This opt-in can
incur model charges as described below. To retain the Az.Accounts behavior,
use `--foundry-auth az-accounts` or omit `--foundry-auth`.

By default the pinned agents are `numberguard-authentication:1`,
`numberguard-social-engineering:1`, `numberguard-insider-collusion:1`, and
`numberguard-customer-alert:1`. Override each using, for example,
`--foundry-authentication-agent` and `--foundry-authentication-version`;
`python -m numberguard.app --help` lists the other options. Environment
variables follow `NUMBERGUARD_FOUNDRY_<ROLE>_AGENT` and
`NUMBERGUARD_FOUNDRY_<ROLE>_VERSION`, with hyphens replaced by underscores.
The endpoint must be an HTTPS Foundry project URL. Foundry mode requires the
loopback listener and rejects `--allow-remote`.

Start a simulation in the dashboard. Each emitted event is independently sent
to all four agents; their event-linked states and advisory text appear in the
Foundry activity panel. A background worker keeps the UI responsive and the
server advances the stream even without a browser. Queued, running, completed,
failed and unavailable are distinct; a missing credential, invalid definition,
service error, or full queue never falls back to simulated agent output.
If the delivery worker encounters an unexpected error, it stops rather than
retrying: the dashboard flags the worker failure and marks pending and future
work unavailable. A sanitized error type and internal function/line are logged
without exception text or traceback, which might contain sensitive information.
Restart the app after investigating.

The outbound schema is built from allowlisted synthetic event fields only:
generated run/event identifiers, elapsed offset, event type, fixture line alias,
actor category, demo-case flag, deterministic risk and evidence sequences.
For correlated events, the referenced earlier synthetic events are included
as evidence, with the same restricted schema. Missing or invalid related
evidence blocks delivery instead of inventing context.
It contains no phone number, identity, raw actor, reason or dashboard input.
An event failing validation is rejected. Before each request the pinned version
must be a tool-free prompt agent with no skills or managed harness, and the
request disables tool use. The application never executes tool calls or sends
customer messages; review the agent definitions, service configuration,
data retention and access controls before enabling. Agent output is untrusted
advisory text, not an authorization or risk score.

Each event/agent pair is enqueued at most once per app instance, with no
automatic retries. A timeout may mean the service processed a request even
when the UI reports unavailable; retrying manually in a new run may incur
another charge. Outcomes and deduplication are in memory, and queued work is
marked unavailable and not sent on shutdown. Shutdown waits for the in-flight
worker call to return before closing SQLite; if worker termination cannot be
confirmed, shutdown raises and leaves the database open. The request itself
cannot be cancelled reliably, so a timeout may mean the service processed it
even when the UI reports unavailable. The app creates a fresh database on each
launch and does not resume delivery across restarts. A one-minute run generates
several events and therefore multiple billable agent calls. Avoid unattended
long runs if cost or queue saturation matters.

Implementation references: [Foundry agent version API](https://learn.microsoft.com/en-us/azure/foundry/reference/rest/agents-get-agent-version)
and [Microsoft Foundry prompt-agent sample](https://github.com/microsoft-foundry/foundry-samples/blob/main/samples/python/enterprise-agent-tutorial/1-idea-to-prototype/main.py).
The documented v1 agent-version GET returns top-level `name`, `version`, and
`definition`; prompt definitions contain `kind`, a required `model`, and
optional `tools`, `skills`, and `harness`. This confirms the fields inspected
by the local safety check. Deployed agent definitions must still be reviewed
for the target project.

## Synthetic-data boundary

- The only phone numbers and identities are generated demo fixtures in the
  reserved 555-0100 range.
- SIM-swap and port-out events are simulated; no carrier, bank, customer,
  Contact Center, voice biometric, or notification integration is made.
  Foundry integration occurs only when explicitly enabled as described above.
- Risk scores and insider-collusion correlations are deterministic demo
  signals. They do not grant, authorize, or execute a carrier operation.
- Do not add real subscriber data, secrets, tenant identifiers, or production
  credentials to this repository or local database.

## Relationship to the capstone

The detailed product story and shared transaction-policy contract remain in
the private [AMA-Capstone repository](https://github.com/daboostr/AMA-Capstone).
This repository contains only the reusable simulator/dashboard package, not a
copy of that capstone narrative.

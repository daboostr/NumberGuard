# NumberGuard Azure deployment and verification

This is a **synthetic-only internal demo**, not a carrier system. It makes no
telephone calls and must not process real subscriber data. The local demo
server has no authentication and must remain loopback-only.

## Deployed dashboard

The deployed dashboard is at
https://numberguard-dashboard.greenplant-0dc6741e.westus2.azurecontainerapps.io/.
It has **public HTTPS ingress, not a private dashboard endpoint**. Azure
Container Apps Easy Auth is enabled and redirects unauthenticated requests to
the single Entra tenant; HTTP redirects to HTTPS. The enterprise application
requires user assignment, and the Python frontend independently requires an
exact tenant and authorized operator object ID. POSTs also require the exact
HTTPS origin, JSON content type and a custom request header. The app trusts
platform identity headers **only** behind enforced Easy Auth; the hostname
startup check alone does not establish that authentication is enabled. Never
run this frontend on a directly exposed listener.

The assigned administrator signed in and loaded the dashboard and idle state.
Anonymous and forged-principal requests were redirected to Entra; an
authenticated POST without the CSRF header returned 403. An unassigned
same-tenant user has not been tested end to end. ACA runs one minimum and
maximum replica (0.5 CPU, 1 GiB), but revision transitions may overlap. The
image `numberguardregistry2612.azurecr.io/numberguard:cloud-v7` runs as a
non-root user. Keep ingress HTTPS-only, Easy Auth enforced, and operator IDs
restricted; changing any layer invalidates these checks.

The private runtime resolved Table Storage to `10.78.0.4`, read the table and
an existing Foundry agent definition with the managed identity (HTTP 200).
In a separate disposable partition, a five-entity Azure Table transaction
persisted a checkpoint and four synthetic jobs, and a stale ETag was rejected;
the diagnostic removed its rows. After a project-scoped RBAC update propagated,
a no-ingress high-risk synthetic probe received actual responses from all four
pinned Foundry agents. Foundry requires
`Microsoft.CognitiveServices/accounts/AIServices/agents/write`: this
permission may also authorize modifying agents, not just invocation. No
Foundry project or agent was modified.

An authorized operator started a 45-minute run, stopped it after one event, and
observed four completed, nonempty Foundry responses. A second 45-minute run was
restarted before its first event; the same running checkpoint resumed, emitted
an event and produced responses, then was stopped. An authenticated POST
without the CSRF header returned the frontend's 403. Earlier, Easy Auth
rejected legitimate POSTs because `no-referrer` suppressed its required
same-origin Referer; the deployed frontend now uses `same-origin` while
retaining its own Origin and custom-header checks. All four responses in the
second run completed, and its stopped checkpoint and results were still
visible after a clean restart.

The shutdown-fix revision `numberguard-dashboard--0000006` passed 56 local
tests. An authorized operator started synthetic run 3; during an ACA restart
the old replica claimed customer-alert before it stopped. The new replica
resumed the stream, and the authentication response was already complete.
The run was stopped at 47.758 seconds. Customer-alert remains `dispatching`,
with insider-collusion and social-engineering queued; the global slot is held.
This is fail-closed, and **delivery is currently blocked pending operator
recovery**. A later ACA restart with the run stopped logged `Shutdown completed:
scheduler and requests drained`. That clean restart does not prove a
long-running Foundry call can drain in time.

For investigation, the held slot owner is `93dfe56804c84478b17e293e7e826a7c`.
The uncertain customer-alert row is
`b493d1e3378e436e861548a0226d21bb-0000000000000000003-00001-customer-alert`,
claim `5a6e4db9a02e40ebbe40cef845fc56bd`; its last update was
2026-12-18 22:08:57 UTC. The prior replica is gone, but the external call's
outcome has not been independently established. Do not start a new run before
recovery; doing so could create further queued jobs behind the fence.

On 2026-12-18 at approximately 22:16 UTC, a recovery safety check found only
replica `numberguard-dashboard--0000006-7db7bcd4db-jsbtq`, started at 22:14:06
UTC, running in the active revision; the former `...-5cdfd8f89-mjj4w` replica
was not found. The claim predates both. The Foundry account diagnostic settings
listed no enabled log categories, and the invocation uses `store: false` and
does not persist a service response/request ID. Thus the available evidence
does not establish that the uncertain service-side request is no longer active
or determine its result. No job or slot state was changed in this check. A
service-side terminal-status or equivalent authoritative assurance is required
under the requested recovery condition before proceeding.

These are short smoke tests, not a complete uninterrupted 45–60-minute run.
Crash recovery while a call is in flight, an unassigned same-tenant login,
and longer-duration behavior remain unverified. Local fake-Table tests do not
replace Azure integration tests. Do not claim exactly-once delivery.

## Identity and networking

Subscription: `9bc0d2b5-83a3-40d3-9977-8642a9b1c721`; tenant:
`a36fa619-c7df-40ee-bf08-97675b67df8e`. The following prefixes identify all
resource IDs below:

- `WEST` = `/subscriptions/9bc0d2b5-83a3-40d3-9977-8642a9b1c721/resourceGroups/rg-numberguard-hosting-west`
- `EAST` = `/subscriptions/9bc0d2b5-83a3-40d3-9977-8642a9b1c721/resourceGroups/rg-numberguard-hosting`

West US 2 hosting resources:

- `WEST/providers/Microsoft.App/managedEnvironments/numberguard-aca-west`
- `WEST/providers/Microsoft.App/containerApps/numberguard-dashboard`
- `WEST/providers/Microsoft.ContainerRegistry/registries/numberguardregistry2612`
  (Basic; admin credentials disabled; managed identity has registry-scoped
  AcrPull).
- `WEST/providers/Microsoft.Network/virtualNetworks/numberguard-vnet-west`
  (`10.78.0.0/24`), with endpoint subnet `10.78.0.0/26` and dedicated ACA
  delegated subnet `10.78.0.64/27`.
- `WEST/providers/Microsoft.Network/privateEndpoints/numberguard-table-west-pe`
  (approved Table connection) and
  `WEST/providers/Microsoft.Network/privateDnsZones/privatelink.table.core.windows.net`
  (linked to the West VNet; account A record `10.78.0.4`).

East US 2 persistent resources:

- `EAST/providers/Microsoft.Storage/storageAccounts/ngoutboxef261218`, table
  `NumberGuardOutbox`, Standard LRS. Public network access and shared-key
  access are disabled; the administrator also has account-scoped Storage
  Table Data Contributor for testing.
- `EAST/providers/Microsoft.ManagedIdentity/userAssignedIdentities/numberguard-host-identity`,
  client ID `15200250-d06b-4467-8854-9d3963175fc9`, principal ID
  `01c0038d-4cf9-405e-913d-d262a42e33da`. Table Data Contributor is scoped to
  the table. The custom Foundry role `2a3a3197-5567-4a20-9dd4-b88c9ba0f8c1`
  is scoped to the existing project
  `/subscriptions/9bc0d2b5-83a3-40d3-9977-8642a9b1c721/resourceGroups/rg-CS_SP2SP/providers/Microsoft.CognitiveServices/accounts/efbarbat-azure-s2s-resource/projects/NumberGuard`.
- `EAST/providers/Microsoft.Network/virtualNetworks/numberguard-vnet`, private
  endpoint `EAST/providers/Microsoft.Network/privateEndpoints/numberguard-table-pe`,
  linked private DNS zone and environment
  `EAST/providers/Microsoft.App/managedEnvironments/numberguard-aca-env` are
  retained; they are not the dashboard's active West environment.

The single-tenant app registration `NumberGuard Synthetic Dashboard` has
client ID `fd9aea70-a3c0-4137-a553-814523f4ae72`, app object ID
`d9c571da-4bd1-4663-8503-a323bb8216a2` and enterprise principal object ID
`c0d1b70a-2e6f-4e90-848d-f896750c44f7`. Only the administrator is assigned
and configured as an operator. Easy Auth exchanges a managed-identity federated assertion, not an
application password or certificate. The ACA setting named
`override-use-mi-fic-assertion-client-id` contains only the managed identity's
non-secret client ID. Token store is disabled. User consent for basic sign-in
was granted; no organization-wide consent was requested.

Microsoft.App and Microsoft.Network providers and the subscription-wide
`Microsoft.Network/AllowBringYourOwnPublicIpAddress` feature were registered;
the latter resolved the East environment's initial
`ManagedEnvironmentOperationFailedDueToSubscriptionNotRegisteredForFeature`.
Three later East ACA attempts failed with `ContainerAppOperationError`,
`Failed to provision revision`, and an empty detail field. Regional usage
showed available ACA core quota, so the exact cause of those failures is not
established. West ACA compute did run. App Service B1/S1/P0V3 attempts in East
and B1 in West reported worker quota zero. The temporary, non-VNet West
environment `numberguard-probe-west` in the East resource group has been
requested for deletion and was last observed as `ScheduledForDelete`.

## Operation and recovery

Install `deploy/requirements-cloud.txt` and configure
`NUMBERGUARD_HOSTNAME`, `NUMBERGUARD_TENANT_ID`, `NUMBERGUARD_OPERATOR_IDS`,
`NUMBERGUARD_STORAGE_ACCOUNT`, `NUMBERGUARD_FOUNDRY_ENDPOINT`, and
`NUMBERGUARD_MANAGED_IDENTITY_CLIENT_ID`. Clients use managed identity only,
not developer credentials. Keep Easy Auth enabled *before* ingress exposure.
The Dockerfile expects an allowlisted build context containing only
`numberguard`, `src`, and `requirements-cloud.txt`; exclude `.git`, databases,
local credentials and other unrelated files. Review image and role changes
before deploying.

The stream persists deterministic checkpoints and outbox jobs together with a
conditional Table transaction. One non-expiring, ETag-fenced global dispatch
slot bounds scheduler-managed model calls; direct outbox dispatch bypasses it.
Each tick processes at most 16 synthetic events. Scheduled runs accept 45–60
minutes. External calls cannot be made exactly once: uncertain work is not
automatically retried. After a crash, confirm the prior worker and any external
call have stopped, mark its `dispatching` jobs `unknown` with their claim IDs,
then release the matching slot with its owner ID. Premature recovery can cause
concurrent or duplicate external actions. Restart resumes from durable state;
a claimed job or slot can remain stranded and need operator recovery. Do not
use network-mounted SQLite as durable state.

On SIGTERM or SIGINT the frontend stops the scheduler, stops accepting new
connections, and shares a 25-second deadline across scheduler drain, existing
HTTP request drain, and client cleanup. It closes the Table clients only after
both worker groups have stopped. A timeout or cleanup error is logged and
causes a nonzero exit; if workers have not stopped, clients are deliberately
left open until process termination. The container uses exec-form CMD so
Python receives platform signals. ACA documents a 30-second SIGTERM-to-SIGKILL
window; it is not a guarantee of drain. Foundry identity acquisition, agent
GET/POST, storage retries, slow requests, SIGKILL, or platform interruption
can exceed the budget. A killed process may leave a `dispatching` claim and
non-expiring slot. Never automatically retry that uncertain job or release its
slot while an old worker or call may still be active. A definitive service-side
outcome may not be available: an operator must investigate before recording
`unknown` and recover only when safe.
See [ACA lifecycle shutdown](https://learn.microsoft.com/en-us/azure/container-apps/application-lifecycle-management#shutdown).

The storage private endpoint, registry, always-on ACA replica, environments
and network resources can incur ongoing charges. Define retention/deletion for
synthetic Table rows and registry images. Azure indicated that environment
diagnostic settings require separate setup; configure monitoring and alerts
before relying on this demo operationally. Verify authentication, operator
authorization, storage isolation and model access again after any changes.

An independent read-only check on 2026-12-18 observed the `cloud-v7` image
digest `sha256:b3536152017d789da28c4351af7b219cfc580ed04cdc243d2db9c95291f3aee8`.
Anonymous and spoofed-principal `GET /` requests redirected to sign-in; the
same checks against `/api/state` returned 401. The private Table endpoint
blocked that workstation's request, so that check did not establish the
current job state or the external request's outcome. It did not authorize
recovery. Reconcile the deployed image with this source before claiming a
reproducible deployment.

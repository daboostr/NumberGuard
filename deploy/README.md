# NumberGuard Azure deployment and verification

This is a **synthetic-only demo**, not a carrier system. It makes no telephone
calls and must not process real subscriber data. The local demo server has no
authentication and must remain loopback-only.

Environment-specific values (subscription, tenant, resource names, hostnames,
and identity or application IDs) are intentionally not published here. Supply
your own through the environment variables listed under
[Operation and recovery](#operation-and-recovery).

## Reference deployment

The cloud dashboard was verified in the following topology:

- **Hosting:** an Azure Container Apps environment on a dedicated delegated
  subnet of a virtual network, running the dashboard container app with one
  minimum and one maximum replica (0.5 CPU, 1 GiB). Revision transitions may
  overlap.
- **Image:** an Azure Container Registry (Basic tier, admin credentials
  disabled). The app's managed identity has registry-scoped AcrPull. The image
  runs as a non-root user.
- **State:** an Azure Storage account with a `NumberGuardOutbox` table
  (Standard LRS), reached through a private endpoint and a linked
  `privatelink.table.core.windows.net` private DNS zone. Public network access
  and shared-key access are disabled.
- **Identity:** one user-assigned managed identity with Storage Table Data
  Contributor scoped to the table, AcrPull on the registry, and a custom
  Foundry role (see `foundry-runtime-role.json`) scoped to the Foundry project.
- **Sign-in:** a single-tenant Microsoft Entra app registration used by
  Container Apps Easy Auth, with user assignment required. Easy Auth exchanges
  a managed-identity federated assertion, not an application password or
  certificate; the Container Apps setting
  `override-use-mi-fic-assertion-client-id` holds only the managed identity's
  non-secret client ID. Token store is disabled. User consent for basic sign-in
  was granted; no organization-wide consent was requested.

## Dashboard security model

The dashboard has **public HTTPS ingress, not a private endpoint**. Easy Auth
redirects unauthenticated requests to the single Entra tenant; HTTP redirects
to HTTPS. The enterprise application requires user assignment, and the Python
frontend independently requires an exact tenant and authorized operator object
ID. POSTs also require the exact HTTPS origin, JSON content type and a custom
request header. The app trusts platform identity headers **only** behind
enforced Easy Auth; the hostname startup check alone does not establish that
authentication is enabled. Never run this frontend on a directly exposed
listener. Keep ingress HTTPS-only, Easy Auth enforced, and operator IDs
restricted; changing any layer invalidates the checks below.

Easy Auth rejected legitimate POSTs while the frontend sent `no-referrer`,
because that suppressed Easy Auth's required same-origin Referer. The frontend
now uses `same-origin` while retaining its own Origin and custom-header checks.

Foundry invocation requires
`Microsoft.CognitiveServices/accounts/AIServices/agents/write`. This
permission may also authorize modifying agents, not just invoking them, so
scope it to the project.

## Verification results (December 18, 2026)

These are short smoke tests in the reference deployment, not a complete
uninterrupted 45–60-minute run.

- The assigned administrator signed in and loaded the dashboard and idle
  state. Anonymous and forged-principal requests were redirected to Entra; an
  authenticated POST without the CSRF header returned 403. A separate
  read-only check found anonymous and spoofed-principal `GET /` requests
  redirected to sign-in and `/api/state` returning 401.
- The private runtime resolved Table Storage to its private endpoint address
  and read the table and an existing Foundry agent definition with the managed
  identity (HTTP 200).
- In a separate disposable partition, a five-entity Azure Table transaction
  persisted a checkpoint and four synthetic jobs, and a stale ETag was
  rejected; the diagnostic removed its rows.
- After a project-scoped RBAC update propagated, a no-ingress high-risk
  synthetic probe received actual responses from all four pinned Foundry
  agents. No Foundry project or agent was modified.
- An authorized operator started a 45-minute run, stopped it after one event,
  and observed four completed, nonempty Foundry responses. A second 45-minute
  run was restarted before its first event; the same running checkpoint
  resumed, emitted an event and produced responses, then was stopped. Its
  stopped checkpoint and results were still visible after a clean restart.
- The shutdown-fix revision passed 56 local tests. In a third run, a Container
  Apps restart happened mid-dispatch: the old replica claimed the
  customer-alert job before it stopped, and the new replica resumed the stream.
  The customer-alert job stayed `dispatching`, with two jobs queued behind the
  held global slot. This is the intended fail-closed behavior: delivery stays
  blocked until an operator recovers it. The Foundry account had no diagnostic
  log categories enabled and invocations use `store: false`, so the outcome of
  that in-flight request could not be established from the available evidence.

Not yet verified: crash recovery while a call is in flight, an unassigned
same-tenant login, and longer-duration behavior. Local fake-Table tests do not
replace Azure integration tests. Do not claim exactly-once delivery. Reconcile
any deployed image with this source before claiming a reproducible deployment.

## Deployment notes

- Register the `Microsoft.App` and `Microsoft.Network` resource providers. One
  environment first failed with
  `ManagedEnvironmentOperationFailedDueToSubscriptionNotRegisteredForFeature`
  until the subscription-wide `Microsoft.Network/AllowBringYourOwnPublicIpAddress`
  feature was registered.
- In one region, three later Container Apps attempts failed with
  `ContainerAppOperationError` ("Failed to provision revision") and an empty
  detail field although regional core quota was available; the cause was not
  established. A second region ran the compute.
- App Service B1, S1 and P0V3 attempts reported a worker quota of zero in the
  subscription used, which is why the dashboard runs on Container Apps.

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
Python receives platform signals. Container Apps documents a 30-second
SIGTERM-to-SIGKILL window; it is not a guarantee of drain. Foundry identity
acquisition, agent GET/POST, storage retries, slow requests, SIGKILL, or
platform interruption can exceed the budget. A killed process may leave a
`dispatching` claim and non-expiring slot. Never automatically retry that
uncertain job or release its slot while an old worker or call may still be
active. A definitive service-side outcome may not be available: an operator
must investigate before recording `unknown` and recover only when safe.
See [Container Apps lifecycle shutdown](https://learn.microsoft.com/en-us/azure/container-apps/application-lifecycle-management#shutdown).

The storage private endpoint, registry, always-on replica, environments and
network resources can incur ongoing charges. Define retention and deletion for
synthetic Table rows and registry images. Environment diagnostic settings
require separate setup; configure monitoring and alerts before relying on this
demo operationally. Verify authentication, operator authorization, storage
isolation and model access again after any changes.

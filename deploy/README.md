# Deployment notes

This package is designed to be portable across an owner-selected Azure
subscription and Microsoft Entra tenant. It has no dependency on the
FY25_Banking environment, no tenant-specific resource IDs, and no credentials
embedded in the source. These notes describe deployment boundaries; they do
not provision resources or claim that this demo has been deployed.

## Current supported mode

Run the Python application locally with its SQLite database on a local,
non-synchronized directory. The default listener is loopback-only. Do not
expose the unauthenticated demo dashboard to a network.

## Before any remote hosting

1. Select the target subscription, tenant, hosting service, region, identity
   model, and network boundary with the subscription owner.
2. Add and test the hosting environment's authentication and authorization
   before exposing an operations dashboard. This demo does not implement
   workforce sign-in or customer authorization.
3. Use a disposable synthetic database and keep it outside source control.
   Never seed production subscribers or connect a live carrier.
4. Configure HTTPS, least-privilege managed identity only if a later approved
   integration needs it, and platform logging that does not capture secrets or
   real phone numbers.
5. Review the selected service's cost, retention, data residency, and access
   controls before creating resources.

No Azure resource templates or deployment commands are included. The optional
local Foundry integration connects to an operator-configured existing project;
see the main README for authentication, cost, synthetic-only boundaries, and
delivery limitations. This package is not an authorization to deploy resources.

## Observed external hosted instance

Read-only verification on 2026-12-18 found an independently hosted dashboard.
It is not reproducible from this checkout: this branch contains the local
SQLite simulator, no Table Storage adapter, and no container build/deployment
manifest. Reconcile the deployed image provenance with this source before
releasing a rebuild from this repository.

| Resource | Observed resource ID or value |
|---|---|
| Container App | `/subscriptions/9bc0d2b5-83a3-40d3-9977-8642a9b1c721/resourceGroups/rg-numberguard-hosting-west/providers/Microsoft.App/containerApps/numberguard-dashboard` |
| Container Apps environment | `/subscriptions/9bc0d2b5-83a3-40d3-9977-8642a9b1c721/resourceGroups/rg-numberguard-hosting-west/providers/Microsoft.App/managedEnvironments/numberguard-aca-west` |
| Active revision | `numberguard-dashboard--0000006` |
| Image | `numberguardregistry2612.azurecr.io/numberguard:cloud-v7`, digest `sha256:b3536152017d789da28c4351af7b219cfc580ed04cdc243d2db9c95291f3aee8` |
| Foundry project | `efbarbat-azure-s2s-resource/NumberGuard` |
| Table Storage account | `/subscriptions/9bc0d2b5-83a3-40d3-9977-8642a9b1c721/resourceGroups/rg-numberguard-hosting/providers/Microsoft.Storage/storageAccounts/ngoutboxef261218` |

The revision was active and Healthy with one ready replica. The dashboard's
public HTTPS endpoint returned `302` to Microsoft Entra sign-in for an
unauthenticated `GET /`. Repeating the request with spoofed
`x-ms-client-principal`, `x-ms-client-principal-id`,
`x-ms-client-principal-name`, and an invalid `x-ms-token-aad-access-token`
also returned `302` to sign-in. For the read-only `GET /api/state`, both the
unauthenticated request and the same spoofed-header request returned `401`.
This verifies the tested public routes did not grant access based on those
supplied headers. It does not verify post-sign-in authorization, claim mapping,
or every route. The CLI auth configuration read returned null, so the exact
Easy Auth configuration and policy remain unverified despite the independently
observed rejection/redirect behavior.

No Azure configuration was changed. The Container App has no diagnostic
setting targeting the inspected Log Analytics workspace; its recent console
log query returned no rows. The Foundry account has pre-existing governance
diagnostic settings targeting that workspace, but a last-24-hour query found
no matching request records. The Table Storage account has public network
access disabled and approved private endpoints; a read-only table-list request
from this workstation was blocked by its network rules. Consequently the
specific queued job record was not read and the old Foundry request's death
was not established. Do not clear or retry that delivery slot based on this
evidence. The hosted queue remains blocked and this dashboard is not demo-ready
until its state is read from the private network and resolved through a
reviewable, audited recovery action.

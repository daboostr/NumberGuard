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

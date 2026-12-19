# NumberGuard Power Pages portal

This folder is a reviewable, reproducible **configuration blueprint** for a
Power Pages customer portal. It is intentionally not an exported Power Pages
site package: no target environment, website ID, site data model, or customer
record relationships have been confirmed. The JSON file records the requested
starting configuration and fail-closed gates; it is not accepted by `pac pages
upload`.

The portal is separate from the carrier-operations dashboard and synthetic
agent workflow. It does not initiate, approve, or execute a SIM or port-out
operation. No live site, identity provider, Dataverse environment, or voice
agent was read or changed for this package.

## What this blueprint specifies

- Keep site visibility **Private** while the portal is being built and reviewed.
- Enable Power Pages local sign-in and customer registration for a
  demonstration. Request the standard Contact **Business Phone** field
  (`contact.telephone1`) during registration. It is user-supplied profile data,
  not verified identity, phone ownership, an account key, or authorization.
- Show the supplied enrollment/unenrollment call-in instruction:
  **1-833-269-4190**. The portal does not claim that a call took place or infer
  enrollment status from registration or a phone number.
- Grant no anonymous or customer data-table privileges and expose no Dataverse
  table through the Power Pages Web API until the required record mappings and
  server-side permissions have been reviewed.
- Keep number lists and enrollment status absent until their authoritative
  Dataverse table and contact relationship are confirmed. Empty or unavailable
  data must not be presented as “not enrolled.”

## Known platform and security limits

1. **Private-site access is organization-gated.** Power Pages private-site
   visibility is intended to restrict preview access to makers and organization
   users granted access. It is not a way to let external customers use local
   accounts. Keep the site private for this deliverable. Any later customer
   access requires an explicitly approved visibility and identity plan; changing
   visibility is outside this package.
2. **Local authentication is demonstration-only.** Microsoft recommends an
   external identity provider for production sites and deprecating the local
   provider. The requested local account configuration must not be represented
   as production-ready. Preserve the platform identity provider needed for
   private-site access; the blueprint does not disable external sign-in.
3. **Business Phone is not proof.** Registration may collect the standard
   Contact `telephone1` field. Confirm that field exists and is the intended
   registration field in the selected environment. Do not match a Contact to a
   subscriber by phone, use phone as an authentication factor, or authorize
   number visibility based on it.
4. **No confirmed number ownership relationship is available.** The blueprint
   deliberately leaves the number table and Contact relationship unset. Do not
   create a global table permission, account-wide permission, Web API endpoint,
   Liquid query, or client-side filter as a substitute. Grant access only after
   the actual relationship is verified and a server-enforced table permission
   is configured for the intended customer role.
5. **No authoritative voice-enrollment status source is confirmed.** Do not
   add an enrollment checkbox, seed a value, infer completion from registration,
   or claim that the call-in number updates a record. Hide the status until its
   evidence source and update path are identified and tested.

Microsoft Learn currently warns that Power Pages local authentication isn't
recommended for production and that site visibility, page permissions, table
permissions, and Web API exposure must be treated as related controls:

- [Local authentication, registration, and other settings](https://learn.microsoft.com/power-pages/security/authentication/set-authentication-identity)
- [Power Pages security best practices](https://learn.microsoft.com/power-pages/security/security-best-practices)
- [Configuring table permissions](https://learn.microsoft.com/power-pages/security/table-permissions)
- [Site visibility in Power Pages](https://learn.microsoft.com/power-pages/security/site-visibility)
- [ALM with Power Pages developer tools](https://learn.microsoft.com/power-platform/alm/power-pages/developer-tools-overview)

## Reproduce the site source after the target is approved

This step is intentionally a **download-only** workflow. It requires an owner-
selected development environment and site; none is selected here. Do not upload
this blueprint or run a deployment against a live site.

1. In the approved development environment, use Power Platform CLI to list the
   site and confirm its standard or enhanced data model:

   ```powershell
   pac auth list
   pac pages list -v
   ```

2. Download the selected site to a separate local working directory using the
   `--modelVersion` that matches the listed site:

   ```powershell
   pac pages download --path "<local-portal-source>" --webSiteId "<approved-site-guid>" --modelVersion <1-or-2>
   ```

3. Review the exported site source and confirm the Contact field, data model,
   page structure, default web-role permissions, and any existing identity
   settings before applying the blueprint. Power Pages CLI does not migrate
   Dataverse tables or schema.
4. Configure the registration page to collect Contact Business Phone, then
   verify a new synthetic registration writes only the intended Contact field.
   Do not treat the submitted value as verified.
5. Keep customer tables and enrollment status disconnected until the owner
   confirms the exact Dataverse table names, relationships, and authoritative
   status source. After those facts are approved, add only the least-privilege
   table permissions needed and validate access server-side.
6. Keep the site private and do not upload, publish, or change identity or
   visibility settings without separate owner approval.

The required enrollment copy is in `portal-blueprint.json`. A maker can place
that copy on a static page, but must not add a status indicator or claim of
completion until an authoritative source is confirmed.

## Local checks

From the repository root, run:

```powershell
python portal\validate_blueprint.py
python -m unittest portal.test_blueprint -v
```

These checks validate only the repository blueprint and its fail-closed
defaults. They do not test a Power Pages site, authentication, Dataverse
authorization, registration, call handling, or deployment.

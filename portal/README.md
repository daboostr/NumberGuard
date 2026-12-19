# NumberGuard Power Pages portal

This folder is a reviewable, reproducible **configuration blueprint** for a
Power Pages customer portal. It is intentionally not an exported Power Pages
site package: no target environment, website ID, site data model, or customer
record relationships have been confirmed. The JSON file records the requested
starting configuration, reported live configuration, and fail-closed gates; it
is not accepted by `pac pages upload`.

The portal is separate from the carrier-operations dashboard and synthetic
agent workflow. It does not initiate, approve, or execute a SIM or port-out
operation. The live configuration facts below were reported by the owner; they
were not independently inspected as part of this repository change. No live
site, identity provider, Dataverse environment, or voice agent was changed by
this task.

## What this blueprint specifies

- Keep site visibility **Private** while the portal is being built and reviewed.
- Enable Power Pages local sign-in and customer registration for a
  demonstration. Request the standard Contact **Business Phone** field
  (`contact.telephone1`) during registration. It is user-supplied profile data,
  not verified identity, phone ownership, an account key, or authorization.
- Show the supplied enrollment/unenrollment call-in instruction:
  **1-833-269-4190**. The portal does not claim that a call took place or infer
  enrollment status from registration or a phone number.
- When enrollment cannot be authoritatively verified, show an unavailable or
  unknown state (or omit the status). Never render “not enrolled” just because
  no matching profile row was found.
- Grant no anonymous or customer data-table privileges and expose no Dataverse
  table through the Power Pages Web API until the required record mappings and
  server-side permissions have been reviewed.
- Keep number lists and enrollment status absent until their authoritative
  Dataverse table and contact relationship are confirmed. Empty or unavailable
  data must not be presented as “not enrolled.”

## Known platform and security limits

### Owner-reported live findings (December 18, 2026)

- The NumberGuard **Local sign in** provider was Disabled in the Security UI;
  the owner enabled it there. The Microsoft Entra provider and private gateway
  were left untouched, and the site remains private. After enablement,
  `/Account/Login` rendered a local username/password form and
  `/Account/Login/Register` rendered email/username/password/CAPTCHA. No login
  or registration was submitted, the Business Phone field was absent, and no
  authentication or registration outcome was verified. The sibling
  `/Account/Login` and `/Account/Register` routes independently returned 503.
  These are reported observations, not proof of a successful user journey or
  of this blueprint being deployed.
- In a limited review of demo data, two `EnrollSuccess` profile-ID strings
  equaled Contact GUIDs. This is a candidate mapping signal only: the
  authentication profile uses a string identifier with no direct Contact
  relationship, one related portal username was for a sibling Contact, and no
  NumberGuard portal login was demonstrated. It does not establish a universal
  mapping or authorize access. No real names, tenant IDs, profile IDs, or
  credentials are included here.
- A zero-match lookup does not prove that a person is not enrolled. Until the
  authoritative status source and identity/ownership links are confirmed, the
  portal must display status as unavailable/unknown or omit it, and must not
  expose subscriber numbers.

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
4. **Candidate profile-ID equality is not an authorization relationship.** The
   limited demo-data observation does not create a direct Dataverse relationship
   from the authenticated site Contact to an enrollment profile. Do not resolve
   identity by phone number or treat a matching profile-ID string as a universal
   identity rule. A zero match is inconclusive.
5. **No confirmed number ownership relationship is available.** The blueprint
   deliberately leaves the number table and Contact relationship unset. Do not
   create a global table permission, account-wide permission, Web API endpoint,
   Liquid query, or client-side filter as a substitute. Grant access only after
   the actual relationship is verified and a server-enforced table permission
   is configured for the intended customer role.
6. **No authoritative voice-enrollment status source is confirmed.** Do not
   add an enrollment checkbox, seed a value, infer completion from registration,
   or claim that the call-in number updates a record. Render unknown/unavailable
   or omit status until its authoritative evidence source, relationship,
   authorization, and update path are identified and tested. Never turn absence
   of a matching row into a “not enrolled” result.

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
   page structure, default web-role permissions, identity settings, and the
   owner-reported local sign-in change. Power Pages CLI does not migrate
   Dataverse tables or schema.
4. Configure the registration page to collect the standard Contact Business
   Phone field; it was absent in the reported live form. Verify in the selected
   non-production site that registration writes it only to the intended Contact
   field, where it remains unverified user-supplied data. Separately submit
   synthetic credentials only in an authorized test flow and verify sign-in;
   the currently rendered forms have not been submitted.
5. Investigate the independently observed 503 responses from the sibling
   `/Account/Login` and `/Account/Register` routes before relying on or
   redirecting users through those endpoints.
6. Confirm an authoritative relationship from the signed-in Contact to any
   number/profile data. Equality between a string profile identifier and a
   Contact GUID is not enough. Then define least-privilege, server-enforced
   table permissions and test both authorized access and cross-contact denial.
   Do not create a global table permission.
7. Identify and validate the authoritative enrollment-status source and its
   lifecycle. Test unavailable, unknown, and zero-match cases without displaying
   “not enrolled” or exposing records.
8. Keep the site private and do not upload, publish, or change identity or
   visibility settings without separate owner approval. Private visibility is
   organization-gated; external-customer access remains a separate identity
   and visibility decision.

The required enrollment copy is in `portal-blueprint.json`. A maker can place
that copy on a static page, but must not add a status indicator or claim of
completion until an authoritative source and access relationship are confirmed.

## Remaining blockers before a customer portal is reproducible

- Select and approve the development environment/site and confirm its data
  model; export the actual site source into this repository.
- Complete and test the owner-reported local sign-in enablement and registration
  user journey. Forms render, but no submission was made; Business Phone is
  absent. The Entra provider and private gateway were not changed.
- Investigate the sibling `/Account/Login` and `/Account/Register` 503 routes.
- Confirm stable authentication-to-Contact mapping and an authoritative
  Contact-to-subscriber relationship; design and test server-side authorization
  with cross-contact denial. No global table permissions.
- Confirm the enrollment source, the meaning of `EnrollSuccess`, and the
  supported relationship/update path. Until then, status is unavailable/unknown
  or omitted; zero matches do not mean not enrolled.
- Decide, with separate approval, how external customers will access a site
  while preserving appropriate identity controls. Private-site visibility
  remains unchanged for this deliverable.

## Local checks

From the repository root, run:

```powershell
python portal\validate_blueprint.py
python -m unittest portal.test_blueprint -v
```

These checks validate only the repository blueprint and its fail-closed
defaults. They do not test a Power Pages site, authentication, Dataverse
authorization, registration, call handling, or deployment.

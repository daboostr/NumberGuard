# NumberGuard Power Pages portal

This folder contains the authored customer portal assets, signed-plugin source,
offline deployment checks, and the historical starting blueprint. It is not a
`pac pages upload` export or an importable Dataverse solution.

## Current implementation status

The private enhanced-model site now has an actual **Register -> Add Phone Number
-> Call to request voice enrollment** homepage instead of simulated progress.
`site-assets/` contains the deployed home, `/my-numbers/`, `/add-phone/`, and
voice-instruction templates. The dashboard displays registered numbers and
self-reported device labels; voice enrollment remains **Unknown / Not verified**.
There are no frontend activation flags.

The deployed `ng_registeredphone` table has a real Contact ownership relationship.
The native `NumberGuard Add Phone` form associates `ng_contact` with the current
portal user on insert, without exposing that lookup as an input. Authenticated
Contact-scoped permissions permit read/create/append, not update/delete.
Authenticated page rules protect the dashboard and add-phone routes; anonymous
dashboard access was observed redirecting to sign-in. The Power Pages Web API
was not enabled for this table.

`backend/` supplies the signed validation-only `NumberGuard.Plugins.GuardWrites`
assembly. Its deployed synchronous Create/Update PreOperation steps validate
demo-number input and prevent owner/evidence reassignment. Blank configuration
accepts only the synthetic range `+12025550100` through `+12025550199`.
It creates no shadow Contacts, reads no biometric profiles, and makes no calls.

**Not complete:** customer Entra authentication returned HTTP 500 at the external
callback. Duplicate demo-contact email matches were observed, but the exact
callback cause is not established; no existing identity records were changed.
Local signup still requires native CAPTCHA and email confirmation, neither of
which was bypassed. A real customer session, native-form submission, and
cross-contact portal isolation remain unverified.

The unchanged voice topic searches only `contact.telephone1`, not the new
multi-phone table. Additional-number routing and first-call enrollment are not
verified. Person-level `EnrollSuccess` observations are not per-number ownership
or protection evidence. No voice agent change or telephone call was made.
Consequently, this portal is **partially deployed, not end-to-end demo-ready**.

`deployment-manifest.json` records the schema/security/form/plugin contract
without customer records or tenant-specific identifiers. Review the manifest
with `deployment-checks/`; its synthetic example fixture is not live verification.

## Historical starting blueprint

`portal-blueprint.json` and its validator retain the initial fail-closed baseline
for regression coverage. Their "not-deployed" and null-relationship fields
describe that initial baseline, not the current implementation above.

The portal is separate from the carrier-operations dashboard and synthetic
agent workflow. It does not initiate, approve, or execute a SIM or port-out
operation. The live configuration facts below were verified during this
workstream. This workstream enabled Local sign in in the Power Pages
Security UI and created the standalone Voice enrollment instructions navigation
page. It did not change the Microsoft Entra provider, private gateway, Contact
records, or voice agent. Those initial changes were documentation and validation
only; the current implementation and its remaining gates are described above.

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
- The **desired blueprint state** is no anonymous or customer data-table
  privileges and no Dataverse table exposed through the Power Pages Web API
  until the required record mappings and server-side permissions have been
  reviewed. The live site's permissions and Web API configuration have not been
  comprehensively audited; do not treat these desired values as verified live
  controls.
- Keep number lists and enrollment status absent until their authoritative
  Contact ownership/mapping and safe authorization are confirmed. The
  authoritative status column is known; empty or unavailable data must not be
  presented as “not enrolled.”

## Known platform and security limits

### Observed live findings (December 18, 2026)

- The site uses the **enhanced** data model and remains **Private**. The
  following effective settings were independently verified:

  | Setting | Effective value |
  |---|---:|
  | `Authentication/Registration/LocalLoginEnabled` | `true` |
  | `Authentication/Registration/LocalLoginDeprecated` | `false` |
  | `Authentication/Registration/Enabled` | `true` |
  | `Authentication/Registration/OpenRegistrationEnabled` | `true` |
  | `Authentication/Registration/InvitationEnabled` | `true` |
  | `Authentication/Registration/EmailConfirmationEnabled` | `true` |
  | `Authentication/Registration/ExternalLoginEnabled` | `true` |
  | `Authentication/Registration/AzureADLoginEnabled` | `true` |
  | `Authentication/Registration/TermsAgreementEnabled` | `false` |
  | `Authentication/Registration/ProfileRedirectEnabled` | `true` |

- After Local sign in was enabled in the Security UI, `/Account/Login`
  rendered a local username/password form and
  `/Account/Login/Register` rendered email/username/password/CAPTCHA. No login
  or registration was submitted; Business Phone was absent, and no
  authentication or registration outcome was verified. The sibling
  `/Account/Login` and `/Account/Register` routes independently returned 503.
  Rendered forms and effective settings are not proof of successful
  authentication or registration.
- A separate navigation page titled **Voice enrollment instructions** renders
  enrollment and unenrollment call instructions behind the private gateway. It
  is a standalone navigation page, not a post-login redirect. No call was made
  and successful enrollment was not verified; this page is instructions, not
  enrollment evidence.
- In a limited review of demo data, two `EnrollSuccess` profile-ID strings
  equaled Contact GUIDs. This is a candidate mapping signal only: the
  authentication profile uses a string identifier with no direct Contact
  relationship, one related portal username was for a sibling Contact, and no
  NumberGuard portal login was demonstrated. It does not establish a universal
  mapping or authorize access. No real names, tenant IDs, profile IDs, or
  credentials are included here.
- Independent data-agent review found the voice topic passes
  `Text(first matching contact.contactid)` as `callerId` to
  `VoiceAuthenticate/AuthenticateOperation`. Two `EnrollSuccess`
  `customeruniqueid` values matched Contact IDs linked by voice work items, but
  those enrollments were from a separate workstream, not a NumberGuard
  execution. There is no guarantee that the action writes `callerId`
  unchanged. The unenroll topic uses `From.Id`; its equivalence to the
  authenticate identifier is unknown. These observations do not establish a
  direct profile-to-Contact relationship or portal authorization. No voice
  agent changes were made.
- The Dataverse enrollment-status column
  `msdyn_voicebiometricsenrollmentstatus` is known, and `EnrollSuccess` was
  observed in the sampled separate-workstream evidence described above. This
  identifies a candidate status source/value, **not** proof that a
  NumberGuard enrollment occurred, that the value is current for the signed-in
  Contact, or that the portal can safely disclose it. The ownership/mapping and
  authorization relationship remains unproven.
- A zero-match lookup does not prove that a person is not enrolled. Until the
  signed-in Contact's ownership/mapping and access are verified, the portal
  must display status as unavailable/unknown or omit it, and must not expose
  subscriber numbers.

The standalone instructions page is on the main navigation at
`/voice-enrollment-instructions/`. It inherits the existing site header and
contains the following static copy:

> **Voice biometrics: next steps**
>
> 1. Call 1-833-269-4190.
> 2. Ask to enroll in Voice Biometrics.
> 3. Follow the voice agent's instructions and consent prompts.
>
> To unenroll, call 1-833-269-4190 and ask to unenroll voice.
>
> Registration alone does not mean you are enrolled in voice biometrics.

This describes the page observed behind the private gateway; it is not an
export of the Power Pages component or a verified redirect after authentication.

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
3. **Business Phone registration remains unimplemented.** The rendered
   registration form did not show Business Phone. The blueprint requests the
   standard Contact `telephone1` field, but the live form has not been changed
   or tested. If collected later, this remains unverified user-supplied data.
   Do not match a Contact to a subscriber by phone, use phone as an
   authentication factor, or authorize number visibility based on it.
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
6. **The authoritative status column is known, but safe ownership and
   disclosure are unproven.** The `msdyn_voicebiometricsenrollmentstatus`
   column and sampled
   `EnrollSuccess` value are known. They do not prove a NumberGuard enrollment,
   a current enrollment for the signed-in user, or an authorized Contact-to-
   profile relationship. Do not expose the column or seed/infer a status in the
   portal until the source, relationship, authorization, and update path have
   been validated. Render unknown/unavailable or omit status when it cannot be
   safely resolved. Never turn a zero match or unavailable lookup into “not
   enrolled.”
7. **Voice-topic identifiers are not a proven portal mapping.** The observed
   authenticate-topic input expression and separate-workstream profile/work
   item evidence do not demonstrate that a NumberGuard call creates or updates
   the same profile key. `From.Id` on the unenroll path has not been shown
   equivalent. Do not edit the voice agent or authorize portal data from these
   observations.

Microsoft Learn currently warns that Power Pages local authentication isn't
recommended for production and that site visibility, page permissions, table
permissions, and Web API exposure must be treated as related controls:

- [Local authentication, registration, and other settings](https://learn.microsoft.com/power-pages/security/authentication/set-authentication-identity)
- [Power Pages security best practices](https://learn.microsoft.com/power-pages/security/security-best-practices)
- [Configuring table permissions](https://learn.microsoft.com/power-pages/security/table-permissions)
- [Site visibility in Power Pages](https://learn.microsoft.com/power-pages/security/site-visibility)
- [ALM with Power Pages developer tools](https://learn.microsoft.com/power-platform/alm/power-pages/developer-tools-overview)

## Reproduce the site source after the target is approved

The owner identified the current development site. Its identifiers are omitted
from this repository; a redeployment target must be selected separately.
This is a **download-only** workflow. Do not upload this blueprint as a site
package. The Power Platform CLI was authenticated and confirmed the existing
site uses the enhanced model, but no export was created: site content needs a
private, non-synchronized staging location and review for sensitive values
before any source can be committed.

1. In the approved development environment, use Power Platform CLI to list the
   site and confirm its reported enhanced data model:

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
   effective settings listed above. Power Pages CLI does not migrate Dataverse
   tables or schema.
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
   Contact GUID is not enough. Trace and verify authenticate and unenroll
   identifier persistence semantics without changing the voice agent. Then
   define least-privilege, server-enforced table permissions and test both
   authorized access and cross-contact denial. Do not create a global table
   permission.
7. Validate the authoritative enrollment-status column's value semantics and
   lifecycle. The column name is known, but its relationship to the signed-in
   Contact and safe disclosure are not. Test unavailable, unknown, and
   zero-match cases without displaying “not enrolled” or exposing records.
8. Keep the site private. Before exposing customer data or promoting the site,
   verify the effective authentication, page, table, and Web API controls
   against the intended access design. Private visibility is organization-
   gated; external-customer access remains a separate identity and visibility
   decision.

The required enrollment copy is in `portal-blueprint.json`. A maker can place
that copy on a static page, but must not add a status indicator or claim of
completion until the known status column's ownership, current value, and
authorized access relationship are confirmed.

## Remaining blockers before a customer portal is reproducible

- Select a redeployment target; securely stage and review the actual
  enhanced-model site source before adding a sanitized package to this
  repository.
- Complete and test the local sign-in and registration user journey. Effective
  settings and form rendering were verified, but no submission was made;
  Business Phone is absent from the registration form. The Entra provider and
  private gateway were not changed.
- Investigate the sibling `/Account/Login` and `/Account/Register` 503 routes.
- Confirm stable authentication-to-Contact mapping and an authoritative
  Contact-to-subscriber relationship; design and test server-side authorization
  with cross-contact denial. No global table permissions.
- Confirm the meaning and lifecycle of `EnrollSuccess`, and the supported
  relationship/update path for the known status column
  `msdyn_voicebiometricsenrollmentstatus`. Safe Contact ownership and disclosure
  are unproven. Verify whether the authenticate action persists its `callerId`
  unchanged and whether unenrollment `From.Id` is equivalent; both remain
  unknown. Do not edit the voice agent. Until the data is safely authorized,
  status is unavailable/unknown or omitted; zero matches do not mean not
  enrolled.
- Verify the live site's effective page, table, and Web API permissions; the
  no-privilege/no-Web-API values in the JSON are desired blueprint settings,
  not a comprehensive live security audit.
- Determine how external customers can access a site that remains private while
  preserving appropriate identity controls.

## Local checks

From the repository root, run:

```powershell
python portal\validate_blueprint.py
python -m unittest portal.test_blueprint -v
```

These checks validate only the repository blueprint and its fail-closed
defaults. They do not test a Power Pages site, authentication, Dataverse
authorization, registration, call handling, or deployment.

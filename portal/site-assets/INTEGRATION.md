# NumberGuard customer portal integration

These are rendered-source templates, not a Power Pages site export. The page
source contains an active authenticated query and form: **do not expose them
until the mandatory server security and integration checks below pass**. The
site's actual configuration is owned by the parent workstream. Deployment
and browser observations below were reported by the parent, not independently
verified by this workstream.

**Activation flags:** These assets read no Power Pages site-setting activation
flags. There is no flag to turn their query or form on or off. Protect access
server-side with page permissions and verified table permissions before
publishing or enabling access. Previously suggested `ng_numbers_ready`,
`ng_form_ready`, and `ng_evidence_ready` were Liquid local variables, not site
settings; they are not present in the current assets. The absence of a flag is
verified by local source inspection, not by inspecting live settings.

## Reported live browser gates

- The native table permission, basic form, and server validation plugin were
  deployed. The parent reported anonymous requests to `/my-numbers/` and
  `/add-phone/` redirect to sign-in; this does not verify cross-contact access.
- The private gateway works, but the customer Entra external callback returns
  HTTP 500. A customer session has not been demonstrated.
- Local signup's native CAPTCHA must be completed normally. Do not bypass it;
  no completed customer signup or sign-in is claimed.

## Routes and placement

Use the files as web page copy content, with a web-template-based page template
that renders Liquid and the existing site header and footer:

| Route | Content |
| --- | --- |
| `/` | `home.html` |
| `/my-numbers/` | `dashboard.html` |
| `/add-phone/` | `add-number.html` |
| `/voice-enrollment-instructions/` | `instructions.html` |

`{% entityform %}` requires a web-template-based page template; it will not
render in a rewrite-based page template, and only one basic/multistep form can
render per page. Do not cache customer-specific output across users or put it
in a shared cached header/footer. The templates link to `/Account/Login` and
`/Account/Login/Register`; confirm these routes on the target. Previous
observations included 503s for `/Account/Login` and `/Account/Register`.

Publish `numberguard.css` as a web file and load it in the page template or
site stylesheet. Copy the complete contents of
`numberguard-form-validation.js` (without a `<script>` tag) into the
**Custom JavaScript** field of the `NumberGuard Add Phone` basic form. Power
Pages renders that trusted form-specific source inline; `add-number.html` no
longer references a separate JavaScript web file. Keep the form wrapper and
its `data-*-id` attributes from `add-number.html`. This requires reuploading
the updated page copy as well as configuring the basic form. Verify site CSP
allows the platform-rendered form script; do not weaken CSP or bypass CAPTCHA.
Its checks extend the native form and do not create records, assign contact
IDs, enforce authorization, or use the Web API.

For the enhanced data model, the native component JSON key is
`registerstartupscript`, stored in the basic form's
`mspp_registerstartupscript` Memo column. Read that column back to verify the
installed source. `mspp_customjavascript` is not a valid field.

## Data and rendering contract

The authenticated dashboard queries `ng_registeredphone`, filtered by
`ng_contact = user.id`. `ng_name`, `ng_phonenumber`, and `ng_device` are
rendered with HTML escaping. Device description is user-provided, not a
carrier or device-ownership assertion. All listed numbers display **Pending
verification** and voice enrollment **Unknown / Not verified**. The page does
not query or display `ng_enrollmentstatus`, `ng_evidencecheckedon`,
`ng_voicecontact`, or voice profiles. Even a stored positive value cannot make
the current page claim enrollment. The backend's current status is Unknown;
missing evidence is not proof of non-enrollment.

The unchanged voice topic searches `contact.telephone1` for the first exact
match; it does not search `ng_registeredphone`. Additional-number call routing
is not verified and no shadow contacts will be created. Neither registration
nor a call establishes number protection, device enrollment, identity, or
successful voice enrollment. Do not equate phone matching to authorization.
Any future positive-status presentation requires separately verified per-number
evidence, lifecycle handling, authorization, and a reviewed frontend change.

The query orders by `ng_registeredphoneid` and uses simple pagination of 50
rows, with page numbers bounded at 1,000. Confirm that
`ng_registeredphoneid` is the actual unique primary key before deployment;
the user-supplied schema did not specify the primary key. If different, replace
both its attribute and ordering in the dashboard. Test paging on the actual
site; if the 50,000-record simple-paging bound is insufficient, implement
supported cookie paging. Rows may move between requests as data changes.

## Mandatory deployment gates

1. Configure authenticated page access and a **Contact-scoped** table
   permission for `ng_registeredphone` through the `ng_contact` relationship,
   with only the read/create and association privileges required by the form.
   Liquid's `user.id` condition is defense in depth, **not authorization**.
   Ensure no anonymous, global, account-wide, or other role grants broader
   access. The reported anonymous redirect alone does not establish
   contact-scoped data isolation. Verify server behavior by reading and
   attempting direct access as two separate contacts and anonymously, including
   the underlying endpoints.
2. Configure the `NumberGuard Add Phone` basic form in **Insert** mode for
   `ng_registeredphone`, showing only `ng_name`, `ng_phonenumber`, and
   `ng_device`. In **Additional Settings**, enable **Associate Current Portal
   User** and set **Portal User Lookup Column** to `ng_contact`. Verify the
   created record is associated on the server to the authenticated contact,
   cannot be assigned to another contact by crafted form submissions, and that
   errors remain visible. Do not expose a contact or voice-contact selector or
   evidence fields. Configure success feedback and navigation to `/my-numbers/`.
3. Enforce server-side ownership immutability and prevent customers from
   writing `ng_voicecontact`, `ng_enrollmentstatus`, and
   `ng_evidencecheckedon`, through any enabled interface, not just the form.
   Verify direct create/update attempts with forged owner, voice contact,
   enrollment status, and timestamp are rejected or safely overwritten.
   Grant the trusted backend only the necessary rights to maintain evidence.
4. The parent reports that the server accepts demo fixtures
   `+12025550100`–`+12025550199`; the page shows `+12025550101` as an example,
   not a claim that the fixture can receive a call. The in-page checks are
   general input hygiene, not a substitute for server rules: label 1–60
   characters, 10–15 phone digits, and optional device up to 100 characters.
   The plugin is authoritative and can be more restrictive. These checks do
   not prove phone ownership. Confirm rendered control IDs match the three
   logical names, `Page_Validators` runs, and server errors are visible.
5. Test the deployed page template, narrow layouts, accessibility, registration,
   sign-in, account isolation, and add/refresh behavior with approved demo
   data. Confirm all rows remain pending/unknown regardless of stored evidence
   values and that every page discloses the additional-number routing
   limitation. The requested call is from the added number, but first-call
   routing or enrollment success is not guaranteed.

The site visibility and identity plan are separate deployment decisions.
Local sign-in is demonstration-only and not a production identity
recommendation. No changes to the voice agent are included.

## References and checks

- [Table permissions](https://learn.microsoft.com/en-us/power-pages/security/table-permissions)
- [Basic forms and current portal user association](https://learn.microsoft.com/en-us/power-pages/configure/basic-forms)
- [Liquid FetchXML](https://learn.microsoft.com/en-us/power-pages/configure/liquid/template-tags)
- [Dataverse Liquid tags / entityform](https://learn.microsoft.com/en-us/power-pages/configure/liquid/dataverse-liquid-tags)
- [Liquid escape and date filters](https://learn.microsoft.com/en-us/power-pages/configure/liquid/liquid-filters)
- [Custom form JavaScript and validators](https://learn.microsoft.com/en-us/power-pages/configure/add-custom-javascript)

Run `node --test portal\test_site_assets.js` from the repository root. Tests
inspect source contracts and exercise JavaScript validation, but do not execute
Power Pages Liquid, native form submissions, or Dataverse authorization.

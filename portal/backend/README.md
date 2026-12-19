# NumberGuard registration validation backend

This package validates a number and maintains an **Unknown** evidence state.
It does not create Contacts, query authentication profiles, access voiceprints,
make calls, or change voice agents. Additional-number call-in and unenrollment
are **unverified and blocked**: the existing topic selects the first Contact
matching `telephone1`, without established uniqueness, while unenrollment uses
a different `From.Id`. Registration is not phone ownership or identity proof.
Do not present additional numbers as ready to call or enrolled.

## Schema and access prerequisites

The parent-provisioned `ng_registeredphone` table is organization-owned, with
required `ng_name`, `ng_phonenumber`, and `ng_contact` (Contact lookup);
optional `ng_device`, `ng_enrollmentstatus`, `ng_voicecontact` (Contact
lookup), and `ng_evidencecheckedon`. Relationships are
`ng_contact_registeredphone_ng_contact` and
`ng_contact_registeredphone_ng_voicecontact`.

The Power Pages native form must associate the signed-in portal Contact
server-side with `ng_contact`; never accept browser-supplied ownership. Set
contact-scoped table permissions using the **owner** relationship for all
portal access, restrict the Web API to read-only, and exclude protected fields
from writable forms. Test tenant-specific effective permissions with two
separate portal identities and an anonymous user before enabling the form.
The plug-in only validates the supplied lookup's type and presence. It cannot
identify the portal Contact from Dataverse's execution context or authorize
the association. An organization-owned Dataverse table does not itself
provide per-contact isolation.

Create sets `ng_enrollmentstatus` to `Unknown` after rejecting supplied
evidence fields. It leaves `ng_voicecontact` and `ng_evidencecheckedon`
unset. Updates to all three evidence fields and `ng_contact` are rejected
even when null or unchanged. The phone may be updated, but is validated and
canonicalized just like a new number; a device or name update is allowed.
Existing rows are not migrated or corrected. The portal must display Unknown
for absent or untrusted evidence, and must not treat pre-existing status or
lookup values as valid evidence. Protect all other write paths from bypassing
the plug-in; do not allow other automation to populate these fields. Future
authoritative evidence needs a separately designed and reviewed mechanism.

Blank unsecure configuration accepts only new or changed numbers in the
reserved `+1 202 555 0100`–`+1 202 555 0199` range. Exact unsecure
configuration `allow-e164` permits E.164 or formatted 10/11-digit NANP
instead. Use the same configuration on both steps; unknown configuration
fails closed. Existing numbers are not checked unless updated. Syntax
validation alone establishes neither allocation nor ownership.

This backend does not prevent duplicate registrations or prevent a Contact
from sharing a number. Use additional reviewed controls if deduplication is
required; a number is never an authorization key.

## Build and package

In PowerShell from this directory, a clean clone needs a local development
signing key before its first build:

```powershell
.\generate-dev-key.ps1
dotnet build .\NumberGuard.Plugins.Tests\NumberGuard.Plugins.Tests.csproj -c Release
.\NumberGuard.Plugins.Tests\bin\Release\net462\NumberGuard.Plugins.Tests.exe
.\package.ps1
```

The key-generation script refuses to overwrite an existing
`NumberGuard.Plugins\NumberGuard.Demo.snk`; omit that command when the key
already exists. It creates a new 2048-bit RSA CSP private-key blob, so each
new development key yields a **different public key token** and assembly
identity. Never commit or share the private key. The ignore rules exclude
`.snk` files and build/package outputs, but Git ignore does not protect a
previously tracked or force-added key; review staged files before committing.
For updates to the existing deployment use its securely retained **original**
key, not a newly generated development key. Securely back up that key outside
the repository. Losing it or signing with another key changes assembly
identity; do not assume PAC can update the existing registration with a new
token. The project fails with an explicit instruction if the key is missing.

The strongly named .NET Framework 4.6.2 assembly is
`NumberGuard.Plugins\bin\Release\net462\NumberGuard.Plugins.dll`; the ZIP is
`dist\NumberGuard.Plugin.Package.zip`. The ZIP is a handoff, **not** an
importable Dataverse solution or PAC NuGet package. Strong naming is not an
authorization mechanism, but its private key still requires protection.

## Registration handoff

The parent workstream reports that the signed assembly and both steps below
are registered in the demo environment and passed initial write smoke checks.
This package does not itself deploy or verify the live environment. For a new
environment, register the assembly in Dataverse's sandbox with the Plug-in
Registration Tool or Power Platform Tools. Configure both synchronous steps
on `ng_registeredphone` to run as the **calling user**:

| Class | Message | Stage | Filtering attributes |
|---|---|---|---|
| `NumberGuard.Plugins.GuardWrites` | Create | PreOperation (20) | not applicable |
| `NumberGuard.Plugins.GuardWrites` | Update | PreOperation (20) | none; inspect every update |

Both steps are needed: Create initializes and validates, Update enforces
immutability and validates phone edits. There are **no** PostOperation,
Retrieve, or RetrieveMultiple steps. Verify both steps, normal-caller
privileges, immutable fields, form owner association, and cross-contact
isolation in the target environment before use. Do not register any step from
an older handoff; ensure any earlier test-only deployment is removed or
disabled by an authorized operator before use.

The installed PAC 2.16.1 `plugin push` help requires an existing plug-in
assembly ID. After initial registration, this verified command shape updates
that assembly; it performs a live change and has **not** been run here:

```powershell
& 'C:\Users\efbarbat\.scout\copilot\session-state\41595ab6-a6b8-4cd3-8af4-42f61b88d37a\files\pac-cli\pac.exe' plugin push --environment '<environment-url>' --pluginId '<existing-assembly-id>' --pluginFile '.\NumberGuard.Plugins\bin\Release\net462\NumberGuard.Plugins.dll' --type Assembly
```

PAC push does not configure these steps or table permissions. Include the
assembly and steps in a reviewed Dataverse solution for promotion. Do not
import the handoff ZIP with `pac solution import`.

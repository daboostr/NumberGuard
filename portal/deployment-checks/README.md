# Offline deployment checks

This is a separate, reviewable contract harness. It does not contain a Power
Pages site export, modify live settings, call cloud services, or claim that a
deployment or customer workflow was tested. The sample manifest and scenario
fixtures are synthetic. Replace neither with customer data nor credentials.

The JSON is this harness's review contract, not a native Power Pages deployment
manifest. It records the enhanced data model and required server-side security
invariants: anonymous access denied, authenticated number access scoped to the
authenticated Contact, immutable Contact association, and read-only enrollment
evidence. Missing enrollment evidence resolves to `unknown`. Registration
phone data is unverified and registration does not imply voice enrollment.
Phone syntax checks do not verify ownership, identity, or reachability.

From the repository root, validate the example contract and run its tests:

```sh
python portal/deployment-checks/deployment_checks.py
python -m unittest discover -s portal/deployment-checks -p 'test_*.py' -v
```

The in-memory reference model makes no platform, network, or phone calls. Passing
checks validate only this declared contract and its synthetic test model; they
do not establish that a live server or Power Pages configuration enforces it.

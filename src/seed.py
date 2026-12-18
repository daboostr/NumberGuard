"""Explicit synthetic fixture administration, never real authentication."""

import json
from dataclasses import asdict
from pathlib import Path

from src.contracts import Authority, Principal, Session, DOMAIN, PROFILE
from src.schema import SCHEMA
from src.store import connect


def create_database(path, *, generation="g-one"):
    """Create a new isolated generation; never overwrite or restore a store."""
    from scripts.validate_contract_vectors import canonical_intent, intent_digest

    path = Path(path)
    # The fixture module supplies the reviewed positive bytes, not its envelope shape.
    from scripts.validate_contract_vectors import positive_sim_intent
    intent = positive_sim_intent()
    intent["generation_id"] = generation
    for field in ("customer_subject_ref", "initiator_person_ref", "initiator_principal_ref"):
        intent[field]["generation_id"] = generation
    canonical = canonical_intent(intent)
    digest = intent_digest(intent)
    with path.open("xb"):
        pass
    connection = connect(path)
    try:
        connection.executescript(SCHEMA)
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "INSERT INTO metadata VALUES(1,?,?,?,?,?,?,?,?,?,?)",
            (generation, DOMAIN, PROFILE, "synthetic-epoch-1", 1000, 1000, 1000, 1, 1, 0),
        )
        principals = [
            Principal("a-customer", "p-customer", "p-customer", "account-one", "line-one",
                      ("intent.create", "transaction.execute_request", "transaction.consent",
                       "transaction.stop", "resource.hold_request", "transaction.read"), 2_000_000, True),
            Principal("a-approver", "p-approver", "p-approver", "account-one", "line-one",
                      ("transaction.approve",), 2_000_000, True),
            Principal("a-verifier", None, None, "account-one", "line-one",
                      ("evidence.issue",), 2_000_000, True),
            Principal("a-grant-issuer", None, None, "account-one", "line-one",
                      ("grant.issue",), 2_000_000, True),
        ]
        for channel in ("online", "retail_dealer", "care"):
            executor = f"service-{channel}"
            principals.append(Principal(executor, None, None, "account-one", "line-one",
                                        ("carrier.execute",), 2_000_000, True))
            session = Session(f"session-{channel}", "a-customer", executor, channel,
                              "account-one", "line-one", 2_000_000, True)
            connection.execute("INSERT INTO sessions VALUES(?,?)",
                               (session.id, json.dumps(asdict(session))))
        for principal in principals:
            connection.execute("INSERT INTO principals VALUES(?,?)",
                               (principal.id, json.dumps(asdict(principal))))
        records = [
            Authority("evidence-one", "evidence", intent["transaction_id"], digest, "customer-link",
                      "a-customer", "a-verifier", "enrolled_independent_authenticator/1",
                      (), 1000, 901000, True, PROFILE),
            Authority("consent-one", "consent", intent["transaction_id"], digest, "customer-link",
                      "a-customer", "a-verifier", "confirm",
                      ("evidence-one",), 1000, 601000, True, PROFILE),
            Authority("approval-one", "approval", intent["transaction_id"], digest, "customer-link",
                      "a-approver", "a-verifier", "approve",
                      ("evidence-one", "consent-one"), 1000, 601000, True, PROFILE),
            Authority("grant-one", "grant", intent["transaction_id"], digest, "customer-link",
                      "a-customer", "a-grant-issuer", "execute",
                      ("evidence-one", "consent-one", "approval-one"), 1000, 121000, True, PROFILE),
            Authority("stop-proof-one", "stop", intent["transaction_id"], digest, "customer-link",
                      "a-customer", "a-verifier", "stop_only_independent/1",
                      (), 1000, 601000, True, PROFILE),
        ]
        for record in records:
            connection.execute("INSERT INTO authorities VALUES(?,?)",
                               (record.id, json.dumps(asdict(record))))
        connection.execute(
            "INSERT INTO intents VALUES(?,?,?,?,?,?,?,?,?)",
            (intent["transaction_id"], canonical, digest, "Ready", "evidence-one",
             "consent-one", "approval-one", "grant-one", 0),
        )
        bodies = {
            "account-one": {"subscriber_id": "subscriber-one", "security_scope_id": "scope-one"},
            "subscriber-one": {"account_id": "account-one", "security_scope_id": "scope-one",
                               "customer_subject_id": "customer-link",
                               "customer_person_id": "p-customer",
                               "customer_principal_id": "a-customer"},
            "line-one": {"account_id": "account-one", "subscriber_id": "subscriber-one",
                         "sim_profile_id": "sim-old", "binding_id": "binding-old",
                         "binding_version": 1, "status": "active", "port_state": "none"},
            "sim-old": {"line_id": "line-one", "binding_id": "binding-old",
                        "binding_version": 1, "eligible": True},
            "sim-new": {"line_id": None, "binding_id": None, "binding_version": None,
                        "eligible": True},
        }
        for resource in intent["expected_resources"]:
            connection.execute("INSERT INTO resources VALUES(?,?,?,?)",
                               (resource["resource_kind"], resource["resource_id"], resource["version"],
                                json.dumps(bodies[resource["resource_id"]])))
        connection.execute("INSERT INTO protections VALUES('stop',?,'clear')",
                           (intent["transaction_id"],))
        connection.execute("INSERT INTO protections VALUES('hold','subscriber-one','clear')")
        connection.commit()
    except (ValueError, KeyError, TypeError, OSError):
        connection.rollback()
        raise
    finally:
        connection.close()
    return intent

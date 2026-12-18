"""Bounded NG-TAC intent parser/byte fixtures, not transaction authorization.

Registry-derived resource completeness, ownership, delegation validity, current
authority and randomness of authority IDs must be checked by the trusted boundary.
Protective/audit wire schemas remain unspecified; this module does not invent them.
"""

import copy
import hashlib
import json
import re
from pathlib import Path


PREFIX = b"NG-TAC/0.1.1-draft:intent:"
MAX_BYTES = 16_384
REF_FIELDS = {"generation_id", "record_id", "record_version"}
RESOURCE_FIELDS = {"resource_kind", "resource_id", "version"}
RESOURCE_KINDS = {
    "account_security", "subscriber_security", "line", "sim_profile",
    "port_destination",
}
ID_FIELDS = {
    "generation_id", "security_domain_id", "transaction_id", "account_id",
    "subscriber_id", "security_scope_id", "source_line_id", "execution_audience",
}
REF_NAMES = {
    "customer_subject_ref", "representative_ref", "initiator_principal_ref",
    "initiator_person_ref", "predecessor_transaction_ref",
}
NULLABLE = {"representative_ref", "predecessor_transaction_ref"}
INTENT_FIELDS = ID_FIELDS | REF_NAMES | {
    "contract_version", "policy_profile_version", "request_version", "operation",
    "operation_version", "purpose", "exact_change", "expected_resources",
    "origin_channel", "created_at", "transaction_deadline",
}
SIM_FIELDS = {
    "line_id", "old_sim_binding_id", "old_sim_binding_version",
    "new_sim_profile_id", "new_sim_profile_version", "activation_kind",
    "old_line_status", "new_line_status",
}
PORT_FIELDS = {
    "line_id", "old_port_state", "old_port_state_version", "receiving_carrier_id",
    "receiving_account_id", "destination_route_id", "destination_route_version",
    "transfer_mode", "new_port_state",
}


class ContractVectorError(ValueError):
    """Malformed or structurally unsupported contract input."""


def _require(condition, message):
    if not condition:
        raise ContractVectorError(message)


def _fields(value, expected):
    _require(type(value) is dict, "Expected an object")
    _require(set(value) == expected, "Missing or unknown object fields")


def _ascii_tree(value, depth=0):
    _require(depth <= 16, "Input nesting exceeds bounded intent shape")
    if type(value) is dict:
        for key, child in value.items():
            _require(type(key) is str, "Object key must be text")
            _ascii_tree(key, depth + 1)
            _ascii_tree(child, depth + 1)
    elif type(value) is list:
        for child in value:
            _ascii_tree(child, depth + 1)
    elif type(value) is str:
        _require(all(32 <= ord(char) <= 126 for char in value),
                 "Authorization strings must be printable ASCII")
    else:
        _require(value is None or type(value) is int,
                 "Only integers and declared nulls are allowed")


def _id(value):
    _require(type(value) is str and
             re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", value) is not None,
             "Invalid OpaqueId")


def _integer(value, low=1, high=2_147_483_647):
    _require(type(value) is int and low <= value <= high, "Invalid integer range/type")


def _enum(value, allowed):
    _require(type(value) is str and value in allowed, "Unknown enum/version literal")


def _ref(value, generation=None):
    _fields(value, REF_FIELDS)
    _id(value["generation_id"])
    _id(value["record_id"])
    _integer(value["record_version"])
    if generation is not None:
        _require(value["generation_id"] == generation, "Cross-generation Ref")


def _encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def canonical_ref(value: dict) -> bytes:
    _ascii_tree(value)
    _ref(value)
    return _encode(value)


def _validate_intent(intent):
    _ascii_tree(intent)
    _fields(intent, INTENT_FIELDS)
    for name in ID_FIELDS:
        _id(intent[name])
    for name in REF_NAMES:
        if intent[name] is None and name in NULLABLE:
            continue
        _ref(intent[name], intent["generation_id"])
    _enum(intent["contract_version"], {"NG-TAC/0.1.1-draft"})
    _enum(intent["policy_profile_version"], {"synthetic-high-risk/0.1"})
    for name in ("request_version", "operation_version"):
        _integer(intent[name], 1, 1)
    _enum(intent["origin_channel"], {"online", "retail_dealer", "care", "internal"})
    for name in ("created_at", "transaction_deadline"):
        _integer(intent[name], 0, 2**63 - 1)
    _require(intent["transaction_deadline"] - intent["created_at"] == 1_800_000,
             "Profile requires a fixed 30-minute deadline")
    operation = intent["operation"]
    _enum(operation, {"SIM_REPLACE", "PORT_OUT"})
    change = intent["exact_change"]
    _fields(change, SIM_FIELDS if operation == "SIM_REPLACE" else PORT_FIELDS)
    for name, value in change.items():
        if name.endswith("_id"):
            _id(value)
        elif name.endswith("_version"):
            _integer(value)
    _require(change["line_id"] == intent["source_line_id"], "Source line mismatch")
    if operation == "SIM_REPLACE":
        _enum(intent["purpose"], {"customer_replacement", "reviewed_recovery"})
        _enum(change["activation_kind"], {"physical", "esim"})
        _enum(change["old_line_status"], {"active"})
        _enum(change["new_line_status"], {"active"})
    else:
        _enum(intent["purpose"], {"customer_port_out", "reviewed_recovery"})
        _enum(change["old_port_state"], {"none"})
        _enum(change["new_port_state"], {"accepted"})
        _enum(change["transfer_mode"], {"simulated_accept"})
    resources = intent["expected_resources"]
    _require(type(resources) is list and 1 <= len(resources) <= 8,
             "Expected 1..8 explicit resources")
    identities = set()
    versions = {}
    for resource in resources:
        _fields(resource, RESOURCE_FIELDS)
        _enum(resource["resource_kind"], RESOURCE_KINDS)
        _id(resource["resource_id"])
        _integer(resource["version"])
        identity = (resource["resource_kind"], resource["resource_id"])
        _require(identity not in identities, "Duplicate resource identity")
        identities.add(identity)
        versions[identity] = resource["version"]
    required = {
        ("account_security", intent["account_id"]),
        ("subscriber_security", intent["subscriber_id"]),
        ("line", intent["source_line_id"]),
    }
    if operation == "SIM_REPLACE":
        target = ("sim_profile", change["new_sim_profile_id"])
        target_version = change["new_sim_profile_version"]
        _require(sum(kind == "sim_profile" for kind, _ in identities) >= 2,
                 "SIM requires old and new profile resources")
    else:
        target = ("port_destination", change["destination_route_id"])
        target_version = change["destination_route_version"]
    _require(required | {target} <= identities, "Missing required resource")
    _require(versions[target] == target_version, "Target resource version mismatch")


def canonical_intent(intent: dict) -> bytes:
    """Validate structural intent shape and return canonical bytes, without mutation."""
    _validate_intent(intent)
    normalized = dict(intent)
    normalized["expected_resources"] = sorted(
        intent["expected_resources"],
        key=lambda resource: (resource["resource_kind"], resource["resource_id"]),
    )
    encoded = _encode(normalized)
    _require(len(encoded) <= MAX_BYTES, "Intent exceeds encoded input limit")
    return encoded


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "Duplicate object member")
        result[key] = value
    return result


def _reject_number(_):
    raise ContractVectorError("Floating point/nonfinite numbers are forbidden")


def _parse_integer(token):
    _require(token != "-0" and len(token) <= 20, "Nonminimal/oversize integer")
    return int(token)


def parse_intent(data: bytes) -> dict:
    """Parse strict bounded UTF-8 JSON and validate before returning any intent."""
    _require(type(data) is bytes, "Input must be bytes")
    _require(len(data) <= MAX_BYTES, "Encoded input exceeds 16384 bytes")
    try:
        intent = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs,
                            parse_float=_reject_number, parse_constant=_reject_number,
                            parse_int=_parse_integer)
        canonical_intent(intent)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ContractVectorError("Invalid UTF-8/JSON or excessive nesting") from error
    return intent


def intent_digest(intent: dict) -> str:
    """Hash only a validated canonical intent; this confers no authority."""
    return hashlib.sha256(PREFIX + canonical_intent(intent)).hexdigest()


def load_vectors():
    path = Path(__file__).resolve().parent.parent / "fixtures" / "contract-vectors.json"
    return json.loads(path.read_text(encoding="utf-8"))


def positive_sim_intent() -> dict:
    """Return a fresh validated synthetic V-CAN-01, never a shared mutable object."""
    return parse_intent(load_vectors()["sim"]["canonical"].encode("ascii"))


def materialize_vector(fixtures, vector):
    """Apply fixture-only root replacements; not an application patch protocol."""
    intent = json.loads(fixtures["sim"]["canonical"])
    intent.update(copy.deepcopy(vector.get("replace", {})))
    return intent


def validate_vectors():
    fixtures = load_vectors()
    base = fixtures["sim"]
    intent = parse_intent(base["canonical"].encode("ascii"))
    _require(canonical_intent(intent) == base["canonical"].encode("ascii"),
             "SIM canonical bytes changed")
    _require(len(canonical_intent(intent)) == 1493, "SIM byte length changed")
    for vector in [base] + fixtures["derived_intents"]:
        candidate = materialize_vector(fixtures, vector)
        _require(intent_digest(candidate) == vector["sha256"],
                 "Digest mismatch: " + vector["id"])
    _require(canonical_ref(fixtures["ref"]["input"]).decode("ascii") ==
             fixtures["ref"]["canonical"], "Ref canonical bytes changed")
    for vector in fixtures["invalid_parser"]:
        original = base["canonical"]
        _require(original.count(vector["find"]) == 1, "Ambiguous negative recipe")
        encoded = original.replace(vector["find"], vector["replace"]).encode("utf-8")
        try:
            parse_intent(encoded)
        except ContractVectorError:
            continue
        raise ContractVectorError("Accepted invalid parser vector: " + vector["id"])
    return fixtures


if __name__ == "__main__":
    try:
        checked = validate_vectors()
    except (ContractVectorError, OSError, KeyError) as error:
        raise SystemExit(f"FAIL: {error}")
    print(f"PASS: {1 + len(checked['derived_intents'])} intent vectors and 1 Ref component")
    print(f"PASS: {len(checked['invalid_parser'])} invalid parser vectors rejected")
    print("Structural/parser fixtures only; no product authorization tests or full G-CONTRACT.")
    for gap in checked["blocked_vectors"]:
        print(f"BLOCKED {gap['id']}: {gap['reason']}")

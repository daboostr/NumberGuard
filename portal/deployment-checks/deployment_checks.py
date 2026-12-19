"""Offline checks for a NumberGuard Power Pages deployment contract.

This module validates a review manifest and exercises an in-memory reference
contract. It does not inspect or deploy a live Power Pages site.
"""

import argparse
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Mapping


DEFAULT_MANIFEST = Path(__file__).with_name("example-manifest.json")
PHONE_PATTERN = re.compile(r"^\+[1-9][0-9]{7,14}$")
_UNSET = object()


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _require_path(manifest, path, expected):
    value = manifest
    try:
        for key in path.split("."):
            value = value[key]
    except (KeyError, TypeError):
        raise ValueError(f"Missing manifest value: {path}") from None
    _require(
        type(value) is type(expected) and value == expected,
        f"{path} must be {expected!r}.",
    )


def validate_manifest(manifest):
    """Validate the enhanced-model and server-enforced security contract."""
    _require(isinstance(manifest, dict), "Manifest must be a JSON object.")
    _require_path(manifest, "formatVersion", 1)
    _require_path(manifest, "deployment.dataModel", "enhanced")
    site_identifier = manifest.get("deployment", {}).get("siteIdentifier")
    _require(
        isinstance(site_identifier, str) and bool(site_identifier.strip()),
        "deployment.siteIdentifier must be a non-empty string.",
    )

    _require_path(manifest, "number.multiplePerContact", True)
    for key in ("contactLookup", "phoneColumn", "deviceColumn"):
        value = manifest.get("number", {}).get(key)
        _require(
            isinstance(value, str) and bool(value.strip()),
            f"number.{key} must be a non-empty string.",
        )
    _require_path(manifest, "number.contactAssociationImmutable", True)

    _require_path(manifest, "enrollment.readOnly", True)
    _require_path(manifest, "enrollment.evidenceRequired", True)
    _require_path(manifest, "enrollment.unknownWithoutEvidence", "unknown")
    for key in ("contactLookup", "statusColumn"):
        value = manifest.get("enrollment", {}).get(key)
        _require(
            isinstance(value, str) and bool(value.strip()),
            f"enrollment.{key} must be a non-empty string.",
        )

    security_contract = {
        "security.enforcement": "server",
        "security.anonymous.read": "deny",
        "security.anonymous.write": "deny",
        "security.authenticated.numberRead": "own-contact",
        "security.authenticated.numberCreate": "own-contact",
        "security.authenticated.numberUpdate": "own-contact",
        "security.authenticated.contactAssociation": "immutable",
        "security.authenticated.enrollmentRead": "own-contact",
        "security.authenticated.enrollmentWrite": "deny",
        "registration.phoneVerified": False,
        "registration.impliesVoiceEnrollment": False,
    }
    for path, expected in security_contract.items():
        _require_path(manifest, path, expected)


def load_manifest(path=DEFAULT_MANIFEST):
    with Path(path).open(encoding="utf-8") as manifest_file:
        return json.load(manifest_file)


def validate_phone(phone):
    """Check E.164 syntax only; this does not verify ownership or reachability."""
    if not isinstance(phone, str) or not PHONE_PATTERN.fullmatch(phone):
        raise ValueError("Phone number must use E.164 syntax.")


def validate_device(device):
    if (
        not isinstance(device, str)
        or not device.strip()
        or len(device) > 80
        or not all(character.isprintable() for character in device)
    ):
        raise ValueError("Device name must be 1-80 printable characters.")


@dataclass(frozen=True)
class Principal:
    contact_id: str | None


@dataclass(frozen=True)
class NumberRecord:
    number_id: str
    contact_id: str
    phone: str
    device: str


class ContactScopedPortal:
    """Synthetic in-memory reference model for the declared server contract."""

    def __init__(self, enrollment_evidence: Mapping[str, str] | None = None):
        self._numbers = {}
        self._enrollment_evidence = dict(enrollment_evidence or {})

    @staticmethod
    def _authenticated_contact(principal):
        if not isinstance(principal, Principal) or not principal.contact_id:
            raise PermissionError("Authentication is required.")
        return principal.contact_id

    def list_numbers(self, principal):
        contact_id = self._authenticated_contact(principal)
        return tuple(
            record
            for record in self._numbers.values()
            if record.contact_id == contact_id
        )

    def read_number(self, principal, number_id):
        contact_id = self._authenticated_contact(principal)
        record = self._numbers.get(number_id)
        if record is None or record.contact_id != contact_id:
            raise PermissionError("Number is not available to this Contact.")
        return record

    def add_number(self, principal, phone, device, *, contact_id=_UNSET):
        authenticated_contact_id = self._authenticated_contact(principal)
        if contact_id is not _UNSET:
            raise PermissionError("Contact association comes from authentication.")
        validate_phone(phone)
        validate_device(device)
        number_id = f"synthetic-number-{len(self._numbers) + 1}"
        record = NumberRecord(number_id, authenticated_contact_id, phone, device)
        self._numbers[number_id] = record
        return record

    def update_number(
        self, principal, number_id, *, phone=None, device=None, contact_id=_UNSET
    ):
        authenticated_contact_id = self._authenticated_contact(principal)
        record = self._numbers.get(number_id)
        if record is None or record.contact_id != authenticated_contact_id:
            raise PermissionError("Number is not available to this Contact.")
        if contact_id is not _UNSET:
            raise PermissionError("Contact association is immutable.")
        if phone is None and device is None:
            raise ValueError("At least one mutable number field is required.")
        if phone is not None:
            validate_phone(phone)
        if device is not None:
            validate_device(device)
        updated = replace(
            record,
            phone=record.phone if phone is None else phone,
            device=record.device if device is None else device,
        )
        self._numbers[number_id] = updated
        return updated

    def enrollment_status(self, principal):
        contact_id = self._authenticated_contact(principal)
        return self._enrollment_evidence.get(contact_id, "unknown")

    def write_enrollment_status(self, principal, status):
        self._authenticated_contact(principal)
        raise PermissionError("Enrollment status is read-only.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "manifest",
        nargs="?",
        default=DEFAULT_MANIFEST,
        type=Path,
        help="review-contract JSON manifest (default: example-manifest.json)",
    )
    args = parser.parse_args(argv)
    validate_manifest(load_manifest(args.manifest))
    print("Deployment contract is valid; no live deployment was tested.")


if __name__ == "__main__":
    main()

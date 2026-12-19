import copy
import unittest
from pathlib import Path

from deployment_checks import (
    ContactScopedPortal,
    Principal,
    load_manifest,
    validate_device,
    validate_manifest,
    validate_phone,
)


MANIFEST_PATH = Path(__file__).with_name("example-manifest.json")
SYNTHETIC_CONTACT_A = "synthetic-contact-a"
SYNTHETIC_CONTACT_B = "synthetic-contact-b"


class DeploymentManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = load_manifest(MANIFEST_PATH)

    def test_synthetic_enhanced_model_manifest_is_valid(self):
        validate_manifest(self.manifest)
        self.assertEqual(self.manifest["deployment"]["siteIdentifier"], "synthetic-review-site")

    def test_rejects_non_enhanced_model(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["deployment"]["dataModel"] = "standard"
        with self.assertRaises(ValueError):
            validate_manifest(manifest)

    def test_manifest_values_must_have_expected_types(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["formatVersion"] = True
        with self.assertRaises(ValueError):
            validate_manifest(manifest)

    def test_rejects_anonymous_or_client_only_access(self):
        for path, value in (
            (("security", "anonymous", "read"), "own-contact"),
            (("security", "enforcement"), "browser-only"),
            (("security", "authenticated", "numberRead"), "all"),
        ):
            with self.subTest(path=path):
                manifest = copy.deepcopy(self.manifest)
                target = manifest
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                with self.assertRaises(ValueError):
                    validate_manifest(manifest)

    def test_rejects_mutable_association_or_enrollment_writes(self):
        for path, value in (
            (("number", "contactAssociationImmutable"), False),
            (("enrollment", "readOnly"), False),
            (("security", "authenticated", "enrollmentWrite"), "own-contact"),
        ):
            with self.subTest(path=path):
                manifest = copy.deepcopy(self.manifest)
                target = manifest
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                with self.assertRaises(ValueError):
                    validate_manifest(manifest)

    def test_registration_is_not_voice_enrollment(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["registration"]["impliesVoiceEnrollment"] = True
        with self.assertRaises(ValueError):
            validate_manifest(manifest)

    def test_missing_evidence_must_remain_unknown(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["enrollment"]["unknownWithoutEvidence"] = "not-enrolled"
        with self.assertRaises(ValueError):
            validate_manifest(manifest)


class SyntheticPortalContractTests(unittest.TestCase):
    def setUp(self):
        self.portal = ContactScopedPortal(
            enrollment_evidence={SYNTHETIC_CONTACT_B: "EnrollSuccess"}
        )
        self.contact_a = Principal(SYNTHETIC_CONTACT_A)
        self.contact_b = Principal(SYNTHETIC_CONTACT_B)

    def test_anonymous_reads_and_writes_are_denied(self):
        anonymous = Principal(None)
        with self.assertRaises(PermissionError):
            self.portal.list_numbers(anonymous)
        with self.assertRaises(PermissionError):
            self.portal.add_number(anonymous, "+15555550101", "synthetic-device")
        with self.assertRaises(PermissionError):
            self.portal.enrollment_status(anonymous)

    def test_contacts_cannot_read_or_update_each_others_numbers(self):
        number = self.portal.add_number(
            self.contact_b, "+15555550101", "synthetic-device-b"
        )
        self.assertEqual(self.portal.list_numbers(self.contact_a), ())
        with self.assertRaises(PermissionError):
            self.portal.read_number(self.contact_a, number.number_id)
        with self.assertRaises(PermissionError):
            self.portal.update_number(
                self.contact_a, number.number_id, device="attempted-cross-contact-write"
            )

    def test_contact_association_is_derived_and_immutable(self):
        number = self.portal.add_number(
            self.contact_a, "+15555550102", "synthetic-device-a"
        )
        self.assertEqual(number.contact_id, SYNTHETIC_CONTACT_A)
        with self.assertRaises(PermissionError):
            self.portal.add_number(
                self.contact_a,
                "+15555550103",
                "synthetic-device-a",
                contact_id=SYNTHETIC_CONTACT_B,
            )
        with self.assertRaises(PermissionError):
            self.portal.update_number(
                self.contact_a,
                number.number_id,
                contact_id=SYNTHETIC_CONTACT_B,
            )
        self.assertEqual(
            self.portal.read_number(self.contact_a, number.number_id).contact_id,
            SYNTHETIC_CONTACT_A,
        )

    def test_enrollment_is_read_only_scoped_and_unknown_without_evidence(self):
        self.assertEqual(self.portal.enrollment_status(self.contact_a), "unknown")
        self.assertEqual(self.portal.enrollment_status(self.contact_b), "EnrollSuccess")
        with self.assertRaises(PermissionError):
            self.portal.write_enrollment_status(self.contact_b, "EnrollSuccess")
        self.assertEqual(self.portal.enrollment_status(self.contact_b), "EnrollSuccess")

    def test_contact_can_add_multiple_numbers(self):
        first = self.portal.add_number(
            self.contact_a, "+15555550104", "synthetic-phone"
        )
        second = self.portal.add_number(
            self.contact_a, "+15555550105", "synthetic-tablet"
        )
        self.assertEqual(
            {record.number_id for record in self.portal.list_numbers(self.contact_a)},
            {first.number_id, second.number_id},
        )

    def test_phone_and_device_fields_are_validated(self):
        for invalid_phone in ("5550106", "+0123456789", "+123", "+1234567890123456"):
            with self.subTest(phone=invalid_phone), self.assertRaises(ValueError):
                validate_phone(invalid_phone)
        for invalid_device in ("", "  ", "x" * 81, "phone\ninjected"):
            with self.subTest(device=invalid_device), self.assertRaises(ValueError):
                validate_device(invalid_device)
        validate_phone("+15555550106")
        validate_device("synthetic-device")

    def test_registration_and_phone_entry_do_not_establish_enrollment(self):
        self.portal.add_number(self.contact_a, "+15555550107", "synthetic-device")
        self.assertEqual(self.portal.enrollment_status(self.contact_a), "unknown")

    def test_fixtures_are_synthetic_and_use_reserved_test_numbers(self):
        self.assertTrue(SYNTHETIC_CONTACT_A.startswith("synthetic-"))
        self.assertTrue(SYNTHETIC_CONTACT_B.startswith("synthetic-"))
        for phone in ("+15555550101", "+15555550107"):
            self.assertRegex(phone, r"^\+155555501[0-9]{2}$")


if __name__ == "__main__":
    unittest.main()

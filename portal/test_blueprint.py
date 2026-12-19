import unittest

from portal.validate_blueprint import load_blueprint, validate_blueprint


class PortalBlueprintTests(unittest.TestCase):
    def test_requested_demo_configuration_and_fail_closed_gates(self):
        validate_blueprint(load_blueprint())

    def test_number_records_remain_unavailable_without_confirmed_mapping(self):
        blueprint = load_blueprint()
        blueprint["customerData"]["contactOwnershipRelationship"] = "contact_phone"
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

    def test_enrollment_status_remains_hidden_without_safe_authorization(self):
        blueprint = load_blueprint()
        blueprint["content"]["enrollmentStatus"]["display"] = "enabled"
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

    def test_known_status_column_does_not_assert_safe_contact_access(self):
        blueprint = load_blueprint()
        status = blueprint["content"]["enrollmentStatus"]
        self.assertTrue(status["authoritativeStatusColumnKnown"])
        self.assertEqual(status["statusColumn"], "msdyn_voicebiometricsenrollmentstatus")
        status["contactOwnershipAndAuthorizationConfirmed"] = True
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

    def test_phone_number_cannot_become_authorization_key(self):
        blueprint = load_blueprint()
        blueprint["security"]["phoneNumberLookupForIdentityOrAuthorization"] = True
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

    def test_candidate_profile_match_cannot_authorize_or_prove_absence(self):
        blueprint = load_blueprint()
        mapping = blueprint["customerData"]["candidateProfileContactMapping"]
        mapping["sufficientForAuthorization"] = True
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

        mapping["sufficientForAuthorization"] = False
        mapping["zeroMatchProvesNotEnrolled"] = True
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

    def test_rendered_forms_do_not_claim_submission_or_phone_field(self):
        blueprint = load_blueprint()
        live = blueprint["authentication"]["reportedLiveConfiguration"]
        live["loginSubmitted"] = True
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

        live["loginSubmitted"] = False
        live["businessPhoneFieldObserved"] = True
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

    def test_instructions_page_is_not_enrollment_or_redirect_evidence(self):
        blueprint = load_blueprint()
        page = blueprint["content"]["instructionsNavigationPage"]
        page["navigationType"] = "post-login"
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

        page["navigationType"] = "standalone"
        page["isPostLoginRedirect"] = True
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

        page["isPostLoginRedirect"] = False
        page["successfulEnrollmentVerified"] = True
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

    def test_voice_identifiers_do_not_unblock_portal_authorization(self):
        blueprint = load_blueprint()
        evidence = blueprint["customerData"]["voiceFlowEvidence"]
        evidence["actionPreservesCallerIdUnchanged"] = False
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

        evidence["actionPreservesCallerIdUnchanged"] = True
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)

    def test_live_security_audit_is_not_claimed_complete(self):
        blueprint = load_blueprint()
        audit = blueprint["security"]["liveAudit"]
        audit["comprehensive"] = True
        with self.assertRaises(ValueError):
            validate_blueprint(blueprint)


if __name__ == "__main__":
    unittest.main()

"""Validate the static, fail-closed Power Pages portal blueprint."""

import json
from pathlib import Path


BLUEPRINT_PATH = Path(__file__).with_name("portal-blueprint.json")


def load_blueprint():
    with BLUEPRINT_PATH.open(encoding="utf-8") as blueprint_file:
        return json.load(blueprint_file)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_blueprint(blueprint):
    require(
        blueprint["status"] == "reviewable-blueprint-not-deployed",
        "Blueprint must not claim deployment.",
    )
    require(blueprint["site"]["visibility"] == "private", "Site must remain private.")
    require(
        blueprint["site"]["dataModel"] == "enhanced",
        "Reported live site data model must remain enhanced.",
    )

    authentication = blueprint["authentication"]
    require(authentication["localLogin"] is True, "Local login is required for this demo.")
    require(authentication["externalLogin"] is True, "Private-site identity must remain enabled.")
    require(authentication["scope"] == "demonstration-only", "Local auth must remain demo-only.")
    reported_live_configuration = authentication["reportedLiveConfiguration"]
    require(
        reported_live_configuration["independentlyVerified"] is True,
        "Live settings must be identified as independently verified.",
    )
    expected_settings = {
        "Authentication/Registration/LocalLoginEnabled": True,
        "Authentication/Registration/LocalLoginDeprecated": False,
        "Authentication/Registration/Enabled": True,
        "Authentication/Registration/OpenRegistrationEnabled": True,
        "Authentication/Registration/InvitationEnabled": True,
        "Authentication/Registration/EmailConfirmationEnabled": True,
        "Authentication/Registration/ExternalLoginEnabled": True,
        "Authentication/Registration/AzureADLoginEnabled": True,
        "Authentication/Registration/TermsAgreementEnabled": False,
        "Authentication/Registration/ProfileRedirectEnabled": True,
    }
    require(
        reported_live_configuration["effectiveSettings"] == expected_settings,
        "Effective Power Pages authentication settings changed.",
    )
    require(
        reported_live_configuration["localSignInEnabledInSecurityUi"] is True,
        "Owner-reported Local sign in configuration changed.",
    )
    require(
        reported_live_configuration["loginPageRendered"] is True,
        "Reported login-page render evidence changed.",
    )
    require(
        reported_live_configuration["registrationPageRendered"] is True,
        "Reported registration-page render evidence changed.",
    )
    require(
        reported_live_configuration["loginSubmitted"] is False,
        "Do not claim a login submission occurred.",
    )
    require(
        reported_live_configuration["registrationSubmitted"] is False,
        "Do not claim a registration submission occurred.",
    )
    require(
        reported_live_configuration["businessPhoneFieldObserved"] is False,
        "Business Phone was absent from the reported registration page.",
    )
    require(
        reported_live_configuration["endUserAuthenticationVerified"] is False,
        "Rendered forms do not verify end-user authentication.",
    )
    require(
        reported_live_configuration["entraProviderChanged"] is False,
        "The Entra provider must remain untouched.",
    )
    require(
        reported_live_configuration["privateGatewayChanged"] is False,
        "The private gateway must remain untouched.",
    )
    registration = authentication["registration"]
    require(registration["enabled"] is True, "Registration must be enabled.")
    require(registration["openRegistration"] is True, "Open registration is required.")
    require(registration["invitationRegistration"] is True, "Invitation registration is enabled.")
    require(registration["captcha"] is True, "Registration CAPTCHA must be enabled.")
    phone_fields = registration["fields"]
    require(len(phone_fields) == 1, "Exactly one registration phone field is expected.")
    require(
        phone_fields[0]
        == {
            "entityLogicalName": "contact",
            "attributeLogicalName": "telephone1",
            "label": "Business Phone",
            "required": True,
            "verification": "none",
        },
        "Registration must collect the unverified Contact Business Phone field.",
    )

    enrollment = blueprint["content"]["enrollmentStatus"]
    require(
        enrollment["authoritativeSource"] is None,
        "Enrollment status source is unconfirmed.",
    )
    require(
        enrollment["display"] == "unavailable-until-source-and-authorization-are-confirmed",
        "Enrollment status must remain unavailable until its source and authorization are confirmed.",
    )
    require(
        enrollment["unknownIsNotNotEnrolled"] is True,
        "Unknown status must not mean not enrolled.",
    )
    require(
        "1-833-269-4190" in blueprint["content"]["voiceEnrollmentInstructions"],
        "Voice enrollment instructions must retain the provided call-in number.",
    )
    instructions_page = blueprint["content"]["instructionsNavigationPage"]
    require(instructions_page["exists"] is True, "Instructions navigation page is missing.")
    require(
        instructions_page["title"] == "Voice enrollment instructions",
        "Voice instructions page title changed.",
    )
    require(
        instructions_page["rendersEnrollmentAndUnenrollmentInstructions"] is True
        and instructions_page["behindPrivateGateway"] is True,
        "Reported private-gateway instruction page behavior changed.",
    )
    require(
        instructions_page["isPostLoginRedirect"] is False,
        "Instructions page must not be described as a post-login redirect.",
    )
    require(
        instructions_page["callMade"] is False
        and instructions_page["successfulEnrollmentVerified"] is False,
        "Instructions must not be represented as proof of completed enrollment.",
    )

    customer_data = blueprint["customerData"]
    require(
        customer_data["numberTableLogicalName"] is None,
        "Number table is not confirmed.",
    )
    require(
        customer_data["contactOwnershipRelationship"] is None,
        "Contact ownership relationship is not confirmed.",
    )
    require(
        customer_data["ownershipModel"] == "unconfirmed",
        "Ownership model is not approved.",
    )
    require(
        customer_data["numberDisplay"] == "disabled-until-relationship-is-confirmed",
        "Number display must remain disabled until a relationship is confirmed.",
    )
    candidate_mapping = customer_data["candidateProfileContactMapping"]
    require(
        candidate_mapping["directContactRelationship"] is False,
        "No direct profile relationship is confirmed.",
    )
    require(
        candidate_mapping["portalLoginDemonstrated"] is False,
        "No portal login is verified.",
    )
    require(
        candidate_mapping["sufficientForAuthorization"] is False,
        "Candidate mapping cannot authorize access.",
    )
    require(
        candidate_mapping["zeroMatchProvesNotEnrolled"] is False,
        "A zero match is inconclusive.",
    )
    voice_flow = customer_data["voiceFlowEvidence"]
    require(
        voice_flow["authenticateCallerIdExpression"]
        == "Text(first matching contact.contactid)",
        "Observed authenticate callerId expression changed.",
    )
    require(
        voice_flow["authenticateOperation"] == "VoiceAuthenticate/AuthenticateOperation",
        "Observed authenticate operation changed.",
    )
    require(
        voice_flow["actionPreservesCallerIdUnchanged"] is False,
        "Action persistence of callerId is not verified.",
    )
    require(
        voice_flow["unenrollCallerIdExpression"] == "From.Id"
        and voice_flow["unenrollIdentityEquivalenceKnown"] is False,
        "Unenrollment identity equivalence must remain unresolved.",
    )
    require(
        voice_flow["directProfileContactRelationship"] is False
        and voice_flow["portalAuthorizationUnblocked"] is False,
        "Voice evidence must not imply a profile relationship or portal authorization.",
    )
    require(voice_flow["voiceAgentChanged"] is False, "This package must not change the voice agent.")

    security = blueprint["security"]
    require(
        security["anonymousDataPrivileges"] == [],
        "Anonymous data access is not allowed.",
    )
    require(
        security["customerDataPermissions"] == [],
        "Unmapped customer permissions are not allowed.",
    )
    require(
        security["powerPagesWebApi"] == {"enabled": False, "tables": []},
        "Power Pages Web API must remain disabled.",
    )
    require(
        security["phoneNumberLookupForIdentityOrAuthorization"] is False,
        "Phone number must never be used for identity or authorization lookup.",
    )
    require(
        blueprint["deployment"]["siteSourceExported"] is False,
        "No site source was exported.",
    )
    require(
        blueprint["deployment"]["liveSiteChangedByThisTask"] is False,
        "This task must not change the live site.",
    )
    require(
        blueprint["deployment"]["siteVisibility"] == "private",
        "Reported site visibility must remain private.",
    )
    require(
        blueprint["deployment"]["siblingLoginPageStatus"] == 503
        and blueprint["deployment"]["siblingRegistrationPageStatus"] == 503,
        "Reported sibling login and registration route results changed.",
    )


def main():
    validate_blueprint(load_blueprint())
    print("Portal blueprint is structurally valid; site deployment is not verified.")


if __name__ == "__main__":
    main()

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
    require(blueprint["site"]["dataModel"] is None, "Site data model is not confirmed.")

    authentication = blueprint["authentication"]
    require(authentication["localLogin"] is True, "Local login is required for this demo.")
    require(authentication["externalLogin"] is True, "Private-site identity must remain enabled.")
    require(authentication["scope"] == "demonstration-only", "Local auth must remain demo-only.")
    registration = authentication["registration"]
    require(registration["enabled"] is True, "Registration must be enabled.")
    require(registration["openRegistration"] is True, "Open registration is required.")
    require(registration["invitationRegistration"] is False, "Registration mode changed.")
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
        enrollment["display"] == "disabled-until-source-is-confirmed",
        "Enrollment status must remain hidden until its source is confirmed.",
    )
    require(
        "1-833-269-4190" in blueprint["content"]["voiceEnrollmentInstructions"],
        "Voice enrollment instructions must retain the provided call-in number.",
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
        blueprint["deployment"]["liveSiteChanged"] is False,
        "Live-site changes are prohibited.",
    )


def main():
    validate_blueprint(load_blueprint())
    print("Portal blueprint is structurally valid; site deployment is not verified.")


if __name__ == "__main__":
    main()

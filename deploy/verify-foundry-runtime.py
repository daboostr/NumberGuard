"""Invoke the four pinned, tool-free agents on correlated synthetic evidence."""

import os
import json
from urllib.error import HTTPError
from urllib.request import build_opener

from numberguard.cloud_stream import project_events
from numberguard.foundry import FoundryClient, NoRedirect, ROLES, managed_identity_token


class DiagnosticOpener:
    def __init__(self):
        self.opener = build_opener(NoRedirect())

    def open(self, request, timeout):
        try:
            return self.opener.open(request, timeout=timeout)
        except HTTPError as error:
            try:
                details = json.load(error).get("error", {})
                print("Foundry denied", request.method, "HTTP", error.code,
                      "code:", details.get("code"), "message:", details.get("message"), flush=True)
            except (ValueError, AttributeError):
                print("Foundry denied", request.method, "HTTP", error.code, flush=True)
            raise

events = project_events(1, 2_700_000, 30_000, 44, 1_350_000)
event = next(item for item in events if item.risk == "high")
related = [item for item in events if item.sequence in event.evidence and item.sequence != event.sequence]
client = FoundryClient(os.environ["NUMBERGUARD_FOUNDRY_ENDPOINT"],
                       {role: ("numberguard-" + role, "1") for role in ROLES},
                       token_provider=managed_identity_token, opener=DiagnosticOpener())
for role in ROLES:
    response = client.invoke(role, event, "a" * 32, related=related)
    if not response:
        raise RuntimeError("Empty agent response: " + role)
    print(role + ": completed; characters=" + str(len(response)), flush=True)

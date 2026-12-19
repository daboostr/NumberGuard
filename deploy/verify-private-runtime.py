"""Private diagnostic: managed-identity Table and Foundry access, no secrets logged."""

import json
import os
import socket
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener


identity = os.environ["NUMBERGUARD_MANAGED_IDENTITY_CLIENT_ID"]
table_host = "ngoutboxef261218.table.core.windows.net"
foundry = "https://efbarbat-azure-s2s-resource.services.ai.azure.com/api/projects/NumberGuard"
opener = build_opener(ProxyHandler({}))


def token(resource):
    endpoint = os.environ.get("IDENTITY_ENDPOINT")
    if endpoint:
        query = urlencode({"api-version": "2019-08-01", "resource": resource, "client_id": identity})
        request = Request(endpoint + "?" + query,
                          headers={"X-IDENTITY-HEADER": os.environ["IDENTITY_HEADER"]})
    else:
        query = urlencode({"api-version": "2018-02-01", "resource": resource, "client_id": identity})
        request = Request("http://169.254.169.254/metadata/identity/oauth2/token?" + query,
                          headers={"Metadata": "true"})
    with opener.open(request, timeout=15) as response:
        return json.load(response)["access_token"]


def check(url, resource, headers=None):
    request = Request(url, headers={"Authorization": "Bearer " + token(resource),
                                    "Accept": "application/json", **(headers or {})})
    try:
        with opener.open(request, timeout=30) as response:
            response.read()
            return response.status
    except HTTPError as error:
        return error.code


addresses = sorted({item[4][0] for item in socket.getaddrinfo(table_host, 443, type=socket.SOCK_STREAM)})
print("Table DNS addresses:", ",".join(addresses), flush=True)
table_status = check(
    f"https://{table_host}/NumberGuardOutbox()?$top=1", "https://storage.azure.com/",
    {"x-ms-version": "2021-12-02", "DataServiceVersion": "3.0", "MaxDataServiceVersion": "3.0;NetFx"},
)
print("Table read HTTP:", table_status, flush=True)
agent_status = check(foundry + "/agents/numberguard-authentication/versions/1?api-version=v1",
                     "https://ai.azure.com")
print("Foundry agent read HTTP:", agent_status, flush=True)
if addresses != [os.environ["NUMBERGUARD_EXPECTED_TABLE_IP"]] or table_status != 200 or agent_status != 200:
    raise SystemExit(1)

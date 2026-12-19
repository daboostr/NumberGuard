"""Verify private Table writes in an isolated, temporary synthetic partition."""

import os
import uuid

from azure.core import MatchConditions
from azure.core.exceptions import HttpResponseError, ResourceNotFoundError
from azure.data.tables import UpdateMode

from numberguard.cloud_outbox import TableOutbox


partition = "synthetic-diagnostic-" + uuid.uuid4().hex
box = TableOutbox.connect_managed_identity(os.environ["NUMBERGUARD_STORAGE_ACCOUNT"])
table = box.table
rows = ["checkpoint"] + [f"job-{i}" for i in range(4)]
print("Diagnostic partition:", partition, flush=True)
try:
    table.create_entity({"PartitionKey": partition, "RowKey": rows[0], "version": 0})
    checkpoint = table.get_entity(partition, rows[0])
    etag = checkpoint.metadata["etag"]
    checkpoint["version"] = 1
    operations = [("update", checkpoint, {"mode": UpdateMode.REPLACE, "etag": etag,
                                           "match_condition": MatchConditions.IfNotModified})]
    operations.extend(("create", {"PartitionKey": partition, "RowKey": row,
                                   "status": "synthetic"}) for row in rows[1:])
    table.submit_transaction(operations)
    if table.get_entity(partition, rows[0])["version"] != 1:
        raise RuntimeError("Checkpoint did not persist")
    for row in rows[1:]:
        if table.get_entity(partition, row)["status"] != "synthetic":
            raise RuntimeError("Synthetic job did not persist")
    try:
        table.update_entity(checkpoint, mode=UpdateMode.REPLACE, etag=etag,
                            match_condition=MatchConditions.IfNotModified)
    except HttpResponseError as error:
        if error.status_code != 412:
            raise
    else:
        raise RuntimeError("Stale checkpoint ETag was not rejected")
    print("Atomic checkpoint and four synthetic jobs persisted; stale ETag rejected.", flush=True)
finally:
    for row in rows:
        try:
            table.delete_entity(partition, row)
        except ResourceNotFoundError:
            pass
    box.close()

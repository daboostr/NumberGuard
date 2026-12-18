"""Lead-owned SQLite schema for the bounded synthetic SIM slice."""

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE metadata (
 singleton INTEGER PRIMARY KEY CHECK(singleton=1),
 generation TEXT NOT NULL, domain TEXT NOT NULL, policy TEXT NOT NULL,
 epoch TEXT NOT NULL, created INTEGER NOT NULL, tick INTEGER,
 high_water INTEGER NOT NULL, clock_trusted INTEGER NOT NULL CHECK(clock_trusted IN (0,1)),
 active INTEGER NOT NULL CHECK(active IN (0,1)), sequence INTEGER NOT NULL
);
CREATE TABLE principals (id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE sessions (id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE authorities (id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE intents (
 id TEXT PRIMARY KEY, canonical BLOB NOT NULL, digest TEXT NOT NULL,
 lifecycle TEXT NOT NULL, evidence_id TEXT, consent_id TEXT, approval_id TEXT,
 grant_id TEXT, consumed INTEGER NOT NULL DEFAULT 0 CHECK(consumed IN (0,1))
);
CREATE TABLE resources (
 kind TEXT NOT NULL, id TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>0),
 body TEXT NOT NULL, PRIMARY KEY(kind,id)
);
CREATE TABLE protections (
 kind TEXT NOT NULL CHECK(kind IN ('stop','hold')), target TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('clear','active')), PRIMARY KEY(kind,target)
);
CREATE TABLE retry_keys (
 generation TEXT NOT NULL, domain TEXT NOT NULL, family TEXT NOT NULL,
 raw_key TEXT NOT NULL, transaction_id TEXT NOT NULL, binding BLOB NOT NULL,
 reserved_at INTEGER NOT NULL, PRIMARY KEY(generation,domain,family,raw_key)
);
CREATE TABLE ledger (
 id INTEGER PRIMARY KEY, transaction_id TEXT NOT NULL UNIQUE,
 grant_id TEXT NOT NULL UNIQUE, binding BLOB NOT NULL, committed_at INTEGER NOT NULL,
 result TEXT NOT NULL
);
CREATE TABLE audit (
 sequence INTEGER PRIMARY KEY, event TEXT NOT NULL, transaction_id TEXT,
 tick INTEGER, body TEXT NOT NULL, previous_hash TEXT NOT NULL, hash TEXT NOT NULL
);
CREATE TABLE outbox (
 id INTEGER PRIMARY KEY, audit_sequence INTEGER NOT NULL REFERENCES audit(sequence),
 purpose TEXT NOT NULL, status TEXT NOT NULL CHECK(status='pending'),
 UNIQUE(audit_sequence,purpose)
);
CREATE TABLE protective_keys (
 raw_key TEXT PRIMARY KEY, binding TEXT NOT NULL, result TEXT NOT NULL
);
"""

# Separate from the carrier authority schema and its transaction tables.
STREAM_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS demo_stream_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        state TEXT NOT NULL CHECK(state IN ('running','stopped','completed')),
        started_at_ms INTEGER NOT NULL, observed_at_ms INTEGER NOT NULL,
        elapsed_ms INTEGER NOT NULL, duration_ms INTEGER NOT NULL,
        cadence_ms INTEGER NOT NULL, seed INTEGER NOT NULL,
        processed INTEGER NOT NULL DEFAULT 0,
        synthetic INTEGER NOT NULL CHECK(synthetic=1)
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS demo_stream_one_running
       ON demo_stream_runs(state) WHERE state='running'""",
    """CREATE TABLE IF NOT EXISTS demo_stream_events (
        run_id INTEGER NOT NULL REFERENCES demo_stream_runs(id),
        sequence INTEGER NOT NULL, offset_ms INTEGER NOT NULL,
        phone TEXT NOT NULL, kind TEXT NOT NULL, actor TEXT NOT NULL,
        correlation_id TEXT, risk TEXT NOT NULL, reason TEXT NOT NULL,
        evidence TEXT NOT NULL, synthetic INTEGER NOT NULL CHECK(synthetic=1),
        PRIMARY KEY(run_id,sequence)
    )""",
    """CREATE TABLE IF NOT EXISTS demo_stream_phones (
        run_id INTEGER NOT NULL REFERENCES demo_stream_runs(id),
        phone TEXT NOT NULL, masked_identity TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('normal','sim-swapped','ported-out')),
        risk TEXT NOT NULL CHECK(risk IN ('normal','high')),
        reason TEXT NOT NULL, evidence TEXT NOT NULL,
        synthetic INTEGER NOT NULL CHECK(synthetic=1),
        PRIMARY KEY(run_id,phone)
    )""",
    """CREATE TABLE IF NOT EXISTS demo_stream_phone_details (
        run_id INTEGER NOT NULL, phone TEXT NOT NULL,
        carrier TEXT NOT NULL, opted_in INTEGER NOT NULL CHECK(opted_in IN (0,1)),
        device_type TEXT NOT NULL, last_device_change TEXT NOT NULL,
        last_carrier_change TEXT NOT NULL, previous_carrier TEXT NOT NULL,
        masked_device_id TEXT NOT NULL, synthetic INTEGER NOT NULL CHECK(synthetic=1),
        PRIMARY KEY(run_id,phone),
        FOREIGN KEY(run_id,phone) REFERENCES demo_stream_phones(run_id,phone)
    )""",
)

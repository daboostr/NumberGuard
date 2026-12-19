"""Frozen NG-LOCAL/0.1 interfaces; not the complete NG-TAC transport schema."""

from dataclasses import dataclass, field
from typing import Callable

LOCAL_VERSION = "NG-LOCAL/0.1"
DOMAIN = "carrier-domain-one"
PROFILE = "synthetic-high-risk/0.1"
AUDIENCE = "carrier-simulator"
RETRY_HORIZON = 86_400_000
GENERATION_LIFETIME = 604_800_000


@dataclass(frozen=True)
class Principal:
    id: str
    person: str | None
    controller: str | None
    account: str
    line: str
    capabilities: tuple[str, ...]
    expires: int
    active: bool


@dataclass(frozen=True)
class Authority:
    id: str
    kind: str
    transaction: str
    digest: str
    subject: str
    principal: str
    issuer: str
    method: str
    dependencies: tuple[str, ...]
    issued: int
    expires: int
    active: bool
    policy: str


@dataclass(frozen=True)
class Session:
    id: str
    actor: str
    executor: str
    channel: str
    account: str
    line: str
    expires: int
    active: bool


@dataclass(frozen=True)
class Snapshot:
    intent: dict
    digest: str
    lifecycle: str
    now: int | None
    generation_active: bool
    current_policy: str | None
    stop: str | None
    hold: str | None
    resources_match: bool
    grant_consumed: bool
    session: Session | None
    principals: dict[str, Principal]
    authorities: dict[str, Authority]
    evidence_id: str | None
    consent_id: str | None
    approval_id: str | None
    grant_id: str | None
    complete: bool


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    terminal: str | None = None


@dataclass(frozen=True)
class Result:
    disposition: str
    reason: str
    transaction_id: str | None = None
    lifecycle: str | None = None
    ledger_id: int | None = None


Authorizer = Callable[[Snapshot], Decision]


@dataclass(frozen=True)
class StreamStatus:
    run_id: int
    state: str
    started_at_ms: int
    elapsed_ms: int
    duration_ms: int
    cadence_ms: int
    seed: int
    synthetic: bool = True


@dataclass(frozen=True)
class StreamEvent:
    run_id: int
    sequence: int
    offset_ms: int
    phone: str
    kind: str
    actor: str
    correlation_id: str | None
    risk: str
    reason: str
    evidence: tuple[int, ...]
    synthetic: bool = True


@dataclass(frozen=True)
class StreamFeedEvent(StreamEvent):
    """Event with a stable store-scoped cursor; evidence uses run-local sequences."""

    id: int = 0


@dataclass(frozen=True)
class PhoneSnapshot:
    run_id: int
    phone: str
    masked_identity: str
    state: str
    risk: str
    reason: str
    evidence: tuple[int, ...]
    synthetic: bool = True
    carrier: str = field(kw_only=True)
    opted_in: bool = field(kw_only=True)
    device_type: str = field(kw_only=True)
    last_device_change: str = field(kw_only=True)
    last_carrier_change: str = field(kw_only=True)
    previous_carrier: str = field(kw_only=True)
    masked_device_id: str = field(kw_only=True)

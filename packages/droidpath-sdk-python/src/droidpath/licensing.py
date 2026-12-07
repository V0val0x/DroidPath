"""Entitlements, offline license keys, and usage metering.

Free usage works without configuration. Paid tiers are activated with a
license key signed by the deployment's license secret:

    DP1.<base64url(payload)>.<base64url(hmac-sha256)>

The verifier never embeds a secret: set ``DROIDPATH_LICENSE_SECRET`` (shared
with the license issuer) to accept paid keys. This is an offline,
tamper-evident MVP for self-hosted deployments; a hosted billing service
should issue short-lived, server-verified licenses instead.

Usage is counted per UTC day in ``~/.droidpath/usage.json``. Macros and agent
runs consume quota through :class:`UsageGuard`, and never silently downgrade.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

DEFAULT_USAGE_PATH = Path.home() / ".droidpath" / "usage.json"
LICENSE_PREFIX = "DP1"
LICENSE_ENV = "DROIDPATH_LICENSE_SECRET"
LICENSE_KEY_ENV = "DROIDPATH_LICENSE_KEY"


class LicenseError(Exception):
    """A license key is malformed, tampered with, or expired."""


class FeatureNotAvailable(LicenseError):
    """The current tier does not include a feature."""


class QuotaExceeded(LicenseError):
    """A daily usage limit has been reached."""


@dataclass(frozen=True)
class TierSpec:
    """Features and daily limits for one plan."""

    name: str
    features: frozenset[str]
    limits: Dict[str, int]

    def has(self, feature: str) -> bool:
        return feature in self.features

    def limit(self, counter: str) -> Optional[int]:
        return self.limits.get(counter)


TIERS: Dict[str, TierSpec] = {
    "free": TierSpec(
        name="free",
        features=frozenset({"macros", "browser", "memory_read"}),
        limits={"macro_runs": 20, "agent_runs": 5},
    ),
    "pro": TierSpec(
        name="pro",
        features=frozenset(
            {"macros", "browser", "memory_read", "memory", "agent", "export", "license"}
        ),
        limits={"macro_runs": 1000, "agent_runs": 200},
    ),
    "team": TierSpec(
        name="team",
        features=frozenset(
            {
                "macros",
                "browser",
                "memory_read",
                "memory",
                "agent",
                "export",
                "license",
                "team",
                "audit",
            }
        ),
        limits={"macro_runs": 10000, "agent_runs": 2000},
    ),
}


def tier(name: str) -> TierSpec:
    try:
        return TIERS[name.strip().lower()]
    except KeyError as error:
        raise LicenseError(f"unknown tier {name!r}") from error


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


@dataclass(frozen=True)
class License:
    """A verified license payload."""

    license_id: str
    tier: str
    seats: int = 1
    issued_at: str = ""
    expires_at: Optional[str] = None
    customer: str = ""
    features: frozenset[str] = frozenset()

    @property
    def spec(self) -> TierSpec:
        return tier(self.tier)

    def is_expired(self, now: Optional[datetime] = None) -> bool:
        if not self.expires_at:
            return False
        try:
            expiry = datetime.fromisoformat(self.expires_at)
        except ValueError:
            return True
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        return (now or datetime.now(timezone.utc)) >= expiry

    def entitlements(self, now: Optional[datetime] = None) -> Entitlements:
        if self.is_expired(now):
            return Entitlements(tier("free"), license=None, expired=True)
        spec = self.spec
        if self.features:
            spec = TierSpec(
                name=spec.name,
                features=frozenset(set(spec.features) | set(self.features)),
                limits=dict(spec.limits),
            )
        return Entitlements(spec, license=self)


@dataclass(frozen=True)
class Entitlements:
    """Resolved plan for the current process."""

    spec: TierSpec
    license: Optional[License] = None
    expired: bool = False

    @property
    def tier_name(self) -> str:
        return self.spec.name

    def has(self, feature: str) -> bool:
        return self.spec.has(feature)

    def require(self, feature: str) -> None:
        if not self.has(feature):
            raise FeatureNotAvailable(
                f"feature {feature!r} is not included in the {self.spec.name} tier"
            )

    def limit(self, counter: str) -> Optional[int]:
        return self.spec.limit(counter)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tier": self.spec.name,
            "features": sorted(self.spec.features),
            "limits": dict(self.spec.limits),
            "license_id": self.license.license_id if self.license else None,
            "expired": self.expired,
        }


def free_entitlements() -> Entitlements:
    return Entitlements(tier("free"))


class LicenseSigner:
    """Issue license keys for self-hosted deployments (server side)."""

    def __init__(self, secret: str) -> None:
        if len(secret) < 16:
            raise LicenseError("license secret must be at least 16 characters")
        self._secret = secret.encode("utf-8")

    def issue(
        self,
        *,
        license_id: str,
        tier_name: str,
        seats: int = 1,
        expires_at: Optional[str] = None,
        customer: str = "",
        features: Optional[Mapping[str, Any]] = None,
    ) -> str:
        tier(tier_name)
        if seats < 1:
            raise LicenseError("seats must be >= 1")
        payload = {
            "license_id": license_id,
            "tier": tier_name,
            "seats": seats,
            "issued_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "expires_at": expires_at,
            "customer": customer,
            "features": sorted(features or []),
        }
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        encoded = _b64encode(raw)
        signing_input = f"{LICENSE_PREFIX}.{encoded}".encode("ascii")
        signature = hmac.new(self._secret, signing_input, hashlib.sha256).digest()
        return f"{LICENSE_PREFIX}.{encoded}.{_b64encode(signature)}"


class LicenseVerifier:
    """Verify license keys against the deployment secret."""

    def __init__(self, secret: str) -> None:
        if len(secret) < 16:
            raise LicenseError("license secret must be at least 16 characters")
        self._secret = secret.encode("utf-8")

    def verify(self, key: str, *, now: Optional[datetime] = None) -> License:
        parts = key.strip().split(".")
        if len(parts) != 3 or parts[0] != LICENSE_PREFIX:
            raise LicenseError("license key must look like DP1.<payload>.<signature>")
        _, encoded, signature_b64 = parts
        signing_input = f"{LICENSE_PREFIX}.{encoded}".encode("ascii")
        expected = hmac.new(self._secret, signing_input, hashlib.sha256).digest()
        try:
            actual = _b64decode(signature_b64)
        except (ValueError, TypeError) as error:
            raise LicenseError("license signature is not valid base64url") from error
        if not hmac.compare_digest(expected, actual):
            raise LicenseError("license signature is invalid")
        try:
            payload = json.loads(_b64decode(encoded))
        except (ValueError, TypeError) as error:
            raise LicenseError("license payload is not valid JSON") from error
        if not isinstance(payload, dict):
            raise LicenseError("license payload must be an object")
        license_id = payload.get("license_id")
        tier_name = payload.get("tier")
        if not isinstance(license_id, str) or not license_id:
            raise LicenseError("license payload is missing license_id")
        if not isinstance(tier_name, str) or not tier_name:
            raise LicenseError("license payload is missing tier")
        raw_features = payload.get("features") or []
        license = License(
            license_id=license_id,
            tier=tier_name,
            seats=int(payload.get("seats", 1)),
            issued_at=str(payload.get("issued_at", "")),
            expires_at=payload.get("expires_at"),
            customer=str(payload.get("customer", "")),
            features=frozenset(str(item) for item in raw_features)
            if isinstance(raw_features, list)
            else frozenset(),
        )
        if license.is_expired(now):
            raise LicenseError(f"license {license_id!r} expired at {license.expires_at}")
        return license


def load_entitlements(
    key: Optional[str] = None,
    *,
    secret: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Entitlements:
    """Resolve a license key (or ``DROIDPATH_LICENSE_KEY``) to entitlements."""
    resolved_key = key if key is not None else os.environ.get(LICENSE_KEY_ENV, "")
    if not resolved_key.strip():
        return free_entitlements()
    resolved_secret = secret if secret is not None else os.environ.get(LICENSE_ENV, "")
    if not resolved_secret:
        raise LicenseError(
            f"a license key was provided but {LICENSE_ENV} is not set; cannot verify it"
        )
    return LicenseVerifier(resolved_secret).verify(resolved_key, now=now).entitlements(now)


class UsageMeter:
    """Per-UTC-day counters persisted as JSON."""

    def __init__(self, path: Optional[Path] = None, *, today: Optional[str] = None) -> None:
        self.path = Path(path) if path is not None else DEFAULT_USAGE_PATH
        self._lock = threading.RLock()
        self._today_override = today

    def _today(self) -> str:
        return self._today_override or date.today().isoformat()

    def _load(self) -> Dict[str, Any]:
        if not self.path.is_file():
            return {"date": self._today(), "counters": {}}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except ValueError:
            return {"date": self._today(), "counters": {}}
        if not isinstance(payload, dict) or payload.get("date") != self._today():
            return {"date": self._today(), "counters": {}}
        counters = payload.get("counters")
        if not isinstance(counters, dict):
            counters = {}
        return {"date": self._today(), "counters": counters}

    def _save(self, payload: Mapping[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(self.path)

    def used(self, counter: str) -> int:
        with self._lock:
            value = self._load()["counters"].get(counter, 0)
            return int(value) if isinstance(value, (int, float)) else 0

    def consume(self, counter: str, *, limit: Optional[int] = None, amount: int = 1) -> int:
        if amount <= 0:
            raise ValueError("amount must be positive")
        with self._lock:
            payload = self._load()
            counters: Dict[str, Any] = payload["counters"]
            current = int(counters.get(counter, 0))
            if limit is not None and current + amount > limit:
                raise QuotaExceeded(f"daily {counter} quota exceeded: {current}/{limit} used")
            counters[counter] = current + amount
            self._save(payload)
            return current + amount

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._load())

    def reset(self) -> None:
        with self._lock:
            self._save({"date": self._today(), "counters": {}})


@dataclass(frozen=True)
class UsageGuard:
    """Check features and consume quota for one entitlements + meter pair."""

    entitlements: Entitlements
    meter: UsageMeter = field(default_factory=UsageMeter)

    def require(self, feature: str) -> None:
        self.entitlements.require(feature)

    def consume(self, counter: str, amount: int = 1) -> int:
        return self.meter.consume(
            counter,
            limit=self.entitlements.limit(counter),
            amount=amount,
        )

    def status(self) -> Dict[str, Any]:
        payload = self.meter.snapshot()
        counters = payload.get("counters", {})
        limits = {name: self.entitlements.limit(name) for name in ("macro_runs", "agent_runs")}
        return {
            "entitlements": self.entitlements.to_dict(),
            "date": payload.get("date"),
            "used": counters,
            "limits": limits,
            "remaining": {
                name: None if limit is None else max(0, limit - int(counters.get(name, 0)))
                for name, limit in limits.items()
            },
        }

    def require_and_consume(self, feature: str, counter: str, amount: int = 1) -> int:
        self.require(feature)
        return self.consume(counter, amount)


def describe_license(entitlements: Entitlements) -> List[str]:
    """Human-readable one-liners for CLIs and agents."""
    lines = [
        f"tier: {entitlements.tier_name}",
        f"features: {', '.join(sorted(entitlements.spec.features))}",
    ]
    if entitlements.license is not None:
        lines.append(f"license: {entitlements.license.license_id}")
        if entitlements.license.expires_at:
            lines.append(f"expires: {entitlements.license.expires_at}")
    if entitlements.expired:
        lines.append("license expired; running on the free tier")
    return lines

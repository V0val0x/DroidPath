"""Inspect, issue, and verify DroidPath license entitlements.

    python examples/licensing.py

``DROIDPATH_LICENSE_SECRET`` must match the deployment that issued the key.
Issuing a key is a server-side operation; this example signs one locally so the
flow is reproducible.
"""

from __future__ import annotations

import os

from droidpath import (
    LicenseSigner,
    LicenseVerifier,
    UsageGuard,
    UsageMeter,
    describe_license,
    free_entitlements,
)

SECRET = os.environ.get("DROIDPATH_LICENSE_SECRET", "example-license-secret-0123456789")


def main() -> None:
    print("free:")
    for line in describe_license(free_entitlements()):
        print(" ", line)

    key = LicenseSigner(SECRET).issue(
        license_id="demo-pro-1", tier_name="pro", seats=1, customer="example"
    )
    print("\nissued key:", key[:40] + "...")

    entitlements = LicenseVerifier(SECRET).verify(key).entitlements()
    print("verified:")
    for line in describe_license(entitlements):
        print(" ", line)

    guard = UsageGuard(entitlements, UsageMeter())
    guard.require_and_consume("agent", "agent_runs")
    print("\nstatus:", guard.status())


if __name__ == "__main__":
    main()

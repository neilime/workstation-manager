"""WireGuard backup must request only necessary, secret-safe vault writes."""

from __future__ import annotations

import base64

import pytest
from ansible_collections.neilime.workstation_backup.plugins.module_utils.recovery.decisions import (
    recovery_decision,
)
from ansible_collections.neilime.workstation_backup.plugins.module_utils.recovery.wireguard import (
    BitwardenWireguardSyncPlanner,
)


def profile(name):
    """Build a complete synthetic client profile."""
    key = base64.b64encode(bytes(range(32))).decode()
    return {"name": name, "config": f"[Interface]\nPrivateKey = {key}\n[Peer]\nPublicKey = {key}\n"}


def saved(local):
    """Represent the persisted Bitwarden custom-field contract."""
    return {
        "name": local["name"],
        "id": local["name"],
        "fields": [
            {"name": "workstation_manager_type", "value": "wireguard"},
            {"name": "config", "value": local["config"]},
        ],
    }


def test_only_new_and_changed_profiles_require_verified_hidden_field_saves():
    """Keep matching and vault-only profiles intact; save the whole changed configuration."""
    new, changed, unchanged, remote_only = (profile(name) for name in ("new", "changed", "unchanged", "remote-only"))
    remote = [saved(changed), saved(unchanged), saved(remote_only), {"id": "other-vpn", "name": "new"}]
    changed["config"] += "AllowedIPs = 203.0.113.0/24\n"
    actions = BitwardenWireguardSyncPlanner().build([new, changed, unchanged], remote)
    assert [(action["name"], action["action"]) for action in actions] == [("new", "add"), ("changed", "update")]
    assert actions[1]["bitwarden_item_id"] == "changed"
    assert actions[1]["fields"] == [
        {"name": "workstation_manager_type", "type": 0, "value": "wireguard"},
        {"name": "config", "type": 1, "value": changed["config"]},
    ]


def test_duplicate_local_profiles_do_not_overwrite_recovery_data():
    """Multiple local sources for one interface are an error, not last-write-wins."""
    with pytest.raises(ValueError, match="Duplicate local"):
        BitwardenWireguardSyncPlanner().build([profile("example"), profile("example")], [])


def test_wireguard_skip_is_a_supported_incomplete_recovery_scope():
    """WireGuard saves retain the existing explicit save, skip, and abort contract."""
    decision = recovery_decision(
        {
            "scope": "wireguard-profiles",
            "summary": "WireGuard profile example exists only locally.",
            "actions": {"save": "Save and verify the profile."},
            "skip": "Keep the profile only locally.",
            "abort_message": "Recovery not verified.",
        }
    )
    assert decision["choices"] == ["save", "skip", "abort"]
    assert decision["scope"] == "wireguard-profiles"

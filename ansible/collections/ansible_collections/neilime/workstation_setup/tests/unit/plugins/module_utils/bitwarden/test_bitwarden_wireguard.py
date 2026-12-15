"""Protect complete WireGuard profiles and safe restoration destinations."""

from __future__ import annotations

import base64

import pytest
from ansible_collections.neilime.workstation_setup.plugins.module_utils.bitwarden.wireguard import (
    BitwardenWireguardProfileReader,
)

PRIVATE_KEY = base64.b64encode(bytes(range(32))).decode()
PUBLIC_KEY = base64.b64encode(bytes(reversed(range(32)))).decode()
CONFIG = f"[Interface]\nPrivateKey = {PRIVATE_KEY}\nAddress = 192.0.2.2/32\n[Peer]\nPublicKey = {PUBLIC_KEY}\n"


def item(name="example", config=CONFIG):
    """Use synthetic key bytes, never workstation or vault credentials."""
    return {
        "id": "fixture-item",
        "name": name,
        "fields": [
            {"name": "workstation_manager_type", "value": "wireguard", "type": 0},
            {"name": "config", "value": config, "type": 1},
        ],
    }


def test_restoration_preserves_multiple_peers_addresses_and_hooks(tmp_path):
    """Rendering must preserve all profile data without executing commands."""
    marker = tmp_path / "must-not-exist"
    config = CONFIG.replace("[Peer]", f"Address = 2001:db8::2/128\nPostUp = touch {marker}\n[Peer]")
    config += f"[Peer]\nPublicKey = {PRIVATE_KEY}\nPresharedKey = {PUBLIC_KEY}\nAllowedIPs = 203.0.113.0/24\n"
    plan = BitwardenWireguardProfileReader().restore_plans([item(config=config)], str(tmp_path))[0]
    assert plan["dest"] == str(tmp_path / "example.conf")
    assert plan["config"] == config
    assert not marker.exists()


@pytest.mark.parametrize("name", ["../escape", "a" * 16, ".."])
def test_rejects_names_outside_the_interface_filename_contract(name):
    """A vault item must not escape /etc/wireguard or create an unusable interface name."""
    with pytest.raises(ValueError, match="interface names"):
        BitwardenWireguardProfileReader().restore_plans([item(name=name)], "/etc/wireguard")


@pytest.mark.parametrize(
    "config",
    [
        CONFIG.replace(f"PrivateKey = {PRIVATE_KEY}\n", ""),
        CONFIG.replace(PRIVATE_KEY, "sensitive-invalid-value"),
        CONFIG.replace(f"PublicKey = {PUBLIC_KEY}\n", ""),
        CONFIG + CONFIG,
    ],
)
def test_rejects_incomplete_key_recovery_without_exposing_values(config):
    """Malformed or missing embedded keys must not be reported as recoverable."""
    with pytest.raises(ValueError) as error:
        BitwardenWireguardProfileReader().profile("example", config)
    assert "sensitive-invalid-value" not in str(error.value)
    assert PRIVATE_KEY not in str(error.value)


def test_rejects_ambiguous_vault_profiles_before_restoring():
    """Duplicate names or config fields must not silently overwrite another recovery copy."""
    reader = BitwardenWireguardProfileReader()
    with pytest.raises(ValueError, match="Duplicate"):
        reader.restore_plans([item(), item()], "/etc/wireguard")
    ambiguous = item()
    ambiguous["fields"].append({"name": "config", "value": CONFIG})
    with pytest.raises(ValueError, match="exactly one"):
        reader.items([ambiguous])


def test_shared_vpn_collection_restores_only_marked_wireguard_profiles():
    """Other VPN records, even with matching names, must not become WireGuard files."""
    unrelated = [
        {"name": "example", "fields": [{"name": "config", "value": "unmanaged VPN configuration"}]},
        {"name": "example", "fields": [{"name": "workstation_manager_type", "value": "openvpn"}]},
    ]
    reader = BitwardenWireguardProfileReader()
    assert reader.items([*unrelated, item()]) == reader.items([item()])
    ambiguous = item()
    ambiguous["fields"].append({"name": "workstation_manager_type", "value": "openvpn"})
    with pytest.raises(ValueError, match="exactly one workstation_manager_type"):
        reader.items([ambiguous])

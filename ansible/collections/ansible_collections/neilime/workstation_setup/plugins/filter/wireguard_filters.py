"""Expose validated WireGuard restoration plans."""

from __future__ import annotations

from ansible_collections.neilime.workstation_setup.plugins.module_utils.bitwarden.wireguard import (
    BitwardenWireguardProfileReader,
)


# pylint: disable=too-few-public-methods
class FilterModule:
    """Ansible boundary for WireGuard profile validation."""

    def filters(self) -> dict[str, object]:
        """Return supported WireGuard filters."""
        return {"wireguard_restore_plans": BitwardenWireguardProfileReader().restore_plans}

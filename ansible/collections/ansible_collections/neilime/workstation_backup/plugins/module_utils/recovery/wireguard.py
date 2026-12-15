"""Compare local WireGuard profiles with their encrypted recovery source."""

from __future__ import annotations

from ansible_collections.neilime.workstation_setup.plugins.module_utils.bitwarden.wireguard import (
    BitwardenWireguardProfileReader,
)


# pylint: disable=too-few-public-methods
class BitwardenWireguardSyncPlanner:
    """Build explicit save decisions without deleting profiles that exist only in the vault."""

    def build(
        self, local_items: list[dict[str, object]], remote_items: list[dict[str, object]]
    ) -> list[dict[str, object]]:
        """Return additions and updates using the existing verified Bitwarden writer."""
        reader = BitwardenWireguardProfileReader()
        remote = reader.items(remote_items)
        names: set[str] = set()
        actions: list[dict[str, object]] = []
        for item in local_items:
            profile = reader.profile(item.get("name"), item.get("config"))
            if profile["name"] in names:
                raise ValueError("Duplicate local WireGuard profile names")
            names.add(profile["name"])
            saved = remote.get(profile["name"])
            if saved is not None and saved["config"] == profile["config"]:
                continue
            actions.append(
                {
                    "kind": "wireguard",
                    "name": profile["name"],
                    "action": "add" if saved is None else "update",
                    "bitwarden_item_id": None if saved is None else saved["item_id"],
                    "fields": [
                        {"name": "workstation_manager_type", "type": 0, "value": "wireguard"},
                        {"name": "config", "type": 1, "value": profile["config"]},
                    ],
                }
            )
        return actions

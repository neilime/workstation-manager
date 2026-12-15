"""Validate self-contained WireGuard recovery profiles without running their hooks."""

from __future__ import annotations

import base64
import re
from pathlib import Path

from ansible_collections.neilime.workstation_setup.plugins.module_utils.bitwarden.item_fields import (
    BitwardenItemFieldReader,
)


class BitwardenWireguardProfileReader:
    """Read complete profiles while keeping secret values out of validation errors."""

    def profile(self, name: object, content: object) -> dict[str, str]:
        """Validate an interface filename and its embedded key material."""
        reader = BitwardenItemFieldReader()
        name = reader.required_string(name, "WireGuard profile name")
        if re.fullmatch(r"[a-zA-Z0-9_=+.-]{1,15}", name) is None or name in {".", ".."}:
            raise ValueError("WireGuard profile names must be safe interface names of at most 15 characters")
        content = reader.content_with_trailing_newline(
            reader.required_string(content, "WireGuard config"), "WireGuard config"
        )
        if "\x00" in content:
            raise ValueError("WireGuard config must not contain null bytes")
        self._validate_keys(content)
        return {"name": name, "config": content}

    def items(self, payloads: list[dict[str, object]]) -> dict[str, dict[str, str]]:
        """Index vault profiles by unique interface name before restoring or saving."""
        reader = BitwardenItemFieldReader()
        profiles: dict[str, dict[str, str]] = {}
        for item in payloads:
            fields = reader.fields(item.get("fields"))
            profile_types = [field.get("value") for field in fields if field.get("name") == "workstation_manager_type"]
            if "wireguard" not in profile_types:
                continue
            if profile_types != ["wireguard"]:
                raise ValueError("WireGuard items require exactly one workstation_manager_type field")
            config_fields = [field for field in fields if field.get("name") == "config"]
            if len(config_fields) != 1:
                raise ValueError("WireGuard items require exactly one config field")
            profile = self.profile(item.get("name"), config_fields[0].get("value"))
            if profile["name"] in profiles:
                raise ValueError("Duplicate WireGuard profile names in Bitwarden")
            profiles[profile["name"]] = {
                **profile,
                "item_id": reader.required_string(item.get("id"), "WireGuard item ID"),
            }
        return profiles

    def restore_plans(self, payloads: list[dict[str, object]], directory: str) -> list[dict[str, str]]:
        """Build validated destinations without accessing the filesystem or network."""
        return [
            {**profile, "dest": str(Path(directory) / f"{profile['name']}.conf")}
            for profile in self.items(payloads).values()
        ]

    def _validate_keys(self, content: str) -> None:
        sections: list[tuple[str, set[str]]] = []
        for raw_line in content.splitlines():
            line = raw_line.partition("#")[0].strip()
            if not line:
                continue
            if line in {"[Interface]", "[Peer]"}:
                sections.append((line, set()))
                continue
            if not sections or "=" not in line:
                raise ValueError("WireGuard config requires Interface and Peer sections with key=value entries")
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip()
            if key not in {"PrivateKey", "PublicKey", "PresharedKey"}:
                continue
            section, keys = sections[-1]
            expected_section = "[Interface]" if key == "PrivateKey" else "[Peer]"
            if section != expected_section or key in keys:
                raise ValueError("WireGuard key fields must appear once in their corresponding section")
            try:
                valid = len(value) == 44 and len(base64.b64decode(value, validate=True)) == 32
            except ValueError:
                valid = False
            if not valid:
                raise ValueError("WireGuard key fields must contain valid 32-byte base64 keys")
            keys.add(key)
        if (
            len(sections) < 2
            or sections[0][0] != "[Interface]"
            or "PrivateKey" not in sections[0][1]
            or any(section != "[Peer]" or "PublicKey" not in keys for section, keys in sections[1:])
        ):
            raise ValueError("WireGuard recovery requires one Interface with an embedded PrivateKey and keyed peers")

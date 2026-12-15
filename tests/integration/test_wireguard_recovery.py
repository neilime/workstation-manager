"""Exercise protected profile recovery through Ansible without a vault or VPN."""

from __future__ import annotations

import base64
import grp
import os
import pwd
from pathlib import Path

import pytest
from ansible_test_helpers import ansible_environment, run_playbook, write_local_playbook

PRIVATE_KEY = base64.b64encode(bytes(range(32))).decode()
PUBLIC_KEY = base64.b64encode(bytes(reversed(range(32)))).decode()
CONFIG = f"[Interface]\nPrivateKey = {PRIVATE_KEY}\nAddress = 192.0.2.2/32\n[Peer]\nPublicKey = {PUBLIC_KEY}\n"
RESTORE = {"ansible.builtin.include_role": {"name": "neilime.workstation_setup.wireguard", "tasks_from": "restore"}}
COLLECT = {
    "ansible.builtin.include_role": {
        "name": "neilime.workstation_backup.secret_manager_keys",
        "tasks_from": "wireguard/collect",
    }
}


def variables(destination: Path, profiles: dict[str, str]) -> dict:
    """Use isolated paths and the test account instead of system ownership."""
    return {
        "workstation_manager_use_become": False,
        "wireguard_directory": str(destination),
        "wireguard_owner": pwd.getpwuid(os.getuid()).pw_name,
        "wireguard_group": grp.getgrgid(os.getgid()).gr_name,
        "wireguard_restore_plans": [
            {"name": name, "config": config, "dest": str(destination / f"{name}.conf")}
            for name, config in profiles.items()
        ],
    }


def invoke(root: Path, tasks: list[dict], values: dict, *, check: bool = False):
    """Run real tasks with bounded execution and assert secret redaction."""
    playbook = write_local_playbook(root / "playbook.json", tasks, values)
    command = ["ansible-playbook", "--inventory", "localhost,", str(playbook)]
    if check:
        command.append("--check")
    result = run_playbook(command, ansible_environment(root), cwd=root)
    assert PRIVATE_KEY not in result.stdout + result.stderr
    return result


def test_wireguard_collection_and_restore_preserve_keys_permissions_and_check_mode(tmp_path: Path) -> None:
    """The real filesystem boundary must preserve secrets, unrelated files, and previews."""
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir(mode=0o700)
    sentinel = tmp_path / "hook-must-not-run"
    config = CONFIG.replace("[Peer]", f"PostUp = touch {sentinel}\n[Peer]")
    (source / "tet.conf").write_text(config)
    values = variables(destination, {"tet": config, "matching": CONFIG})
    values["workstation_backup_wireguard_directory"] = str(source)
    values["expected_config"] = config
    tasks: list[dict] = [
        COLLECT,
        {
            "ansible.builtin.set_fact": {
                "planned": "{{ workstation_backup_local_wireguard_profiles "
                "| neilime.workstation_backup.backup_wireguard_sync_actions([]) }}"
            },
            "no_log": True,
        },
        {
            "ansible.builtin.assert": {
                "that": [
                    "planned | length == 1",
                    "planned[0].name == 'tet'",
                    "planned[0].fields[0] == {'name': 'workstation_manager_type', 'type': 0, 'value': 'wireguard'}",
                    "planned[0].fields[1] == {'name': 'config', 'type': 1, 'value': expected_config}",
                ]
            },
            "no_log": True,
        },
        RESTORE,
    ]
    preview = invoke(tmp_path, tasks, values, check=True)
    assert preview.returncode == 0, preview.stdout + preview.stderr
    assert not destination.exists()
    destination.mkdir(mode=0o755)
    matching = destination / "matching.conf"
    matching.write_text(CONFIG)
    matching.chmod(0o644)
    unrelated = destination / "unmanaged.conf"
    unrelated.write_text("unmanaged data\n")
    restored = invoke(tmp_path, tasks, values)
    assert restored.returncode == 0, restored.stdout + restored.stderr
    assert (destination / "tet.conf").read_text() == config
    assert destination.stat().st_mode & 0o777 == 0o700
    for path in (matching, destination / "tet.conf"):
        assert path.stat().st_mode & 0o777 == 0o600
    assert unrelated.read_text() == "unmanaged data\n"
    assert not sentinel.exists()
    repeated = invoke(tmp_path, tasks, values)
    assert repeated.returncode == 0, repeated.stdout + repeated.stderr
    assert "changed=0" in repeated.stdout


@pytest.mark.parametrize("obstacle", ["different-profile", "symlink"])
def test_wireguard_restore_rejects_unsafe_destinations_before_any_write(tmp_path: Path, obstacle: str) -> None:
    """A stale recovery copy or a symlink must not overwrite data or partially restore."""
    destination = tmp_path / "destination"
    destination.mkdir(mode=0o755)
    original = tmp_path / "original"
    original.write_text("local data must survive\n")
    target = destination / "tet.conf"
    if obstacle == "symlink":
        target.symlink_to(original)
    else:
        target.write_text(original.read_text())
    result = invoke(tmp_path, [RESTORE], variables(destination, {"new": CONFIG, "tet": CONFIG}))
    assert result.returncode != 0
    assert target.read_text() == original.read_text() == "local data must survive\n"
    assert not (destination / "new.conf").exists()
    assert destination.stat().st_mode & 0o777 == 0o755

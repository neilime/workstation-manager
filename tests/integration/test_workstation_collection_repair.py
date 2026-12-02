"""Exercise collection repair through bootstrap with a local Galaxy artifact."""

import json
import shlex
import subprocess
import sys
from pathlib import Path

from ansible_test_helpers import ansible_environment
from entrypoint_test_helpers import sudo_passthrough_script, write_mock_commands

ENTRYPOINT = Path(__file__).parents[2] / "workstation.sh"


def test_bootstrap_restores_missing_collection_plugins_and_metadata(tmp_path):
    """Repair managed collections without reading or changing broken personal installations."""
    collections = tmp_path / "collections"
    environment = ansible_environment(tmp_path, ANSIBLE_COLLECTIONS_PATH=str(tmp_path / ".ansible/collections"))
    write_mock_commands(tmp_path, {"sudo": sudo_passthrough_script("unset ANSIBLE_COLLECTIONS_PATH\n")})
    environment["PATH"] = f"{tmp_path}:{environment['PATH']}"
    source = tmp_path / "source"
    source.mkdir()
    (source / "galaxy.yml").write_text(
        json.dumps(
            {
                "namespace": "fixture",
                "name": "preferences",
                "version": "1.0.0",
                "readme": "README.md",
                "authors": ["Fixture"],
            }
        )
    )
    (source / "README.md").write_text("Synthetic collection for bootstrap repair.\n")
    plugin = Path("plugins/filter/probe.py")
    (source / plugin).parent.mkdir(parents=True)
    plugin_source = "class FilterModule:\n    def filters(self):\n        return {'probe': str}\n"
    (source / plugin).write_text(plugin_source)
    build = subprocess.run(
        ["ansible-galaxy", "collection", "build", str(source), "--output-path", str(tmp_path)],
        env=environment,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    personal_metadata = tmp_path / ".ansible/collections/ansible_collections/fixture/preferences/MANIFEST.json"
    personal_metadata.parent.mkdir(parents=True)
    personal_metadata.write_text("Broken personal collection metadata.\n")
    personal_cache = personal_metadata.parent / "plugins/filter/__pycache__"
    personal_cache.mkdir(parents=True)
    personal_cache.chmod(0o500)
    requirements = tmp_path / "requirements.yml"
    requirements.write_text(
        json.dumps({"collections": [{"name": str(tmp_path / "fixture-preferences-1.0.0.tar.gz"), "type": "file"}]})
    )
    installed = collections / "ansible_collections/fixture/preferences"
    unrelated = collections / "ansible_collections/personal/other/data.txt"
    unrelated.parent.mkdir(parents=True)
    unrelated.write_text("Preserve unrelated collections.\n")
    script = (
        ENTRYPOINT.read_text().rsplit('main "$@"', 1)[0]
        + f"\nANSIBLE_VENV_DIR={shlex.quote(str(Path(sys.executable).parent.parent))}\n"
        + f"COLLECTIONS_INSTALL_DIR={shlex.quote(str(collections))}\n"
        + f"install_collection_requirements_file {shlex.quote(str(requirements))}\n"
    )
    # Real Galaxy installation is needed: command mocks cannot expose its
    # decision to skip a damaged installation based only on collection metadata.
    for repair in (False, True):
        if repair:
            (installed / plugin).unlink()
            (installed / "MANIFEST.json").unlink()
        result = subprocess.run(
            ["sh", "-s"],
            input=script,
            env=environment,
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert (installed / plugin).is_file(), result.stdout + result.stderr
        assert (installed / plugin).read_text() == plugin_source
        assert (installed / "MANIFEST.json").is_file()
        assert unrelated.read_text() == "Preserve unrelated collections.\n"
        assert personal_metadata.read_text() == "Broken personal collection metadata.\n"
        assert personal_cache.stat().st_mode & 0o777 == 0o500

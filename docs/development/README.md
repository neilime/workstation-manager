# Development

Use Git, Make, and Docker Engine. Run workstation-changing tests in the Lima VM.
Read [AGENTS.md](../../AGENTS.md) and apply the
[documentation review](documentation.md#review-each-change) before completing
each change. Keep guides current and decision history in ADRs; regenerate
GitHub Actions and workflow readmes from their sources.

## Repository layout

| Path                                                                              | Responsibility                                                    |
| --------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| [`workstation.sh`](../../workstation.sh)                                          | Public setup, backup, cleanup, and help commands.                 |
| [`ansible/group_vars/all.yml`](../../ansible/group_vars/all.yml)                  | Public defaults and workstation tool pins.                        |
| [`ansible/tasks/`](../../ansible/tasks/)                                          | Configuration resolution and orchestration.                       |
| [First-party collections](../../ansible/collections/ansible_collections/neilime/) | Setup, backup, restore, cleanup, and shared state.                |
| [`docker/tooling/`](../../docker/tooling/)                                        | Ansible and Python validation environment.                        |
| [`tests/`](../../tests/)                                                          | Local unit tests, isolated integration tests, and shared helpers. |
| [`e2e-tests/`](../../e2e-tests/)                                                  | Lima workflows and VM assertions.                                 |
| [`ci/`](../../ci/)                                                                | Tooling launchers and report helpers.                             |

Keep orchestration in roles and playbooks, reusable Python in
`plugins/module_utils/`, and thin Ansible adapters in `plugins/modules/` and
`plugins/filter/`. Roles consume `workstation_manager_resolved`.

The owning collections are `workstation_setup`, `workstation_backup`,
`workstation_restore`, and `workstation_cleanup`. Put shared state serialization
and baseline markers in `workstation_state`. Configuration changes update defaults,
normalizers, the private override example, tests, and the relevant guide together.

Backup source roles use the shared
[recovery decision contract](automation.md#recovery-decisions).

### Python packages

Group related helpers under `plugins/module_utils/` in their owning collection.
Use fully qualified collection imports so Ansible bundles module dependencies,
and keep package initializers empty. Import helpers from their owning modules;
public module and filter names belong to the thin adapters.

| Collection            | Packages and responsibilities                                                                                                                                                                                                               |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `workstation_setup`   | `desired_state/` for configuration normalization; `ai/`, `bitwarden/`, `chezmoi/`, `editor/`, and `github/` for their integrations; `desktop/` for session access, memory alerts, and extension archives; `browser/` for profiles and Sync. |
| `workstation_backup`  | `archive/` for planning, manifests, exports, archive writing, and progress; `git/` for repository inventory and synchronization; `recovery/` for decision validation and key reconciliation.                                                |
| `workstation_restore` | `archive/` for archive safety and extraction planning.                                                                                                                                                                                      |

Keep standalone helpers at the collection root when they have no related modules,
including the shared JSONC parser, Snap removal, Git signing, backup terminal I/O,
and managed-state serialization. Mirror package directories in collection unit
tests. Tests that invoke real Ansible, terminals, or subprocess protocols stay in
`tests/integration/`.

## Local checks

```sh
make setup
make lint
make check-ansible
make check-collections
make test
```

| Command                  | Checks                                                              |
| ------------------------ | ------------------------------------------------------------------- |
| `make setup`             | Builds the tooling image; CI pulls its published image.             |
| `make lint`              | Static checks in the separate linter image, including Ansible Lint. |
| `make check-ansible`     | Top-level playbooks against the local inventory.                    |
| `make check-collections` | First-party `ansible-test sanity` checks.                           |
| `make test-unit`         | Fast host and collection unit tests.                                |
| `make test-integration`  | Isolated Ansible and terminal tests.                                |
| `make test`              | Unit and integration suites.                                        |

Select tests with `TEST_ARGS="-k desired_state"`. Integration tests use two
workers; set `HOST_TEST_WORKERS=1` for sequential runs. `make test-host` selects
`tests/unit/` and `tests/integration/`; `make test-collections` selects collection
sanity and unit checks. These convenience targets overlap `make test`; CI runs
the shared Ansible action and `make test` once each.
VM tests use the separate [end-to-end workflow](e2e-tests.md).

### Coverage ownership

| Location                 | Responsibility                                                                                                                             |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ |
| Collection `tests/unit/` | Parsing, normalization, planning, and recovery decisions in the owning Python helpers. Temporary files and local Git fixtures are allowed. |
| `tests/unit/`            | Bootstrap and CI helpers with isolated command stand-ins; public configuration and dependency-update contracts.                            |
| `tests/integration/`     | Real Ansible wiring, terminal interaction, subprocess protocols, and process lifecycle. No live credentials or workstation changes.        |
| `e2e-tests/`             | Installed behavior, desktop sessions, and recovery against live services in the Lima VM.                                                   |

Directory selection defines the local layers; no marker is needed to keep a new
integration test out of `make test-unit`. Plain `pytest` collects both local
layers and collection units, excluding VM assertions. The Make targets collect
only their selected directories and report the slowest tests.

Before adding cases, apply the [test selection rules](../../AGENTS.md#validation-and-completion):
identify a supported failure that existing coverage misses and use the cheapest
reliable layer. Unit tests cover representative inputs and meaningful boundaries;
combinations need a specific interaction contract. Integration tests verify
wiring, reruns, previews, and failure propagation without repeating the unit
matrix. Preserve distinct archive-safety, recovery, permissions,
credential-redaction, and user-data checks. VM assertions verify installed behavior.

Measure added or expanded integration tests and expensive fixtures with the
existing duration output. Explain their unique coverage and runtime cost in the
PR, consolidate overlapping cases, and reuse passing results until relevant code
or inputs change. Documentation-only edits need lint and link checks.

For a complete timing breakdown, run
`REPORTS_DIR=.reports make test TEST_ARGS="--durations=0"`. The JUnit files under
`.reports/tests/` include fixture setup and teardown in each case's duration;
compare runs with the same worker count and tooling image. A counted test can
execute several playbooks, so inspect its setup and internal scenarios before
removing coverage. Keep full lifecycle checks in representative cases and seed
existing state directly when another test already verifies its creation.

Reuse `tests/support/ansible_test_helpers.py` for bounded playbook runs and isolated
controller state, and the adjacent entrypoint helpers for terminal fixtures.
The shared Ansible environment enables pipelining, matching `workstation.sh`;
transport tests can explicitly override `ANSIBLE_PIPELINING` when needed.
When replacing external operations, preserve role imports and `tasks_from`
entrypoints so tests exercise Ansible's role-relative task lookup.
Keep mutable homes and process state local to each test; share setup only when
the fixture is immutable. Seed authenticated CLI state for read-only collection
cases; keep login, unlock, and retry flows in their dedicated scenarios.
Use synthetic inputs and maintained configuration
instead of release snapshots or assertions about source layout.

`make setup` consumes the [controller requirements](../../ansible/requirements.txt),
[collection manifest](../../ansible/collections/requirements.yml), and tooling/test
requirements. Rebuild after changing them. Tests use the image's Python and
installed dependencies. Tooling containers run with the host UID/GID and a
temporary container home; `make tool-shell` opens an interactive session.

The tooling image includes `systemd-tmpfiles` so temporary storage tests exercise
the actual directory-lock and cleanup behavior with isolated homes and rules.

`make lint-fix` rewrites files. `make ci` runs it before syntax, sanity, and tests;
review its diff. Documentation-only changes require applicable lint and local
link checks. Do not edit generated caches, reports, vendored collections, or
test output.

CI runs the linter and Ansible validation in separate jobs. The Ansible matrix uses
Hoverkraft's `ci-github-iac/actions/ansible/test` to compose the Ansible community's
collection sanity action. Native JUnit reports feed summaries, annotations, PR
comments and artifacts. Ansible Lint, including syntax checks, stays in the linter
job. The Ansible Core version comes from `ansible/requirements.txt`; upstream actions own
Python setup, test containers and their dependency caches. Collection sanity uses
the Python major/minor read from the resolved tooling image, matching the supported
Ubuntu environment and local checks without duplicating a runtime pin. The workflow
selects an upstream sanity image by tag and digest; keep its Core series aligned
with the controller requirements. Local
`make check-ansible` and `make check-collections` remain available.

The memory-alert helper also runs as an installed standalone CLI and shares its
threshold validation with setup. Its process, output, and exit calls have
line-scoped `ansible-bad-function` exceptions. Each exception has its own
`unknown-option-value` guard because Super-Linter's pylint does not load Ansible's
checker. Validate changes to this helper with both lint and collection sanity.

Unit/integration and VM jobs resolve and reuse the consumer tooling image. Images
are reused by a fingerprint of the Dockerfile, its copied inputs, ignore files,
Ubuntu base digest, architecture, and UTC calendar week. A miss builds the image;
registry and authentication failures stop resolution. These jobs consume the
selected immutable digest and mount the current checkout. The weekly refresh
also invalidates package-install build layers. Input-addressed registry tags are
retained and share image layers.

## Detailed guides

- [Documentation rules](documentation.md): audience, current behavior, ADR history, and review checklist.
- [Automation](automation.md): source selection, unattended credentials, and Bitwarden integration.
- [Project skills](project-skills.md): declarations, installation, and updates.
- [Dependency updates](dependencies.md): pin ownership and update handlers.
- [End-to-end tests](e2e-tests.md): VM isolation, credentials, phases, teardown, and reports.
- [Browser adapters](browser-adapters.md) and [AI adapters](ai-tools.md): extension contracts.
- [ADRs](adr/README.md): decisions, rationale, and historical evidence.

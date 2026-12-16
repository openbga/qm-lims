# Contributing to OpenBGA QM LIMS

Thank you for your interest in OpenBGA QM LIMS, an open-source manufacturing quality-control LIMS. This guide explains how to contribute and what reviewers look for. Please also read the [Code of Conduct](CODE_OF_CONDUCT.md).

## Ways to contribute

- Report a bug or propose a feature through the issue forms. Search existing issues first.
- Improve documentation, including the page documentation in [docs/pages/](docs/pages/).
- Fix a bug or add tests. For anything larger than a small fix, open an issue first so the approach can be agreed before you invest time.
- Review pull requests and reproduce reported problems.

Report security vulnerabilities privately, not in issues: see [SECURITY.md](SECURITY.md). Report conduct concerns as described in the [Code of Conduct](CODE_OF_CONDUCT.md). Support requests are not handled through issues; see "Project and support" in the [README](README.md#project-and-support).

## Synthetic data only

Never put real laboratory, customer, patient or personal data, real credentials, PINs, database dumps or screenshots of a real system into issues, pull requests, tests or fixtures. Use obviously synthetic values.

## Local setup

Use Python 3.14, [uv](https://docs.astral.sh/uv/) and Docker Compose. The development database is PostgreSQL 17 on port 55433. Follow [Local development](README.md#local-development) in the README for installing dependencies, starting the database, migrating, creating the first administrator and assigning roles. To only look at the running application, the README's [Quick start](README.md#quick-start) runs it with Docker Compose. [Synthetic demonstration](README.md#synthetic-demonstration) describes optional demo data for development.

## Checks before a pull request

Use the commands below on the affected tests and browser journeys while developing.
Report the revision, commands and results in the pull request. Give shared contracts,
authorization, migrations and release decisions full coverage. Reuse passing results
until their inputs change.

For CI-only edits, the quick job checks workflow YAML and the diff without installing
the application or running its tests. Release candidates still receive full verification.

The `quick` job checks formatting, Django configuration, migration drift and the changelog.
It runs focused tests for documentation, presentation and supported changes with matching
tests. Drafts run a small baseline. Marking a PR ready re-evaluates the entire diff.
Unknown paths and shared infrastructure trigger full verification on ready PRs. Wait for
all selected jobs on the reviewed revision, including the changelog policy. Review can
start while they run.

PRs to `main` run the complete suites before promotion. A weekly run tests the integrated
branch. Use manual dispatch for a coordinated integration candidate or investigation.
Pushes to `develop` and `main` run the container smoke test. Investigate a failed
integration before promoting another release. See the [release evidence requirements](docs/operations.md#validation-pack-of-a-release).

Run these commands against the Compose PostgreSQL database. Pass the affected test paths to pytest for a focused run.

- `uv run ruff check .` and `uv run ruff format --check .`
- `uv run python manage.py check`
- `uv run python manage.py makemigrations --check --dry-run`
- `uv run python manage.py collectstatic --noinput` (needed before template tests)
- `uv run pytest -n auto` (parallel workers; plain `uv run pytest` runs the same tests in one process)
- `uv run python manage.py changelog --check` (`CHANGELOG.md` is generated from `changelog.d/`)

Copy `.env.example` to `.env` and export `UV_ENV_FILE=.env` as shown in the README, so that `uv run` supplies `DEBUG`, `DATABASE_URL` and, on macOS, the PDF library path. pytest creates its own test database; set a distinct `TEST_DATABASE_NAME=test_...` if several test runs share one server. The browser tests in `e2e/` need the `e2e` dependency group and can be selected locally. Full CI runs all journeys. Every browser action there waits until the page's deferred scripts have run (`e2e/conftest.py`); a test that must act earlier says so with `@pytest.mark.before_page_scripts`. `E2E_CPU_THROTTLE=4` runs the pages on a slowed CPU, as on a busy CI runner.

## Preparing staff interface messages

English is the only supported interface language. The shared toolbar, navigation, role names and help controls have message identifiers for review. To extract them, put the GNU gettext tools on your path and run these commands from the repository root.

```sh
review_dir="$(mktemp -d)"
uv run --locked python scripts/shell_messages.py > "$review_dir/staff-shell.pot"
```

The helper copies the files listed in [scripts/shell_messages.py](scripts/shell_messages.py) into a temporary directory before running Django's `makemessages`. This keeps the extractor away from uploads, local settings, installed packages and generated files. It uses no deployment configuration or database. The gettext tools are only needed for catalog work.

When adding a shell message, use a literal with a context in `pgettext_lazy` or the Django `translate` and `blocktranslate` tags. Add the source file to the helper if needed. Pass translated labels to JavaScript through the template. Keep role codes, routes, identifiers, names entered by users and stored evidence out of message identifiers.

Keep drafts outside the repository. Review messages as plain text, including the names of controls read by screen readers. Preserve named placeholders such as `%(total)s` in every plural form and `{width}` in the help panel’s size label. For a draft at `$review_dir/django.po`, check it with `msgfmt --check --check-format -o "$review_dir/django.mo" "$review_dir/django.po"`. A catalog for the shared controls alone is incomplete. Enabling a language also needs reviewed page content, reports and notifications, and layout and accessibility checks in that language.

The browser tests use synthetic messages and Django’s active language direction to preview the staff shell. After the [test setup](#checks-before-a-pull-request), run `uv run --locked --group e2e pytest -c e2e/pytest.ini e2e/test_shell_direction.py`. In the preview, navigation starts on the right and Help opens on the left. Keep English pages, form dialogs and help articles left to right until their own translations are ready for review. The preview leaves language settings unchanged.

### Reviewing staff notices

Extract the shared notice labels, Planning reminders, messages for failed background requests and prompts for recording contact about a withdrawn certificate separately.

```sh
uv run --locked python scripts/shell_messages.py --group notices > "$review_dir/notices.pot"
```

Keep each sentence whole so translators can move the named values. Preserve `%(certificate)s`, `%(recipient)s` and the browser’s `{status}` placeholder. Mark text at its source with a literal context. The shared notice component displays the message it receives, which may include staff input. Never use record data as a message key.

Recording contact saves evidence of contact already made. It sends nothing. Keep the original method codes and English model labels used in the audit reason. The form’s display labels have their own translation context.

### Reviewing document headings

Fixed headings on certificates of analysis and printed lot records have a separate catalog. Use the review directory above and run the extractor with the document group.

```sh
uv run --locked python scripts/shell_messages.py --group documents > "$review_dir/document-headings.pot"
```

Keep each heading literal, with `noop` and a fixed context, as in `{% translate "Results" noop context "Certificate heading" %}`. Django extracts the message for review and prints the original English even under a language override. Exclude record identifiers, dynamic titles, remarks, results and scientific statements. A future change to the printed language needs approved wording, font and layout checks, and a decision on how to record the language of newly issued documents. Existing certificates keep their issued bytes.

## Changelog entries

Every change that users, deployers or integrators can observe adds one file to [changelog.d/](changelog.d/) in the same pull request. The application shows these entries under **What's new**, and `CHANGELOG.md` is generated from them, so never edit `CHANGELOG.md` by hand.

1. Add `changelog.d/YYYY-MM-DD-short-slug.md`, dated the day you write it, with the front matter `date`, `type` (`added`, `changed`, `fixed`, `removed`, `deprecated` or `security`), `impact` (`high`, `medium` or `low`) and `title`, and optionally `area`, `link` (a page's URL name) and `pr`. Below it, one to three plain sentences for the people who use the application; settings, migrations, dependencies and upgrade steps go under `## Technical notes`.
2. Run `uv run python manage.py changelog` and commit the entry with the regenerated `CHANGELOG.md`.

Changes nobody outside the code can observe (refactors, tests, CI, internal documentation, the presentation website) need no entry: say so in the pull request, and a maintainer adds the label `no-changelog` if the `changelog` check asks for one. The format, how to rate impact and how to word an entry are in the [`changelog-entry`](.agents/skills/changelog-entry/SKILL.md) skill.

A branch that added bullets to `CHANGELOG.md` before entry files existed moves each bullet into an entry file (its technical text under `## Technical notes`), then regenerates the file; `manage.py changelog --check` says the same when it finds hand edits.

## Engineering rules

Reviewers enforce these. Read [AGENTS.md](AGENTS.md), [docs/architecture.md](docs/architecture.md) and [docs/ui-standards.md](docs/ui-standards.md) for the full set.

| Rule | In practice |
|---|---|
| PostgreSQL only | Tests that touch the database run on PostgreSQL. Row locks and immutable-history triggers do not exist in SQLite; never substitute it. |
| Conventional stack | Django, PostgreSQL, standard authentication and forms, and the shared Bootstrap design system. No second UI framework, homemade authentication or speculative abstractions. |
| Exact numbers | Use `Decimal` for scientific values and comparisons. Never use floats for results, limits or rounding. |
| Server-side authorization | Every scientific transition authorizes on the server, rechecks the current revision and state, and commits the state change, the signature and the attributed audit record together or not at all. |
| No self-review | The person who produced a result cannot review or approve it, including when one account holds several roles. Administrator status is not scientific authority. |
| Originals are kept | Preserve original observations and approved rule, specification and method revisions. Corrections and amendments add linked records; never silently overwrite a signed record. |
| PINs are secrets | Store PINs and passwords only as hashes made with the standard hasher, rate-limit and lock failures, and require re-entry for every signing. Never store a submitted PIN or password in clear text, and never log or display PINs, passwords or their hashes. Failed credential attempts must be recorded even when the action is refused. |
| Test the refusals | Add tests for refused, stale and locked paths and for role boundaries, not only the successful path. |
| Traceability | A new test module, or a test that gives evidence for another product requirement, is traced in [docs/traceability.toml](docs/traceability.toml) under each requirement it gives evidence for (or under `[project]`). A new requirement in [docs/product.md](docs/product.md#requirements-and-traceability) needs at least one traced test. A test that skips in CI leaves the pack incomplete unless `[skips]` in the map gives the reason. A new app's test directory is added to `testpaths` in `pyproject.toml`, or CI never runs it. `tests/test_validation_pack.py` refuses an incomplete map and a test directory pytest does not collect; the [validation pack](docs/operations.md#validation-pack-of-a-release) of each release is built from it. |
| Page documentation | Any change to a staff page or named URL (actions, tabs, fields, permissions, filters, defaults, validations, transitions, signatures, audit effects) updates its file in [docs/pages/](docs/pages/) in the same change, written with the [`document-page`](.agents/skills/document-page/SKILL.md) skill. The reference checks in `pagedocs/tests` must pass. |
| Wording | Do not name, compare or allude to other laboratory-software products or vendors. Do not claim regulatory compliance, validation or certification. Regulatory statements need a primary source recorded in [docs/regulations.md](docs/regulations.md) with its URL, access date, jurisdiction and caveats. |
| Secrets | Keep credentials, real data, dumps and runtime output out of Git. Treat uploaded files and external documents as untrusted input. |

## Working with coding agents

[AGENTS.md](AGENTS.md) holds the working rules for coding agents in this repository. They are the engineering rules above, in more detail. If you use an agent, you remain responsible for the change you submit: check its work against the source and run the checks yourself.

### Agent tooling

Shared agent instructions live in `.agents/`. `.claude/skills` and `.claude/rules` are symlinks to `.agents/skills` and `.agents/rules`, so agents that read either directory load the same files. `.claude/` itself stays a real directory for personal, untracked settings.

| Kind | File | Use |
|---|---|---|
| Skill | [`build-page`](.agents/skills/build-page/SKILL.md) | Building or changing any page, form, dialog or template: page types, `{% load ui %}` components, controls, lists, tokens, icons |
| Skill | [`document-page`](.agents/skills/document-page/SKILL.md) | Writing or updating the in-app page documentation in `docs/pages/` |
| Skill | [`changelog-entry`](.agents/skills/changelog-entry/SKILL.md) | Writing the `changelog.d/` entry of a change, rating its impact, regenerating `CHANGELOG.md`, moving hand-written bullets into entries |
| Skill | [`project-code-review`](.agents/skills/project-code-review/SKILL.md) | The pre-PR gate: diff review against `AGENTS.md` and the UI rules, fixes, the CI checks, browser journeys, before/after screenshots |
| Rule | [`backend.md`](.agents/rules/backend.md) | The helpers behind the backend rules: role checks, signed transitions, PIN handling, audit, revisions, exact decimals, migrations, tests and traceability |
| Rule | [`frontend.md`](.agents/rules/frontend.md) | Short frontend rules: components, tokens, icons, controls, signing dialog, page documentation |

Before/after screenshots for pull requests come from `scripts/ui_compare/capture.py` (see the `project-code-review` skill).

## Pull requests

- Branch from `develop` and open pull requests against `develop`, where changes are integrated. `main` holds the released state: maintainers update it only by a pull request from `develop`, and a `release-source` check rejects pull requests into `main` from any other branch. Both branches are protected: no direct pushes, force pushes or deletion, and the `checks` jobs must pass.
- Keep each pull request small and focused on one change. Separate unrelated fixes.
- Include tests that fail without your change, and say how you ran them.
- Do not edit existing migrations. Add a new migration when the schema must change, and keep schema changes rare.
- Do not change dependencies or the lockfile unless the change requires it.
- Use conventional commit subjects, for example `feat: add ...`, `fix: correct ...`, `docs: clarify ...`, `test: cover ...`, `refactor: ...`, `chore: ...`.
- Fill in the pull request template. Be ready to revise: a maintainer may ask for changes or decline a change that does not fit the project's scope.

## Licensing of contributions

OpenBGA QM LIMS is licensed under the GNU Affero General Public License, version 3 only (AGPL-3.0-only); see [LICENSE](LICENSE) and [NOTICE](NOTICE). By submitting a contribution you agree that it is licensed under the same terms (AGPL-3.0-only), and that you have the right to submit it. You keep the copyright in your contribution. There is no separate contributor agreement. Do not submit code you do not have the right to license this way, and tell us about any third-party material and its licence so it can be listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

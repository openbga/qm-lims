# OpenBGA QM LIMS: free, open-source LIMS for manufacturing quality control

[![checks](https://github.com/openbga/qm-lims/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/openbga/qm-lims/actions/workflows/checks.yml)

OpenBGA QM LIMS (QM for quality management) is a free, open-source laboratory information management system for manufacturing quality-control laboratories in pharma/biotech, supplements, food, chemicals and devices. One shared workflow uses versioned configuration, independent review, PIN signatures and audit history. It is built with Django, PostgreSQL and locally served Bootstrap/HTMX assets, and is an [OpenBGA](https://github.com/openbga) project. Presentation: <https://openbga.github.io/qm-lims/>.

> **Status: early development (version 0.1.0).** This is not a completed MVP and has not been validated for production or regulated use. Use synthetic data only. No regulatory compliance is claimed.

**Hosted demo:** [OpenBGA QM LIMS on Render](https://fresh-coa-lims.onrender.com/). Sign in with an assigned demo account; there is no public signup. Use synthetic data only.

## What is implemented

The implemented workflow covers approved methods/specifications and sampling assignments → lot receipt with supplier, delivery and container details and, where they apply, the lot's expiry and retest dates, and the results stated on the supplier's certificate kept apart from the laboratory's own, one of which can be accepted in place of a test under a signed supplier qualification → sample → numeric, count, qualitative and calculated observations, typed, imported from the instrument's export file or read from a connected balance or meter, with the instruments and reagent lots used, replicates and batch QC, or the result an approved contract laboratory reported → OOS/retest where needed, or a signed record that a test cannot be completed with its repeat → independent signed review → QC disposition, refused after the expiry date and from the retest date on, or the signed rejection of the lot → immutable PDF CoA and amendments, printing the dates, for all of the lot's requirements or for one customer or market of the lot with its specification's tests and limits, written as tagged PDF/A-3a (also declaring PDF/UA-1) that carries the certificate's data in a machine-readable form → later, for released material whose retest date is near, a reassessment on a new sample concluded by quality with a later retest date or the end of its use. When equipment, a reagent or standard, a supplier or a contract laboratory fails, a quality-owned impact assessment names the tests, lots, stability studies and certificates it may have affected, records a decision on each, can hold affected lots and is concluded with an independent signature; an issued certificate is withdrawn with a signature and the notification of its recipients recorded. A lot recorded in error is cancelled with a signature before anything is done with its material. Laboratory resource records, qualification authorization, stability protocols with each pull tested in the system, reserves, retention obligations and holds are also implemented, as are the laboratory's own validation records: its signed acceptance of its intended use and its rehearsals of recovery, downtime and upgrades. Open tests are planned on a work list by due date, analyst and instrument, with reminders of calibrations, stability pulls and reagent lots falling due.

| Implemented boundary | Current limit |
|---|---|
| Native analytical testing | Numeric, count and qualitative results; limits that include or exclude their boundary; results reported as less than a value kept as recorded. Approved precision rounds half-up, null precision compares the exact mean. Nonterminating or more-than-eight-decimal exact means fail submission. A method version can define one calculation from named inputs; the result keeps the inputs and the formula. A method version can also define how its instrument's delimited export file is read, so results are imported from the stored file with the row each came from. Raw-data files are stored with a checksum. Values can be read from METTLER TOLEDO (MT-SICS) and A&D balances and Orion Star A-series meters connected to the analyst's computer, in Chrome or Edge; every reading is kept as the device sent it. Greater-than results and non-numeric batch QC checks are not supported |
| Laboratory operations | Recording a result or a batch QC check requires a current analyst qualification for the method and checks the instruments and reagent or standard lots selected; a method version can list the kinds of instrument and the reagents, standards and solutions suitable for it, and entries under it accept only those, beside their calibration, release and expiry checks. Training records, acknowledged by the trainee, support the qualifications approved from them; a qualification is for performing the work or for reviewing its results, and a method version can ask that its results be reviewed by someone qualified to review the method. A rule set can reserve the release of its lots and their certificates for quality people qualified for an activity it names; the qualification relied on is kept with the signed decision. Records of a method's validation, verification or transfer, with each characteristic's criterion and result, are approved by an independent quality signature, and a method version can rely on one: its approval checks the record again and keeps it. Quality plans each method's proficiency testing rounds and interlaboratory comparisons; the laboratory records its results with the provider's scores, an independent quality person reviews the outcome with a signature, and an unsatisfactory result needs corrective follow-up closed by another quality person. Reports to an accreditation body are not made |
| Planning | A work list of the tests open or awaiting review, each due by a planner's date or by the turnaround target quality sets for its kind of work, with an assigned analyst and a planned instrument; a workload by analyst and instrument; reminders of calibrations, stability pulls, reagent lots, qualifications and proficiency testing results falling due and of out-of-trend alerts not yet evaluated, shown in the application, not sent; turnaround and right-first-time figures of the tests reviewed in a period, by kind of work, material, method, analyst or month, each count opening the tests behind it, with a CSV export, for reviewers, quality, auditors and admins. Planning authorizes no work |
| Trends | A trend chart for a test of a material at a stage plots its reviewed release results in the order their reviews were signed, with limits approved by signature (mean ± 3σ from a baseline of results, or entered) and the run rules quality chooses; a result that meets its specification and breaks a rule raises an out-of-trend alert, shown on the chart, the reminders and the disposition page, and quality evaluates it with a conclusion signed by someone independent of the findings and of the results' data. Alerts do not hold a lot. A trend chart of stability results follows a test at one storage condition for the studies of a protocol, by study and months on stability, with approved rules (prediction intervals of the study's earlier results and of other studies at the time point, a change from the initial result, the study's line projected to a shelf life); its alerts show on the chart, the study, the pull and the reminders and are evaluated the same way. **Product review** gathers a material's lots received or decided in a period with every result, statistics by test, investigations, stability results, out-of-trend alerts, shelf-life conclusions, certificates and version changes, and exports them as CSV tables with checksums and an audited purpose for the laboratory's periodic product review |
| Stability | Protocols, scheduled pulls and each pull tested against the protocol's acceptance criteria with independent review and a signed outcome, without changing the lot's record; results by condition and time point. A shelf-life evaluation of a test at a storage condition fits the studies' results by regression, tests whether they can be pooled and finds where the 95 % confidence limit meets the acceptance criterion (the method of ICH Q1E); an independent quality person concludes it with a signature that records the shelf life. Trend rules for stability results and reports to authorities are not implemented |
| Validation records | Accepting the intended use freezes the approved configuration and the release in force, and the record then shows what changed since; rehearsals of recovery, downtime and upgrades keep their evidence files and a signed acceptance. They hold no work and do not replace the laboratory's own validation. The `acceptance_journeys` command runs passing, failing, corrected, rejected and amended records end to end in a new database of the deployment's environment and keeps a report, the lot records and certificates with checksums; it uses synthetic configuration, not the laboratory's |
| Reporting | Signed issuance/amendments with stored PDF bytes, snapshots and checksums; each version's [certificate data](docs/certificate-data.md) as JSON, attached to its PDF (PDF/A-3a, also declaring PDF/UA-1) and downloadable beside it; signed withdrawal keeps every issued version and records how each recipient was notified; a certificate file someone holds is checked against every issued version (genuine and current, replaced or withdrawn) by staff and, where the deployment sets `CERTIFICATE_CHECK`, by recipients without an account; manufacturer batch release remains a separate decision. A lot's complete record exports as one package (printed copy, electronic copy, stored files and checksums) for admin, quality and auditor; whether it serves as a true copy is the deploying laboratory's validation |

## Documentation

| Read | Purpose |
|---|---|
| [Product](docs/product.md) | Scope, roles, journeys and product requirements |
| [Roadmap](https://openbga.github.io/qm-lims/roadmap.html) | What is done, what comes next and what is planned for later, by capability area |
| [Architecture](docs/architecture.md) | Shared integrity contracts and operational boundaries |
| [Operations](docs/operations.md) | Backup/restore, deployment, the validation pack of a release, the acceptance journeys and identity/signing procedures |
| [UI standards](docs/ui-standards.md) | Components, accessibility and signing interaction |
| [Regulatory requirements](docs/regulations.md) | Dated regulatory matrix, sources and applicability caveats |
| [Certificate data](docs/certificate-data.md) | The machine-readable form of an issued certificate, for systems that read it |
| [Page documentation](docs/pages/) | One file per staff page; the same text is shown in the in-app documentation panel |
| [Contributing](CONTRIBUTING.md) | Setup, checks, engineering rules and pull-request expectations |
| [Security policy](SECURITY.md) | How to report a vulnerability privately; deployment hardening |
| [Changelog](CHANGELOG.md) | What changed, by month and impact; generated from [changelog.d/](changelog.d/) and shown in the application under **What's new** |
| [Working instructions](AGENTS.md) | Rules for coding agents and contributors |

## Quick start

To look at the application without installing Python, run it with Docker Compose. This profile is for local evaluation only: it serves plain HTTP on `127.0.0.1` with `DEBUG=true` and example database credentials. Never use it for a real deployment.

```sh
docker compose --profile evaluation up --build --wait
docker compose exec web python manage.py createsuperuser --username admin
docker compose exec web python manage.py assign_roles admin admin --actor admin --reason 'Initial synthetic instance setup'
docker compose exec web python manage.py seed_demo --actor admin --journey   # optional synthetic demonstration data
```

Sign in at <http://127.0.0.1:8000/accounts/login/>. Nothing is seeded automatically; [Synthetic demonstration](#synthetic-demonstration) explains what the optional seed creates and the accounts it prompts for. If port 8000 or 55433 is taken, prefix the `up` command with `WEB_PORT=8080 DB_PORT=55434`. Stop with `docker compose --profile evaluation down`; add `--volumes` to delete the local database.

## Local development

Use Python 3.14, [uv](https://docs.astral.sh/uv/) and Docker Compose. The PostgreSQL port is **55433**. The example database credentials are local-only. Settings read environment variables: copy `.env.example` to `.env` (ignored by Git) and export `UV_ENV_FILE=.env` so that every `uv run` command loads it.

CoA PDFs are rendered with WeasyPrint, which needs the Pango libraries from the operating system. On Debian/Ubuntu install `libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0` (the packages the `Dockerfile` installs). On macOS run `brew install pango` and uncomment `DYLD_FALLBACK_LIBRARY_PATH` in your `.env` if Python reports `OSError: cannot load library 'libgobject-2.0-0'`; it has to come from the env file because `uv run` does not pass an exported `DYLD_*` variable on. The PDF text assertions also use `pdftotext` from poppler (`poppler-utils`, or `brew install poppler`) and are skipped without it.

```sh
uv sync --locked
cp .env.example .env
export UV_ENV_FILE=.env
docker compose up -d db
uv run python manage.py migrate
uv run python manage.py collectstatic --noinput
uv run python manage.py createsuperuser --username admin
uv run python manage.py assign_roles admin admin --actor admin --reason 'Initial synthetic instance setup'
uv run python manage.py runserver 127.0.0.1:8000
```

### Accounts and roles

**Do not skip `assign_roles` after `createsuperuser`.** The first command creates a Django administrator; the second explicitly grants the laboratory `admin` role and records the bootstrap assignment in the audit trail.

Sign in at <http://127.0.0.1:8000/accounts/login/>. There is no public signup. Admins use **Users and roles** to create named accounts, replace role assignments, deactivate/reactivate accounts and recover credentials. Every administrative web change requires a reason and fresh username/PIN signature. Django admin remains read-only. The audited `assign_roles` operator command remains available; it replaces the complete role set. Neither route permits self-granted additional roles or removal of the last active admin. A superuser has no implicit laboratory role, including `admin`. Admins also control the **Sign-in announcement**: one notice shown on the sign-in page to anyone who opens it, changed with the same reason and signature. A signed-in account with no role lands on **Account access**, which explains whom to ask and shows administrators the appropriate management links and bootstrap guidance. The `admin` role can read every laboratory area, including audit exports and CoA downloads, but needs the designated scientific role for any laboratory mutation.

```sh
uv run python manage.py create_staff analyst analyst --first-name Synthetic --last-name Analyst --actor admin --reason 'Synthetic analyst setup'
uv run python manage.py create_staff reviewer reviewer --first-name Synthetic --last-name Reviewer --actor admin --reason 'Synthetic reviewer setup'
uv run python manage.py create_staff quality quality --first-name Synthetic --last-name Quality --actor admin --reason 'Synthetic quality setup'
```

The audited `create_staff` command prompts privately for a validated password. Use distinct synthetic actors for analyst, reviewer and quality. Each signer enrolls their own PIN at `/signature-pin/` by confirming their login password. PINs contain 8–32 digits; five failed attempts lock signing for 15 minutes. Five consecutive failed passwords pause that account's password sign-in for 15 minutes. Never put passwords or PINs into source files or command-line arguments.

Each person can turn on two-factor sign-in under **Account access**, **Two-factor sign-in**: after the password, a security key or passkey answers the browser's prompt, or an authenticator app on their phone supplies a code, and ten one-time recovery codes cover a lost key or phone. Security keys and passkeys (Web Authentication) are phishing-resistant: they work only at the host name they were registered at, over HTTPS or on `localhost`, not at an IP address. A key that checks its holder's PIN, fingerprint or face also signs in without the password: **Sign in with a passkey** on the sign-in page (`PASSKEY_SIGN_IN=false` turns that off). Wrong codes and refused keys count toward the same five-failure pause. Set `MFA_REQUIRED_ROLES` (for example `admin,quality`, or `all`) to require it; accounts in those roles reach only the setup page until they have done it. An administrator resets another account's two-factor sign-in with a reason and a signature; `uv run python manage.py reset_two_factor <username> --actor <administrator> --reason '...'` does it from the operator shell.

Single sign-on with the organization's identity provider (OpenID Connect) is off until you register the site as a confidential client at the provider, with the redirect URI `https://<host>/accounts/login/sso/callback/`, and set `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` and `OIDC_PROVIDER_NAME` ([operations](docs/operations.md#single-sign-on)). Accounts are still created by an administrator: each person links their own account under **Account access**, **Organization sign-in**, after confirming the password, and then uses **Sign in with** the provider's name. A second factor set up here is still asked, and the PIN is still entered for every signature.

### Rules and the native workflow

For manual configuration, run `uv run python manage.py seed_rules --actor quality`. The five seeded segment presets remain **drafts**. They are synthetic identity-test examples, not complete segment policies. A quality actor other than the author must inspect and sign approval before a rule can be used. Approved intervals must have a finite end. Approving a later version of a rule set, specification, method or sampling plan retires the approved version whose effective period it overlaps, from the new version's start or from the moment of approval if that is later; approved content is never edited. The rule schema accepts required test codes and supported review/disposition meanings. The catalog adds independently approved method/specification revisions, method QC policies and sampling plans; lot assignments preserve their applicability and revision snapshots. Broader market/obligation resolution still needs an approved local policy.

For native work, add the supplier to the register (quality role), receive a lot under an approved effective rule with its receipt details, assign approved specifications and a sampling plan, record sampling provenance, and assign its required tests. For a lot from a supplier, an analyst can also record what the supplier's certificate states against those requirements; recording it never replaces a test. A stated result stands in for a test only when the lot's rule set allows it (`supplier_results` in the policy, which lists the tests the laboratory always performs), a second quality person has signed a qualification of the supplier for the material and the test, and a reviewer who authored none of it signs the acceptance on the lot. Record observations against the frozen requirements, complete the configured replicates/batch QC and submit for independent review. Where an outside laboratory performs a test, quality adds it under Laboratory, Contract laboratories and a second quality person signs its approval for the method; the analyst then records the laboratory's report on the test instead of observations. OOS investigations preserve original data and require controlled assessment, retest/resample authorization and conclusion. Quality disposition checks assigned requirements, analytical completeness/review/investigations, independence and active holds before signing, and, where the lot's rule sets reserve the release (`authorization` in the policy), the signer's qualification for release decisions. A released lot can then receive a signed, versioned CoA. A lot that fails or cannot be used is rejected instead, with grounds, a reason and a signature by an independent quality person, once its investigations are concluded; the lot keeps its records as they stood and takes no more.

A lot can fall under several sets of requirements. Its requirements are assigned under one or more scopes (`general`, and named market or customer overlays such as `eu-market`), and the approved specification of each scope applies in full. A rule set whose policy states `applies_to` (materials, stages, scopes) applies to every lot it names beside the lot's own rule set. A test the specifications state alike is one requirement. Where they state it differently, or something is missing, the lot is on an applicability hold; a difference is decided by a quality person who authored none of the lot's data, with a reason and a signature (Sampling, the lot, **Decide conflicting requirements**). The software merges nothing and picks neither statement. The certificate of such a lot states how each result compares with every one of its specifications, and quality can issue a certificate for one scope instead (Certificates, **Review certificate**, **Certificate for**): it reports the tests that scope's specification states, with its limits, names no other scope and is refused unless every result meets them.

A lot keeps the versions frozen when its requirements were assigned. Once a test exists they are not assigned again: when a specification, a method or the rule set is revised, a quality person who authored none of the lot's data can replace the lot's requirements with a signature (Sampling, the lot, **Replace requirements**). Tests whose requirement is unchanged carry over; the others are kept as superseded and repeated when the analyst assigns the lot's tests again. A replacement is refused while an investigation is open on the lot. New QC batches use the method versions that apply now, or an earlier version while tests in progress are frozen to it; a test frozen to an earlier version cannot be moved into a newer-method batch.

Manual foundation results with analyst-entered limits are available only in `DEBUG` on lots without native assignments. Production disposition requires the assigned-specification path; mixing foundation and native evidence is blocked. This development fallback is not a production workflow.

## Synthetic demonstration

On a fresh development database, after `createsuperuser` **and** `assign_roles admin admin --actor admin --reason 'Bootstrap account administration'`, run `uv run python manage.py seed_demo --actor admin --journey` (it needs `DEBUG=true`, which the example `.env` sets) **instead of** manually running `seed_rules` first.
A superuser may run the seed command without an `admin` role, but it warns explicitly and never grants the actor a role. Complete the bootstrap assignment first to give that account workspace access.
The command privately prompts for synthetic credentials (or reads `DEMO_PASSWORD` and `DEMO_PIN` from the environment), creates five `demo_<role>` users plus the quality-only `demo_config_author`, draft segment rules, draft catalog/sampling profiles and two synthetic suppliers. With `--journey`, it also approves an illustrative chemical rule and creates a foundation result awaiting independent review.
It refuses production mode (unless the deployment declares itself a demonstration, below) and non-demo name collisions, including pre-existing rule presets, and never resets existing credentials on rerun. The configuration author is separate from `demo_quality`, who independently approves it; existing seeded authorship is preserved on rerun. Use `demo_reviewer` and `demo_quality` in separate login sessions to finish this minimal development journey. Omit `--journey` to leave all presets as drafts. Add `--publish-accounts` to list the seeded accounts in the sign-in announcement, with the demo password and PIN, so that anyone who can open the instance can sign in. It lists only accounts that cannot change the announcement (every `demo_` account except `demo_admin`). `demo_admin` signs the announcement and needs its own password and PIN (`DEMO_ADMIN_PASSWORD` and `DEMO_ADMIN_PIN`, or the prompts). The command publishes nothing when an account that can change the announcement accepts a published credential, or a listed account does not accept them, and it never replaces an announcement that already has text. The listed accounts can no longer change their own password or PIN. Catalog/specification/sampling drafts still need an independent quality approver; the seed is not a fully approved native workflow or a validated test panel. Do not seed on deployment.

A public demonstration can return to the seed's state on a schedule. `reset_demo` erases every record and account and runs the seed again, and `render.demo.yaml` is a separate Render Blueprint that runs it every day for the project's demonstration. It runs only where `ALLOW_DEMO_RESET=true` is set and the database is empty or was seeded by `seed_demo`. The same variable lets `seed_demo` run without `DEBUG`, without `--journey`. Never set it where a laboratory keeps its records. See [Demonstration reset](docs/operations.md#demonstration-reset).

## Checks

Run against the Compose PostgreSQL database. pytest creates a separate test database; the local database role must be able to create it. Use a distinct `TEST_DATABASE_NAME=test_...` when another session is testing.

```sh
export UV_ENV_FILE=.env
uv run ruff check .
uv run ruff format --check .
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py collectstatic --noinput
uv run pytest -n auto
uv run python manage.py changelog --check
```

`-n auto` runs the tests on one worker per CPU core, each with its own test database (the name gets a `_gw0`, `_gw1`, ... suffix); omit it to run a few tests in one process. The suite hashes passwords and PINs with the deployed PBKDF2 hasher at a reduced work factor (`conftest.py`); the browser journeys keep the work factor of a deployment. PostgreSQL is required for row locks and immutable-history triggers; SQLite is not a substitute. Headless browser tooling is in the `e2e` dependency group (`uv sync --group e2e`, then `uv run playwright install --only-shell chromium`). Run the browser journeys with `uv run --group e2e pytest -c e2e/pytest.ini e2e`; they use their own disposable test database, and screenshots go to `build/e2e/` (override with `E2E_ARTIFACTS_DIR`). The CI workflow runs the same checks, the browser journeys and a container smoke test. It runs them on pull requests into `develop` and on pushes to `develop`; a release pull request into `main` relies on the results for the same `develop` commit, and a push to `main` repeats only the container smoke test. The container smoke test also runs the [acceptance journeys](docs/operations.md#acceptance-journeys) with the application image in a new database. After the test suites and the container smoke test pass it builds the [validation pack](docs/operations.md#validation-pack-of-a-release) of the commit: each product requirement, the tests traced to it in `docs/traceability.toml` and their results, the test environment, the acceptance journeys' evidence, the release notes and checksums, kept as the artifact `validation-pack-<commit>`. It is evidence for a laboratory's own validation, not a validation of the system.

## Presentation website

The presentation is published at <https://openbga.github.io/qm-lims/>. Its source is the static pages in `website/`: the home page, which introduces OpenBGA QM LIMS and links to the repository, documentation and support, and the [roadmap](https://openbga.github.io/qm-lims/roadmap.html) (`website/roadmap.html`). Both use the application's shared Bootstrap assets and theme. The **Publish presentation** workflow builds it and deploys it to GitHub Pages whenever its sources change on `main`. Build and preview it locally:

```sh
python3 scripts/build_website.py
python3 -m http.server 8081 --bind 127.0.0.1 --directory build/website
```

Open <http://127.0.0.1:8081/>. The generated `build/website/` directory is a standalone static site and is ignored by Git.

## Deployment

`Dockerfile`, the CI workflow and `render.yaml` define a container deployment. The example Render Blueprint describes `fresh-coa-lims` (Docker, 1c-2g, Virginia) and `fresh-coa-lims-db` (PostgreSQL 17, 0.5c-1g, 5 GB). As the project's synthetic demonstration it deploys `develop` automatically once CI checks pass; for a controlled deployment turn automatic deployment off and adjust names, sizes and region for your own account. The database name and user stay `open_qual` because they identify stored data. It runs migrations in pre-deploy and checks `/health/`; `/ready/` also checks the database. `render.demo.yaml` is a second Blueprint for that demonstration only: a daily job that erases its database and seeds it again. A Blueprint is a definition, not evidence that any instance is deployed or validated.

Production requires a unique `SECRET_KEY`, correct hosts/trusted origins, HTTPS and controlled account setup. Never enable `DEBUG` on a public instance. Do not seed or reset data during normal deploy. Identity proofing, which roles must use two-factor sign-in (`MFA_REQUIRED_ROLES`), session policy, PIN and authenticator recovery, appropriate signature-component validation, backup schedules and storage, restore rehearsals, retention and intended-use validation remain operational work before regulated use. `backup_manifest` and `verify_restore` record what a backup holds and check a restored copy against it, writing a report to keep as evidence; `acceptance_journeys` runs the record journeys with a release in a new database and keeps their evidence ([operations](docs/operations.md)). HTTP signing requires typed username and PIN each time; controlled sessions expire after 15 minutes idle or 8 hours total by default. Two-factor sign-in with security keys, passkeys or an authenticator app, passkey sign-in without the password, and single sign-on through the organization's OpenID Connect provider are available; deployment-specific identity/component validation remains outstanding. Issued PDF bytes are stored with their immutable versions in PostgreSQL, as are raw-data files (including instrument export files) and rehearsal evidence files; Render's filesystem is ephemeral.

Each page footer links to the running version's source (AGPL-3.0 section 13). Set `SOURCE_CODE_URL` to your own repository when you deploy a modified version.

## Contributing

Issues and pull requests are welcome; pull requests target the `develop` branch and `main` holds the released state. Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup, the checks to run and the engineering rules reviewers enforce, and the [Code of Conduct](CODE_OF_CONDUCT.md). Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md), never in a public issue.

## Project and support

OpenBGA QM LIMS is an open-source project of [BGASoft](https://bgasoft.com), a laboratory software company, and part of [OpenBGA](https://github.com/openbga).

**Community use.** The software is free to use: there is no licence fee and no per-user or per-module pricing. The source is published under the AGPL-3.0-only licence, so anyone may use, study, change and share it under that licence. It is provided as is, and the project does not include a support commitment: issues and pull requests are welcome and are answered on a best-effort basis.

**Enterprise support.** BGASoft offers optional paid hosting, support, implementation and validation services for organizations that run this software; see [OpenBGA at BGASoft](https://bgasoft.com/openbga/). Are you looking for support? Contact [bgasoft.com](https://bgasoft.com). Details are available on the [open-source support page](https://bgasoft.com/services/open-source-support/). Please do not use GitHub issues for support requests of that kind.

## Licence and provenance

Copyright (C) 2026 BGASoft Inc. and OpenBGA contributors.

OpenBGA QM LIMS is free software under the GNU Affero General Public License, version 3 only (AGPL-3.0-only); see [LICENSE](LICENSE), [NOTICE](NOTICE) and [third-party notices](THIRD_PARTY_NOTICES.md). If you let users interact with a modified version over a network, offer them its source (section 13).

OpenBGA and the OpenBGA product names and logos are trademarks of BGASoft Inc. The licence does not grant permission to use them (AGPL-3.0 section 7(e)), except as needed to describe the origin of the software.

Derived from selected [OpenBGA Roots](https://github.com/openbga/roots) platform/design assets and patterns, source baseline `d04a916`, with fresh migrations and manufacturing-specific contracts; see [third-party notices](THIRD_PARTY_NOTICES.md). No reference repository credentials, runtime data or environmental rule presets are included. Retain original licence and dependency notices when distributing.

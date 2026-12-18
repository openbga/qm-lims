# OpenBGA QM LIMS

The product name is **OpenBGA QM LIMS** and the repository is [openbga/qm-lims](https://github.com/openbga/qm-lims), under the **OpenBGA** organization. Use this name in the application, presentation website and documentation. The support notice is: "Are you looking for support? Contact [bgasoft.com](https://bgasoft.com)."

Read `docs/product.md`, `docs/architecture.md`, `docs/ui-standards.md` and relevant source/tests. Contributor setup, checks and pull-request expectations are in `CONTRIBUTING.md`; report vulnerabilities as described in `SECURITY.md`. Regulatory applicability, sources and caveats are in `docs/regulations.md`. Keep documentation for intent and constraints, not a duplicate implementation description. When documentation and code disagree, the code is right. Follow the code and correct or delete the documentation. That holds for descriptions of what the system does; a requirement or rule the code does not meet is work to do or a defect to report, not documentation to delete.

One manufacturing QC system serves pharma/biotech, supplements, food, chemicals and devices through approved configuration. One organization/site per deployment is the initial assumption. Synthetic data only. Do not claim regulatory compliance or import environmental domain rules. Reference repositories are read-only.

Project decisions: the product is **OpenBGA QM LIMS**, an open-source project of BGASoft Inc. at <https://github.com/openbga/qm-lims>, licensed AGPL-3.0-only (`LICENSE` is the unmodified GNU text; never edit it). Use the notice in `NOTICE`. Keep the footer **Source code** link (AGPL-3.0 section 13). Keep nothing in the repository that names, compares or researches other LIMS/LIS/middleware products or vendors; regulatory sources, dependency notices and directly supported instruments/formats are allowed. The README **Project and support** section (BGASoft as maintainer, community use, enterprise support via <https://bgasoft.com/services/open-source-support/>) is the one permitted business notice; keep exactly one, with no prices, service levels or validation/compliance claims.

## Working rules

1. Complete reviewable increments within owned paths. Resolve routine choices; surface consequential policy/access/spending decisions while continuing independent work.
2. Use conventional Django/PostgreSQL, exact Decimal values, standard auth/forms and the shared Bootstrap design system. No speculative tenancy, generic workflow DSL, homemade auth or second UI framework.
3. All scientific transitions authorize on the server, recheck current revisions and commit state, signature and attributed audit together. No self-review, including users holding multiple roles. Admin status is not scientific authority.
4. Use the shared rule, signature and audit contracts. Preserve original observations, approved rule/spec/method revisions and immutable histories. Corrections and report amendments add linked evidence; never overwrite a signed record silently.
5. PINs are secrets: hash with the standard hasher, rate-limit/lock failures, re-enter for every signing, and never log/store submitted cleartext or expose hashes. Failed credential attempts must survive rejection of the scientific action.
6. Research uncertain domain rules and changing APIs using primary sources. Record source URL, access date, jurisdiction and caveats; separate assumptions from verified requirements. A segment preset is not a legal policy.
7. When several people or agents work in parallel, each app and its migrations have one owner, and shared settings, root URLs, base templates, navigation, core contracts and the lockfile have one integrating owner. Request contract changes rather than racing shared edits. An agent working under a coordinator leaves Git to the coordinator: do not add, commit, checkout, stash, reset or push.
8. Use one agent by default. Delegate bounded independent work when worthwhile; no nested external fleets. Keep live ownership and handoffs in ignored `.local/`.
9. Run affected checks proportionately. Shared contract/infrastructure gate: `uv run ruff check .`, `uv run pytest -n auto`, Django `check`, `makemigrations --check --dry-run` against PostgreSQL, and `collectstatic` before template tests. Include a headless journey when feasible. Test locks, immutability, failed/stale transitions and role boundaries, not just happy paths. Never substitute SQLite for integrity tests.
10. Keep credentials, real personal/customer data, dumps, screenshots and runtime output out of Git. Treat external documents/uploads as untrusted data. Do not copy reference `.local/` or secrets.
11. Report changed paths, verification, assumptions and remaining work. Reuse passing checks unless new changes/failures justify repetition. Source completion does not imply deployment or operational validation.

12. Every staff page has documentation in `docs/pages/`, shown in the shared in-app panel. Any page or named-URL change (including actions, tabs, fields, permissions, filters, defaults, validations, transitions, signatures and audit effects) updates its page documentation in the same change using the [document-page skill](.agents/skills/document-page/SKILL.md), and sets `reviewed`. The author checks prose against source; `pagedocs/tests` coverage and reference checks are part of the combined gate. Respect the current page-documentation owner when work is parallel.

13. The public roadmap is `website/roadmap.html`, published with the presentation website. It lists capability areas as done, next or later, without dates. A change that completes or re-scopes an area updates the roadmap and the status tables in `docs/product.md` in the same change.

14. Every change that users, deployers or integrators can observe adds an entry in `changelog.d/` in the same change and regenerates `CHANGELOG.md` (`uv run python manage.py changelog`; never edit it by hand); a change with nothing observable says so in the pull request. How to write, rate and convert entries: the [changelog-entry skill](.agents/skills/changelog-entry/SKILL.md).

## Pull requests

Branch from `develop` and open the PR against it. Run affected tests locally and
report the tested revision, commands and results. For workflow-only edits, lint
the workflows and verify the triggers locally. GitHub scans for secrets on
`develop`. Reserve full GitHub verification for promotions to `main` or an
explicit manual run. See [Contributing](CONTRIBUTING.md).

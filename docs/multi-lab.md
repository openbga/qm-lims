# Access across sites and laboratories

One organization owns the installation and operates every site. A site groups laboratories. A client is an organization-wide code and name, not an identity that signs in. A client link records who the work is for. It grants no access and selects neither a specification nor a certificate recipient.

## Decision and evidence

Research reviewed 2026-12-19. The design combines the person's active account, an explicit relationship to the requested lab, a role there and the existing action, qualification and independence checks. This follows the distinction between subject, resource, action and context in [NIST SP 800-162](https://csrc.nist.gov/pubs/sp/800/162/upd2/final) and the [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) on denying by default and checking every request. These are design references.

For US FDA electronic records in scope, [21 CFR 11.10(d), (e) and (g)](https://www.ecfr.gov/current/title-21/chapter-I/subchapter-A/part-11/subpart-B/section-11.10) address access, audit trails and authority checks for closed systems. Applicability depends on intended use and the underlying record requirements. See the [regulatory matrix](regulations.md). The regulation does not prescribe this database design or role policy. The operator must assess and validate its use.

| Option | Consequence in this application |
|---|---|
| Database per lab | [Django 5.2](https://docs.djangoproject.com/en/5.2/topics/db/multi-db/#cross-database-relations) cannot enforce relations across databases. Shared signers and clients would need replication or another coordination mechanism. |
| Shared scientific tables | Every identity, historical relation, trigger and uniqueness rule would need to account for the lab. [PostgreSQL row security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html) excludes referential integrity checks. A table owner normally bypasses policies too. |
| Separate scientific schemas, one database | Keeps existing foreign keys, uniqueness, triggers and local transactions. Costs one migration sequence per lab. The database owner is trusted across labs. This design cannot isolate mutually untrusted organizations. |

## Boundaries to preserve

- The original lab retains its schema, URLs and role memberships. Account administration happens there. Admin has no implicit access to additional labs. To review an additional lab’s audit history, assign Auditor there. Never grant a person another role solely to enable sign-in.
- Each additional lab has a stable URL prefix and independent scientific records. A form keeps its lab when another tab opens. An unassigned lab and an unknown lab give the same refusal to a signed-in user. Only the user’s roles in that lab count, including for picking a qualified person. Enforced second-factor enrollment considers roles across labs.
- Keep request routing, database scope and URL generation together. Restore the connection even on exceptions. [Django can reuse connections](https://docs.djangoproject.com/en/5.2/ref/databases/#persistent-connections) and [streamed content can run after a view returns](https://docs.djangoproject.com/en/5.2/topics/db/transactions/#per-request-transactions-and-streaming-responses). Never retain a scientific object, queryset or record URL across workspaces.
- Use a direct PostgreSQL connection or session pooling. [PgBouncer's feature matrix](https://www.pgbouncer.org/features.html) explains why transaction pooling cannot preserve session settings. [Django's server-side cursors](https://docs.djangoproject.com/en/5.2/ref/databases/#transaction-pooling-and-server-side-cursors) used by CSV exports also need the same session.
- Additional labs have no runtime fallback to the original scientific records. [PostgreSQL resolves unqualified names through the search path](https://www.postgresql.org/docs/17/ddl-schemas.html#DDL-SCHEMAS-PATH). Restrict schema creation and alteration to trusted operators. Directory views expose shared relations. [PostgreSQL 17 view rules](https://www.postgresql.org/docs/17/sql-createview.html#SQL-CREATEVIEW-UPDATABLE-VIEWS) allow writes through a simple view, so limit runtime permissions on the shared views as well as the underlying tables. The local group view selects only explicit grants for that lab. A new app is lab-local unless explicitly placed in the shared directory.
- Run [upgrades and recovery](operations.md#multiple-sites-and-laboratories) as one organization. Test changes to shared tables against existing directory views. A rename, type change or column removal may require a staged view migration. Do not reuse site or lab codes or schema identifiers.

# Exchange lot receipts and signed QC decisions by local file

Use these commands for one lot at a time on the application host. A file can record the receipt of
material that has arrived. Wait for receipt and examination before importing a production order.
The commands do not connect to another system, sign a decision, issue a certificate or authorize
a shipment.

Restrict shell access to trusted operators and keep the files in a private local directory. Give
your own active username and a reason of up to 2,000 characters. The commands check the account
and role. The host controls who can run them and must identify the operator. A username argument
alone cannot authenticate someone. Keep credentials out of the files and command arguments.

## Receive a lot

An analyst checks the document and the physical receipt, then runs the import.

```sh
uv run python manage.py import_erp_lot --operator synthetic_receiver \
    --input receipt.json --reason "Checked the synthetic batch and container"
```

Use one regular UTF-8 JSON file up to 64 KiB. The following example needs the matching material
and approved rule version in the laboratory. Include every key exactly once. Additional fields,
including instructions to approve a lot, are refused. Use printable single-line text without
leading or trailing spaces. Identifiers are case sensitive.

```json
{
  "schema": "oq.erp-lot/1",
  "origin": {
    "system": "SYN-ERP",
    "kind": "production_order",
    "document": "SYN-ORDER-001",
    "line": "01"
  },
  "source_revision": "A",
  "lot_number": "SYN-ERP-001",
  "material_code": "synthetic-powder",
  "rule_code": "synthetic-integrated",
  "rule_version": 1,
  "receipt": {
    "source": "on_site",
    "supplier": null,
    "supplier_lot": "",
    "manufacturer": "",
    "manufacturer_location": "",
    "manufacturer_lot": "",
    "shipment_ref": "SYN-BATCH-123",
    "received_on": "2026-01-15",
    "quantity": "10.2400",
    "quantity_unit": "kg",
    "containers": 1,
    "container_description": "Synthetic sealed drum",
    "condition": "acceptable",
    "condition_notes": ""
  }
}
```

| Fields | What to supply |
|---|---|
| `origin` and `source_revision` | The system, kind, document number and line together identify a single receipt. Use 1 to 120 characters of text per field, including the source revision. Keep leading zeros in identifiers. |
| `lot_number`, `material_code` | A new lot number of up to 80 characters and the exact registered material code. Its name must unambiguously identify that material when assigning requirements. |
| `rule_code`, `rule_version` | The lot's own approved rule set and the positive integer version in force at import. Additional rule sets are determined when assigning requirements. |
| `production_order` | Use `on_site` with `supplier` set to `null` and empty supplier lot and manufacturer fields, as above. Give the batch record or order number in `shipment_ref`. |
| `goods_receipt` | Change `origin.kind` to `goods_receipt` and `receipt.source` to `supplier`. Set `receipt.supplier` to the registered supplier code and give the delivery reference in `shipment_ref`. Use empty strings for unknown lot numbers and manufacturer details. A location or manufacturer lot requires a manufacturer name. Registration alone does not qualify a supplier. |
| `received_on`, `quantity`, `quantity_unit` | The actual receipt date in YYYY-MM-DD, no later than the laboratory's current day. Supply a positive decimal string with up to ten whole and four fractional digits, and `mg`, `g`, `kg`, `mL`, `L` or `units`. |
| `containers`, `container_description`, `condition`, `condition_notes` | Give a positive integer count, a description and the examination outcome. Choose `acceptable` or `discrepancy`. Describe any discrepancy in the notes and follow the laboratory's hold procedure. Recording a discrepancy places no automatic hold. |

Delivery or batch references allow up to 120 characters, supplier and manufacturer lot numbers
up to 80 each, manufacturer names and locations and container descriptions up to 160 each, and
examination notes up to 2,000. Enter container counts and rule versions as integers from 1 to
2,147,483,647.

Check the new lot in **Lots**. It starts in quarantine with the usual receipt history. Assign
requirements, sample, test, review and sign through the normal workflow. The import records
`erp.lot_imported` in the same transaction as the receipt. It keeps the origin, source revision,
material and rule identifiers, original receipt ID, file size and SHA-256 checksum. Retain the
original file under the site's records procedure.

An exact repeat, a revised file for the same line or an existing lot number is refused. Check the
lot before retrying. Correct an error on the quarantined lot with **Correct receipt details**.
Keep the same line and lot identity when reconciling duplicates with the source.

## Export a decision

A quality user can prepare a file after an independent quality signer releases or rejects the lot.

```sh
uv run python manage.py export_erp_decision --operator synthetic_approver \
    --lot SYN-ERP-001 --output decision.json --reason "Return the synthetic QC decision"
```

The command checks the signature, its audit event and the signed lot revision. A release needs
the verified requirements and the evidence used for reporting. Holds, unresolved storage
excursions and restrictions on the lot's use can stop a release export. A rejection can precede
testing and must agree with the signed receipt. Quarantine, cancelled receipts and lots without
receipt details cannot be exported. For an imported lot, export also stops if a correction
changed the source or supplier or the decision concerns a different material. Reconcile those
records with the source system.

| Fields in `oq.erp-decision/1` | Meaning |
|---|---|
| `lot_id`, `lot_number`, `lot_revision`, `material`, `rule_code`, `rule_version` | Local identity, signed revision, material as received and the lot's own rule set at decision. |
| `receipt_id`, `shipment_ref` | The applicable receipt and its delivery or batch reference, including any linked correction. |
| `import` | The original `origin`, `source_revision`, `material_code`, `receipt_id` and input file `sha256`. A lot received without an import has `null` here. |
| `decision`, `signature` | `released` (meaning `approved`) or `rejected` (meaning `rejected`). The signature gives its local `id`, `signer_id`, `signed_at` with time zone, `meaning`, `content_hash` of the signed lot snapshot and `audit_event` ID. |

Use a new name in a private directory on a filesystem that supports hard links. The command
records `erp.decision_prepared` with the output size and SHA-256 checksum before publishing the
complete file. It never replaces a file. If publication fails there can still be a preparation
event. Check the destination and retry with a new name. Each preparation gets its own audit event.

Compare the file checksum with the command output or audit record. The signature fields refer to
the signed record held by the laboratory. The JSON file carries no independently verifiable digital
signature. The decision reflects the checks at preparation time. Confirm current holds and dates
before acting. Each site controls partner mapping, secure transfer, duplicate handling, confirmation
of delivery and communication of later changes.

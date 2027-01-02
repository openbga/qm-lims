---
date: 2027-01-02
type: added
impact: medium
title: A connected AI assistant can read the remarks of a certificate of analysis
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Certificates** look-up also returns the **Remarks** printed on the newest version of a certificate, as the page of the certificate shows them. The remarks of earlier versions are not returned. If the class is already on in your laboratory, the remarks are returned from the next call without a new signature. Remarks can name a customer, an order or people, even while **Suppliers and recipients** is off, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the class `written_text` on, `find_certificate` adds `remarks` to the structured result, null when the newest version has none or no version is issued. The output schema in `tools/list` always declares it as an optional property. No migration.

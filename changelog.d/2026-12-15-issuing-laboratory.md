---
date: 2026-12-15
pr: 219
type: added
impact: high
title: Name the issuing laboratory and manufacturer on certificates
area: Certificates
link: reporting:issuer
---
Before issuing or amending a certificate, open **Issuing laboratory** under **Certificates** and have a second quality person approve the laboratory’s name, address and telephone number. New certificates and printed lot records show these details and the available manufacturer and batch information. Earlier certificates keep their original files.

## Technical notes

Apply reporting migration 0007. The existing `oq.certificate-data/1` format adds `issuing_laboratory` and lot provenance fields.

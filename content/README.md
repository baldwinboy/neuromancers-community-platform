---
title: Content source files
---

# Content source files

These files are the temporary source of truth for seeded page copy until the seed
rewrite consumes them. Front matter is YAML. The body is Markdown.

Front matter keys:

- `slug` — page slug
- `title` — page title
- `page_type` — Wagtail page class or content kind
- `audience` — audience keys; empty means public
- `source` — `provided`, `backups/manual/neuromancers-db-20261119-163646.dump`, or `extracted`
- `footer_group` — footer section for link placement

Markdown conversion rules:

- Headings become block headers.
- Paragraphs become text blocks.
- Links become dynamic or static links according to `link_destination()`.
- Lists become list blocks where available.
- Block-level layout, columns, design and audience gating remain in seed code.
- Copy and links are preserved exactly; layout is not inferred from Markdown.

Content files:

- `home.md` — extracted from the backup dump
- `join-the-network.md` — extracted from the backup dump
- `contact-us.md` — provided copy
- `privacy-policy.md` — provided copy
- `peer-application.md` — application form copy and field definitions
- `peer-application-pending.md` — pending status copy
- `peer-application-additional-information-needed.md` — additional information copy
- `peer-application-rejected.md` — rejected status copy
- `peer-application-received.md` — post-submission copy
- `terms.md` — provided copy
- `safeguarding.md` — provided copy

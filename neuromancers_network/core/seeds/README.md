# Seed content files

Page copy lives beside its loader under `neuromancers_network/core/seeds/`.
Loaders read committed files only; no backup dump is read at runtime.

## Page content files

- `home/content.md` — home page copy, extracted from the backup dump.
- `contact/content.md` — contact page intro and form field definitions.
- `legal/privacy-policy.md`, `legal/safeguarding.md`, `legal/terms.md` — public legal copy.
- `legal/care-provider-agreement.md` — retained for the peer follow-up; not seeded yet.
- `join_the_network/content.yaml` — join-the-network page copy.
- `cart/content.yaml` — cart page copy, feed placement and currency-gated Pay All action.
- `peer_application/content.yaml` — application and status copy and fields.
- `email/content.yaml` and `help/content.yaml` — email and help content.

## Front matter

Markdown content files use YAML front matter. Keys are:

- `slug` — page slug.
- `title` — page title.
- `page_type` — Wagtail page class or content kind.
- `audience` — audience keys; empty means public.
- `footer_group` — footer grouping metadata.
- `source` — `provided`, a backup dump path, or `extracted`.
- `fields` — optional form field definitions for form pages.

## Markdown rules

`core.seeds.markdown` converts the body deterministically:

- headings become header blocks,
- paragraphs become rich-text blocks,
- a paragraph containing only one Markdown link becomes a button block,
- lists and pipe tables become rich-text HTML,
- horizontal rules become `<hr>`,
- inline formatting and links use `render_inline_markup()`,
- `page:<slug>` links resolve to seeded Wagtail pages,
- only `http`, `https`, `mailto`, `tel`, root-relative, fragment and `page:` links are allowed.

Block-level layout, columns, cards and design remain in Python seed code. They are not
inferred from the content file.

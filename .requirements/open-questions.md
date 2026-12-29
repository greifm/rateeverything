# Open Questions — RateEverything

_Version 0.4 · 2026-12-29. OQ-BANDS and OQ-OVERALL are largely resolved and
folded into [README.md](README.md); the versioning part of OQ-SYSTEMS is
recorded there. Proposed defaults are suggestions for speed, not agreed
requirements._

## Blocking — needed before the data model is fixed

**OQ-PRIMARY — Who sets the primary category?**
A subject has zero or one primary category and "a user sets it and can change
it". May any logged-in user set or clear the subject's primary category, or only
the category owner or superuser? Is the flag global for the subject (same for
all users) or selectable per user? Is the displayed overall the cross-user
aggregate of normalised primary scores?

*Proposed default:* any logged-in user may set or clear the single global
primary category for a subject; the superuser can override; the overall is the
mean of normalised scores across users; all changes are in history.

**OQ-VERSIONING — Version bump rules and freezing.**
Are major/minor bumps automatic or chosen by the owner? How is "over 15
characters" measured — changed characters, edit distance, or the new text's
length? Does every range change force a major bump, and can a typo fix over 15
characters remain minor? Who may freeze a version, and at what scope: a single
rating, a user's ratings for an item/category, or the system globally? Confirm
the default is the latest version.

*Proposed default:* automatic bumps — any range change or description edit
with more than 15 changed characters is major, otherwise minor; the rating
author may pin one rating to a chosen version at creation or edit; unpinned
ratings show the latest version.

**OQ-CADENCE — Rating shape and cadence.**
Is a rating one score per (user, item, category), with the primary category's
score displayed as the overall, or one submission covering several categories?
May a user rate only some categories? Is there one current score per user,
item, and category (edited over time with history), or can a user submit
multiple ratings?

*Proposed default:* one current score per user, item, and category; any subset
of categories may be rated; edits create history revisions.

**OQ-SYSTEMS — Shared systems: deletion, fallback, and default scope.**
Can an owner soft-delete a shared system that others have used, and what
happens to ratings using it? If the current user has no system for an
(item, category), may they choose any shared system, or must they create one?
Is "last used" scoped per user, item, and category?

*Proposed default:* a used system can be soft-deleted and becomes unavailable
for new ratings while existing ratings retain their scores and last-used
version; users may choose any shared system when they have none of their own;
last-used default is per user, item, and category.

**OQ-EXTERNAL — External-database integration scope.**
Does the first release only store the non-visible external reference, or must
it search, fetch, or validate against the external database? Is the reference
a URL, an external ID, or both; is it required; and is it hidden from the UI
only or also from any API? Which public databases should movies and cafes use,
who configures them, and are any item fields imported or displayed? Are
free-text reviews/comments in scope?

*Proposed default:* store a required external URL/ID per item, link out from the
item page but never display it inline; no search/import in the first release;
the superuser configures one database per subject; ratings only, no reviews.

**OQ-NAMES — Unique names and external links.**
Are item names unique per subject or across all subjects, and case-insensitively
after trimming? Can owners rename items, with the change retained in history?
Can two items point to the same external record, and must the external reference
be unique? Do users create a new item with a qualified name, or edit the name
of an existing item?

*Proposed default:* names unique per subject, case-insensitively after
trimming; owners may rename; one item per external record; the external
reference is unique; adding "Jaws 1993 Japanese" creates a new item.

**OQ-STATE — User state and cafe ordering.**
Does the private user state (and showing cafes in the user's state first) stay
in scope now that cafes no longer collect a structured suburb/state? If so,
where does a cafe's state come from — the external record? If not, should the
user state field also be dropped?

*Proposed default:* defer state-based ordering with the suburb work; keep the
optional private user state field for later use, but do not use it for ordering
yet.

**OQ-HISTORY — Soft-deleted content in public history.**
Soft-deleted records are hidden from the public and only the superuser can
restore them. Should their public history entries also disappear, or should
the history show a deletion event while hiding the content? What about ratings
belonging to a soft-deleted item or category? Does a user's public history hide
their deleted contributions?

*Proposed default:* soft-deleted records and their revision entries disappear
from all public views; the internal history is retained for superuser restore;
deletion is marked in an audit trail visible only to the superuser.

## Non-blocking — settle during design

**OQ-DELIVERY.**
Web-only first or an API for a future mobile client? Expected traffic and data
volume, hosting environment, browser/accessibility requirements, and target
date for the first release?

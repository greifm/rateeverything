# Open Questions — RateEverything

_Version 0.3 · 2026-12-29. Previous numbered questions are resolved or replaced
by the stable `OQ-*` IDs below. Proposed defaults are suggestions for speed,
not agreed requirements._

## Blocking — needed before the data model is fixed

**OQ-BANDS — Range boundaries and maxima.**
With max 6 and ranges 0–1, 1–4, 4–6, which range contains exactly 1.00, 4.00,
or 6.00? If a range means strictly greater than the lower value and strictly
less than the upper value, boundary values are uncovered, which conflicts with
"no gaps". Do you want lower-inclusive, upper-exclusive ranges (with the last
range including max), or another rule? What maxima are valid: any positive
integer, any positive decimal with at most two decimal places, or a bounded
range?

*Proposed default:* any positive value up to 1×10⁹ with at most two decimal
places; ranges are `[low, high)` except the last, which includes max.

**OQ-OVERALL — Primary category and weight summaries.**
Can more than one category per subject be primary, who may set or change the
flag, and must a primary category exist before rating starts? Does the summary
of all categories include the primary category and its weight? Are weights a
shared property of the category (editable by its owner or the superuser), and
is the weighted score `Σ(weight × (score ÷ max)) ÷ Σ(weight)`? Is an item's
displayed overall aggregate the primary category's aggregate (score ÷ max)?

*Proposed default:* exactly one primary category per subject, set by the
superuser; the weighted summary includes every category, including the primary;
weights belong to shared categories; the displayed overall is the primary
category's cross-user aggregate.

**OQ-CADENCE — Rating shape and cadence.**
Is a rating one score per (user, item, category), with the primary category's
score shown as the overall, or one submission containing an overall plus
category scores? May a user rate only some categories? Is there one current
score per user, item, and category (edited over time, with history retaining
versions), or can a user submit multiple ratings for the same item/category?

*Proposed default:* one current score per user, item, and category; the primary
category's score is the overall; category scores are optional; edits create
history revisions.

**OQ-SYSTEMS — Shared systems: edits, deletion, and fallback.**
Can an owner soft-delete a shared system that others have used; if so, what
happens to ratings using it? When ranges and descriptions are edited, do
existing ratings display the new descriptions (old versions visible only in
history), or remain pinned to the version used? If the current user has no
system for a given (item, category), may they choose any shared system, or must
they create one? Is "last used" scoped per user, item, and category?

*Proposed default:* a used system can be soft-deleted and becomes unavailable
for new ratings while existing ratings keep their scores and last state; edits
apply to current display and history retains old versions; users can choose any
shared system when they have none of their own; last-used default is per user,
item, and category.

**OQ-EXTERNAL — External-database integration scope.**
Does the first release only store the non-visible external reference, or must
it search, fetch, or validate against the external database? Is the reference
a URL, an external ID, or both; is it required; and is it hidden from the UI
only or also from any API? Which public databases should movies and cafes use,
who configures them, and are any item fields imported or displayed? Are
free-text reviews/comments in scope?

*Proposed default:* store a required external URL/ID per item, open it for the
user from the item page but never display it inline; no search/import in the
first release; the superuser configures one database per subject; ratings only,
no reviews.

**OQ-NAMES — Unique names and external links.**
Are item names unique per subject or across all subjects, and case-insensitively
after trimming? Can owners rename items, with the change retained in history?
Can two items point to the same external record, and must the external reference
be unique? Can any user add qualifiers to an existing item's name, or do they
create a new item with the qualified name?

*Proposed default:* names unique per subject, case-insensitively after
trimming; owners may rename; one item per external record; the external
reference is unique; a user adding "Jaws 1993 Japanese" creates a new item.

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
deletion is marked in the audit trail visible only to the superuser.

## Non-blocking — settle during design

**OQ-DELIVERY.**
Web-only first or an API for a future mobile client? Expected traffic and data
volume, hosting environment, browser/accessibility requirements, and target
date for the first release?

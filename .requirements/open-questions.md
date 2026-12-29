# Open Questions — RateEverything

_Version 0.2 · 2026-12-29. Q1–Q6 from v0.1 are resolved and folded into
[README.md](README.md). Proposed defaults are suggestions for speed, not agreed
requirements._

## Blocking — needed before the data model is fixed

**Q7. Overall rating and summaries.**
Is the overall score entered directly by the rater, derived from category
scores, or both? Which rating system applies to the overall score? Is an overall
score required, and may a rating contain categories without one? Are category
scores equally weighted when summarised? Should the item summary average
normalised overall ratings, normalised category ratings, or both, and how is it
displayed?

**Q8. Scales and bands.**
Are 100, 10, 5, and 3 still the only allowed maxima? Must band ranges cover the
whole 0..N scale without gaps? How are boundaries treated — does a band "1–6"
include 6, and where does the next band start? May boundaries have two decimal
places? "Description-only" was described as "just a range of 1–n", but ratings
start at 0.00: does it mean one description covering 0..N, or something else?

*Proposed default:* maxima {3, 5, 10, 100}; bands cover 0..N without gaps;
ranges are `[lower, upper)` except the last, which includes N; boundaries use
at most two decimal places; description-only means one description covering
0..N.

**Q9. Shared rating systems: defaults, use, and editing.**
When rating, if the current user has systems for that (subject, category),
which one is preselected? If they have none, may they use any shared system or
must they create one? Can a user have several systems for the same pair and
pick a different default? May a system be linked to many categories/subjects?
If an owner edits or soft-deletes a system (or category) that others have used,
do existing ratings keep the system version they were made with?

*Proposed default:* systems are global definitions linked to many
(subject, category) pairs; the user's most recently created system is
preselected; otherwise any shared system is selectable; ratings pin the system
version used; edits to shared systems do not retroactively change old ratings.

**Q10. Cafe location and country data.**
Where is a cafe's state recorded now that the private state is a user property —
on the cafe, derived from its suburb, or not stored? Is a cafe's location
public? How are country, state, and suburb entered for cafes outside Australia,
and are state/suburb lists fixed or free text? If the user has no state, how are
cafes ordered?

*Proposed default:* a cafe stores public country/state/suburb (not personal
data); Australia uses fixed state and suburb lists; other countries use a
country picker with free-text state/suburb; ordering is same-state first, then
name; no user state means name order.

**Q11. Soft delete, history visibility, and privacy.**
Does `is_deleted` cover application models only, or also Django's built-in
User/auth models? Are soft-deleted records excluded from listings and averages
but still visible (with their data) in public history, or is only the deletion
event visible? Can owners restore content? Does "history of all changes" include
private profile data such as state and country?

*Proposed default:* application models only; soft-deleted records disappear
from listings and averages but remain in public history with a deleted marker
and original values; owners can restore; history excludes private profile
fields.

## Non-blocking — settle during design

**Q12. Item fields, duplicates, and reviews.**
What identifies a movie or cafe beyond name (for example release year or
address)? Who corrects duplicates? Are free-text reviews/comments included, or
ratings only?

**Q13. Delivery constraints.**
Web-only first or an API for a future mobile client? Expected traffic and data
volume, hosting environment, browser/accessibility requirements, and target
date for the first release?

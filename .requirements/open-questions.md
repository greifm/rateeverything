# Open Questions — RateEverything

Questions are ordered by impact. A "Proposed default" is a suggested answer for
speed; it is not agreed until the client confirms it.

## Blocking — need answers before the data model and permissions are fixed

**Q1. Who owns categories and rating systems?**
Are categories and rating systems defined per item (the item's creator defines
them and everyone rates with that system), per user (each user reuses their own
across items), or per rating (every rater defines their own)? Can other users
add categories to an existing item? Can someone else's system be used or
edited?

**Q2. What is the overall rating, and how are multiple ratings shown?**
Is the overall score entered separately from category scores, or calculated
from them? When several users rate one item with different systems or scales,
should the item show every user's rating, a combined score, or both? If
combined, how should 3/5/10/100 scales be reconciled?

*Proposed default:* overall is entered separately; show each user's overall
and category scores, with no aggregate until a combination rule is agreed.

**Q3. How do rating systems map to scores?**
Is a scale (100/10/5/3) chosen per rating system, per category, or per rating,
and does the overall score use the same system? Does "out of N" include 0 and
N? Must ranges be contiguous, non-overlapping, and cover the whole scale? Does
a description-only system have one description for the whole scale? Can
different categories use different systems?

*Proposed default:* scale chosen per rating system; 0 ≤ score ≤ N inclusive;
range systems cover the full scale without overlaps; description-only has one
description; at most two decimal places.

**Q4. Accounts and permissions.**
Can anonymous visitors read everything? Which actions require an account
(adding items, creating categories/systems, rating)? What registration method
is required? Can users edit or remove their own content? Are admin roles
needed?

*Proposed default:* public read; username/password accounts; logged-in users
create items, categories, and systems, and rate; creators can edit their own
content; staff can moderate; history is never self-deleted.

**Q5. State and suburb rules.**
Is the private state a property of the cafe, the user, or the session? Is the
state list Australian states and territories? Are suburbs a controlled list
or free text? Can a user add a cafe outside their own state?

*Proposed default:* Australian states/territories; suburb chosen from a fixed
list filtered by state; state stored on the cafe and never shown publicly;
users may add cafes in any state.

**Q6. What counts as history?**
Which entities need public history: ratings only, or also items, categories,
and rating systems? Are edits and deletions in scope? Is history viewable per
item, per user, or both? Is each revision timestamped and attributed to a
username? Can history ever be deleted?

*Proposed default:* every rating revision is retained with timestamp, username,
and values, publicly visible per item and per user; edits create a new
revision; no hard deletion.

## Non-blocking — can be settled during design

**Q7. Item fields, duplicates, and reviews.**
What identifies a movie or cafe beyond name (e.g. release year, address)? Who
corrects duplicates? Are free-text reviews/comments included, or ratings only?

**Q8. Moderation and good-faith behaviour.**
What should "good faith" mean operationally: reporting/flagging, admin edits,
soft deletion/restoration, user bans? If content is removed, what remains in
public history?

**Q9. Delivery constraints.**
Web-only first or an API for a future mobile client? Expected traffic and data
volume, hosting environment, browser/accessibility requirements, and a target
date for the first release?

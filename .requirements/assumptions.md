# Build Assumptions — RateEverything

Adopted 2026-12-29 after the client asked for no further questions. These
resolve the remaining ambiguities for the first release.

## Subjects and external databases

- Seed subjects **Movie** and **Cafe** with search providers **TMDB**
  (`https://www.themoviedb.org/`) and **OpenStreetMap Nominatim**
  (`https://www.openstreetmap.org/`). The superuser may change subjects or add
  new subjects with a provider in admin. IMDb is deliberately not used: its
  Conditions of Use prohibit robots/scraping without written consent and its
  data is sold through AWS Data Exchange rather than offered as a free API.
- Movie search uses the TMDB API with a `TMDB_API_KEY`; the app shows the
  required "uses TMDB and the TMDB APIs but is not endorsed, certified, or
  otherwise approved by TMDB" notice. Cafe search uses Nominatim with an
  identifying `NOMINATIM_USER_AGENT`, a 1-second throttle, and ODbL attribution.
- Only the superuser creates subjects. Users add items by searching the
  subject's provider and selecting a result, optionally editing the name.
- An item stores a hidden external reference URL and a provider id. Neither is
  rendered on public pages. Results are not cached (Nominatim forbids it), and
  the reference may be reused by multiple items.
- Item names are unique per subject after trimming and case-folding. Renaming
  is allowed for the item owner and is recorded in history. A qualifier creates
  a new item. The external reference is not editable from the item edit page.

## Categories and rating systems

- Category names are not required to be unique. Copies keep the source name
  and weight and are owned by the copier.
- Rating systems are global and reusable; any active system can be selected
  for any item/category. If the user has no last-used system, their most
  recently used system on any item is preferred, then their newest system,
  then the oldest shared system.
- System names are not required to be unique. The owner may rename a system;
  renaming does not create a new version. Maxima are immutable. Version
  comparison uses normalised, stripped description text and Levenshtein
  distance measured in characters over the changed ranges' descriptions.
- Copying a system copies every version and its bands, preserving version
  numbers. Only the copy's owner can edit the copy.
- Users keep a personal accepted-category list per subject. Creating or copying
  a category automatically accepts it for that user. Subject pages list the
  current user's categories first, then other users' categories, and offer
  add/remove controls. Item pages show only accepted categories to signed-in
  users; anonymous visitors see all active categories. Removing an accepted
  category also clears it as primary if it was selected.
- Soft-deleting a category leaves its ratings stored but hidden from public
  views and summaries until restored. Only rating systems trigger automatic
  per-user copies.
- Automatic copies on system deletion are made for every user with active
  ratings on the system, including the owner. The owner's copy carries no
  self-attribution; other users' copies display the original owner.

## Ratings and primary categories

- There is one active rating per user, item, and category. Editing keeps the
  same record and records history. Soft-deleting a rating allows a later new
  rating for the same triple.
- A user's primary-category choice applies to a subject, not an individual
  item. Only the user changes their own choice. Clearing is allowed.
- Per-user overall: primary-category score if selected and rated, otherwise
  the weighted summary (excluding the primary category if one is selected).
  Cross-user overall: arithmetic mean of users' normalised overalls.
- Displays use percentages to two decimal places for normalised values; raw
  scores show as score / max with two decimal places.

## Item ordering

- Item lists are ordered by the most recent interaction on each item: item
  creation, item edits, or an active rating being created/edited (by any user).
  Ties are broken by descending item id. Soft-deleted ratings/categories and
  soft-deleted items do not contribute.

## Location, history, and delivery

- User country uses a country choice field; state is optional free text. Both
  are private and editable on a profile page. No location is inferred, and
  there is no cafe state ordering.
- Public history covers items, categories, rating systems, ratings, and
  primary-category choices. Delete/restore events are administrative and not
  public. User profile changes are not public history.
- Soft deletion is represented by `is_deleted` on every app model; built-in
  Django auth/admin models keep their native deletion. Restores happen in the
  Django admin as the superuser.
- Content records (items, categories, systems, versions, bands, ratings, and
  primary selections) are read-only in the Django admin, with a restore action
  for soft-deleted rows. Content changes go through the public app's audited
  services so history and versioning cannot be bypassed. Subjects and private
  user profiles remain admin-editable; the superuser adds future subjects there.
- Django's built-in admin is the only reporting/moderation surface; there are
  no report/flag tools. Reviews/comments and notifications are not built.
- The first release is web-only. No API or mobile client.
- RateEverything is a non-commercial project licensed under GPL-3.0-or-later.
  Third-party data and services keep their own terms; in particular, TMDB use
  remains non-commercial unless a commercial agreement is in place, and
  OpenStreetMap search results retain their ODbL attribution.

# Build Assumptions — RateEverything

Adopted 2026-12-29 after the client asked for no further questions. These
resolve the remaining ambiguities for the first release.

## Subjects and external databases

- Seed subjects **Movie** and **Cafe** with external databases **IMDb**
  (`https://www.imdb.com/`) and **OpenStreetMap**
  (`https://www.openstreetmap.org/`). The superuser may change these in admin.
- Only the superuser creates subjects. Users add items.
- An item's external reference is a required URL. It is stored for future
  integration, is not rendered on public pages, and is not checked against the
  external database. The reference may be reused by multiple items.
- Item names are unique per subject after trimming and case-folding. Renaming
  is allowed for the item owner and is recorded in history. A qualifier creates
  a new item.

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

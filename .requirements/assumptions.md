# Build Assumptions — RateEverything

Adopted 2026-12-29 after the client asked for no further questions. These
resolve the remaining ambiguities for the first release.

## Subjects and external databases

- Seed subjects **Movie** and **Cafe** with search providers **TMDB**
  (`https://www.themoviedb.org/`) and **OpenStreetMap Nominatim**
  (`https://www.openstreetmap.org/`). The superuser may change subjects or add
  new subjects with a registered provider in admin. IMDb is deliberately not
  used: its Conditions of Use prohibit robots/scraping without written consent
  and its data is sold through AWS Data Exchange rather than offered as a free
  API.
- Providers are declarative records in `ratings/providers.py`: each declares
  its search endpoint and parser, extra search fields, client-facing labels,
  allowed image hosts, canonical URL and provider-id patterns, throttle scope,
  attribution/homepage, subject type, and whether it supports incomplete
  items. Search forms, image URL validation and CSP image sources, footer
  attribution, admin provider choices, and incomplete-item fallback read these
  declarations. A new subject is a provider spec plus a seeded subject (with a
  provider config setting if required), not new branches in views/templates.
- Movie search uses the TMDB API with a `TMDB_API_KEY`; the app shows the
  required "uses TMDB and the TMDB APIs but is not endorsed, certified, or
  otherwise approved by TMDB" notice. Cafe search uses Nominatim with an
  identifying `NOMINATIM_USER_AGENT`, a 1-second throttle, and ODbL attribution.
- Only the superuser creates subjects. Users add items by searching the
  subject's provider and selecting a result, optionally editing the name.
- An item stores an external reference URL and a provider id. The item page
  shows the URL as a link labelled with the provider name; the provider id is
  not rendered separately. Results are not cached (Nominatim forbids it), and
  the reference may be reused by multiple items.
- Providers may declare an optional queryable external rating source and raw
  scale. TMDB exposes a 0–10 `vote_average` (ignored when `vote_count` is
  zero); the app stores it normalized to a 0–1 fraction rounded to two
  decimals, with null when the provider has no rating or the item has no
  votes. Nominatim has no rating, so its items remain null. The stored value is
  refreshed from the provider by a management command, not on page views.
- Cafe searches with no results offer an incomplete-item fallback for signed-in
  users. The name is built from the searched cafe name and optional suburb,
  with all-lowercase or all-uppercase words title-cased (short all-caps words
  of up to three characters are preserved). The item is saved with blank
  external URL/id and `is_incomplete=True`; its creation history entry says
  "(incomplete)". Incomplete items appear in all normal item and ranking
  surfaces with an `INCOMPLETE` badge. Movies do not offer this fallback.
- Movie search results expose TMDB's `poster_path`; when a Movie item is created
  from a search result the item stores `https://image.tmdb.org/t/p/w185` plus
  that path in `Item.main_image_url`. This is a stored URL rather than a
  downloaded image copy, so the TMDB search API is only queried for the search
  itself and page views make no further API request. Missing poster paths leave
  the field blank. A provider declares `supports_images` and its image hosts;
  currently Movie supports images and Cafe/incomplete items do not.
- Item names are unique per subject after trimming and case-folding. Renaming
  is allowed for the item owner and is recorded in history. A qualifier creates
  a new item. The external reference is not editable from the item edit page.

## Categories and rating systems

- Category names are not required to be unique. Copies keep the source name
  and weight and are owned by the copier.
- Rating systems are global and reusable; any active system can be selected
  for any item/category. On the rating form, the user's most recently used
  system in that category (across all items) is preferred, independent of the
  item being rated. If that category has no history, their most recently used
  system on any item is preferred, then their newest system, then the oldest
  shared system.
- System names are not required to be unique. The owner may rename a system;
  renaming does not create a new version. Maxima are immutable. Version
  comparison uses normalised, stripped description text and Levenshtein
  distance measured in characters over the changed ranges' descriptions.
- Copying a system copies every version and its bands, preserving version
  numbers. Only the copy's owner can edit the copy.
- Users keep a personal accepted-category list per subject. Creating or copying
  a category automatically accepts it for that user. Each subject has a
  categories page at `/subjects/<slug>/categories/` that lists the current
  user's categories first, then other users' categories, and offers add/remove
  controls; the subject page links to it and each item page has an
  `ADD CATEGORIES` button that links to it. That categories page also holds the
  primary-category selector. Item pages show only accepted categories to
  signed-in users; anonymous visitors see all active categories. Removing an
  accepted category also clears it as primary if it was selected.
- Category titles link to a category detail page showing subject, weight,
  description, creator, copy attribution, aggregate rating/item counts and
  average, the ratings using the category, and all public history events
  attached to the category. Signed-in visitors also see the active rating
  systems used by any of their active ratings in the category's subject, with
  links to each system's detail page.
- Deleting items, categories, and rating systems is restricted to members of a
  Django auth group named `Content Admins` (created by migration) and the
  Django superuser; the app checks membership and only renders delete controls
  for those users. A user may still soft-delete their own ratings and lists.
- Deleting a category is a soft delete performed by an authorised user. Before
  the original is marked deleted, every other user using it — via an active
  category selection, an active rating, or an active primary category — receives
  an owned copy of the category. Their active selection is moved to the copy
  (or created for them), their primary category choice is moved, and all their
  ratings on the original category are relinked (including soft-deleted ratings
  for retention). Related rating, selection, and primary-category history
  events are moved to the copy. The user performing the deletion is excluded
  and receives no copy. Copies show attribution to the original creator unless
  the copy owner is the creator.
- Automatic copies on system deletion are made for every user with active
  ratings on the system, including the owner. The owner's copy carries no
  self-attribution; other users' copies display the original owner.

## Ratings and primary categories

- There is one active rating per user, item, and category. Editing keeps the
  same record and records history. Soft-deleting a rating allows a later new
  rating for the same triple.
- A user's primary-category choice applies to a subject, not an individual
  item. Only the user changes their own choice. Clearing is allowed. The
  selector lives on that subject's categories page.
- Per-user overall: primary-category score if selected and rated, otherwise
  the weighted summary (excluding the primary category if one is selected).
  Cross-user overall: arithmetic mean of users' normalised overalls.
- Numeric displays keep at most two decimal places and trim trailing zeroes
  (`2.00` → `2`, `2.50` → `2.5`), including percentages and rating history
  scores. Raw scores show as score / max.
- The rating form shows the selected system/version's ranges or whole-scale
  description alongside the form on wider screens, and below the Save button on
  mobile.

## Item ordering

- Item lists are ordered by the most recent interaction on each item: item
  creation, item edits, or an active rating being created/edited (by any user).
  Ties are broken by descending item id. Soft-deleted ratings/categories and
  soft-deleted items do not contribute.

## Lists and rankings

- User-created lists are public and owner-managed. A list can contain items
  from any subject; adding/removing items is soft-deletable and logged to
  history. List add/remove events also attach to the item so they appear in
  item history and the recent-changes feed.
- Automatic top lists recompute live. Global and per-subject top lists rank
  active items with at least one active rating by cross-user normalised overall
  score (ties: rating count descending, then item name). Per-user top lists use
  that user's own overall score for the item. User top lists also appear grouped
  by subject.

## Home dashboard and profiles

- Home "hot" rankings use active rating count as engagement, with latest item
  creation/edit/rating time as the tie-breaker. The hottest subject is the
  subject with the most active ratings across its items, then item count, then
  name. The home page also shows top 5 items per subject (top-rated overall),
  community counts, recently active items, and the 15 most recent public events;
  the recent-changes feed refreshes every 20 seconds with a pause control.
- The home page's four count boxes (items, ratings, lists, users) sit at the
  bottom and link to `/summary/` at the `#items`, `#ratings`, `#lists`, and
  `#users` anchors. The summary page shows per-subject item/category/rating
  counts, recent items, top-rated and most-engaged items, latest lists and
  list-entry totals, and top users by active rating count.
- Profiles show active public rating, distinct rated-item, and list counts;
  automatic top lists per subject with the user's score, cross-user average,
  rating count, and difference (user score minus average); the user's lists;
  the 10 most recent active ratings; and the 10 most recent public events.
- The advanced item table is public and sortable by item, subject, my rating,
  average, difference, external rating, external difference, rating count, or
  last activity, optionally filtered by subject. "My rating" and "difference"
  require a signed-in user; missing values sort last. The difference is the
  signed-in user's overall minus the cross-user average. The external
  difference is the cross-user average minus the provider's normalized
  external rating.

## Listing limits and pagination

- Collection pages paginate once they exceed `LIST_PAGE_SIZE` (default 20):
  subject items, subject categories, item-page categories, the advanced item
  table, item and user history, category-detail ratings/rating systems/events,
  rating-system lists/versions/events, user lists, list-home collections, and
  list entries. Pager links preserve any other query parameters.
- Embedded previews stop at `LIST_PREVIEW_LIMIT` (default 10): item-page rating
  entries and user overalls, and profile recent ratings/events. Home and
  summary widgets keep their fixed 5/8/10/15-row limits.
- Subject collections (navigation, home cards, summary rows, and top-by-subject
  sections) stop at `SUBJECT_DISPLAY_LIMIT` (default 20). Home, summary, and
  top pages state how many subjects are shown when truncated.
- The item-page "Add to list" picker shows at most `FORM_OPTION_LIMIT` (default
  50) lists and links to the lists area for the rest. The list editor's
  add-item picker is searchable by item or subject and shows at most one page
  of matches. The primary-category selector lists accepted categories on the
  current subject-categories page plus the current primary, so page navigation
  reaches every accepted category.
- Rating-system versions are limited to a maximum of 100 ranges each;
  the service and formset reject larger submissions.

## Security and deployment

- Production runs the Django app under Gunicorn behind Caddy. The web container
  trusts forwarded HTTPS/auth-client headers only when `TRUST_PROXY_HEADERS` is
  enabled. The database is on a private Docker network and is never published
  in the deployment stack. Container, network, and volume names are prefixed
  with `rateeverything`.
- The default deployment hostname is `rate.ymir.xyz` and is configurable via
  environment variables along with its allowed hosts and trusted CSRF origin.
  Caddy owns public ports 80/443 by default and can be pointed at different
  ports when another proxy already owns them.
- Production defaults enable HTTPS redirects, secure session/CSRF cookies,
  HSTS, clickjacking protection, nosniff, a same-origin referrer policy, and a
  nonce-based Content Security Policy. The Django admin has a compatible
  inline-script CSP and private auth/subject administration is superuser-only.
  The admin does not implement MFA, so deployments should restrict `/admin/` at
  the edge proxy, VPN, or firewall.
- Search provider results submitted from the search page are protected by
  short-lived signed tokens. Item image URLs must use HTTPS on an allowlisted
  host. Failed login and registration attempts are throttled per IP/account,
  with a shared file cache configured in deployment so Gunicorn workers share
  counters.
- Soft-deleting a subject hides its items and categories from direct URLs and
  rating writes. Soft-deleting a list hides the list's history events. Inactive
  users' public profiles and history return 404. `seed_uat` refuses to run
  unless `DEBUG=True` and a non-default `UAT_PASSWORD` is supplied.

## Accessibility and responsiveness

- Layouts are responsive down to narrow phone widths. The header becomes a
  compact stacked bar, the primary navigation opens as a dropdown menu, wide
  data tables become keyboard-focusable scroll regions, and the page uses a
  single content column.
- Public pages include a skip link, visible `:focus-visible` outlines, labeled
  breadcrumbs and pagination regions, table captions and scoped headers, linked
  form help/errors, fieldset grouping for range rows, live status announcements
  for dynamic controls, and a reduced-motion media query.
- The light theme uses an opaque light background and an accessible blue/white
  palette rather than relying on the tinted dark background.

## Location, history, and delivery

- User country uses a country choice field; state is optional free text. Both
  are private and editable on a profile page. No location is inferred, and
  there is no cafe state ordering.
- Public history covers items, categories, rating systems, ratings,
  primary-category choices, and user lists. Delete/restore events are
  administrative and not public. User profile changes are not public history.
- Soft deletion is represented by `is_deleted` on every app model; built-in
  Django auth/admin models keep their native deletion. Restores happen in the
  Django admin as the superuser.
- Content records (items, categories, systems, versions, bands, ratings, and
  primary selections) are read-only in the Django admin, with a restore action
  for soft-deleted rows. Content changes go through the public app's audited
  services so history and versioning cannot be bypassed. Only superusers can
  access subject and private-profile administration; subject soft-deletion is
  read-only in admin and restores use the audited admin action.
- Django's built-in admin is the only reporting/moderation surface; there are
  no report/flag tools. Reviews/comments and notifications are not built.
- The first release is web-only. No API or mobile client.
- RateEverything is a non-commercial project licensed under GPL-3.0-or-later.
  Third-party data and services keep their own terms; in particular, TMDB use
  remains non-commercial unless a commercial agreement is in place, and
  OpenStreetMap search results retain their ODbL attribution.
- Theme preference is stored in a browser cookie `rateeverything_theme`
  (`light` or `dark`, default `light`) and toggled by a no-JS POST form in the
  nav whose button uses minimalist sun/moon SVG icons. The server renders
  `data-theme` on `<html>` from the cookie, so there is no flash or
  localStorage dependency. The default light theme is a blue/white early-2000s
  desktop portal with square beveled boxes, title bars, underlined links, and
  Verdana/Trebuchet typography. The optional dark theme is the green/black
  terminal-accented variant with pixel and monospace accents; the light theme
  hides the ASCII banner, pixel logo, and terminal-only accents.
- A local `seed_uat` management command prepares repeatable UAT data. It makes
  at most one TMDB search and one Nominatim search per run (with bundled fallback
  items and an `--offline` flag) and creates the `uat_alice`, `uat_bob`,
  `uat_carol`, and `uat_superuser` accounts using `UAT_PASSWORD`. The password
  is required, must be at least 12 characters, and must not be the retired
  default. The command refuses to run when `DEBUG=False`. UAT categories,
  systems, ratings, lists, primary choices, one incomplete cafe, and one
  soft-deleted item are created; existing records are reused on later runs.

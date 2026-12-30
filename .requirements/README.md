# RateEverything — Requirements

**Status:** v0.5 · 2026-12-29 · agreed for the first release  
**Build assumptions:** [assumptions.md](assumptions.md)

## Product statement

A public catalogue where users add things to rate, define shared rating
categories and rating systems, and rate items. Movies and cafes launch first;
each subject aligns with one publicly accessible external database.

## Functional requirements

| ID | Requirement |
| --- | --- |
| FR-1 | **Subjects and items.** The app seeds Movie and Cafe subjects, each aligned with one external database. Any logged-in user adds an item by searching the subject's external database, choosing from the returned options, and optionally editing the name. Item names are unique per subject (case-insensitive); qualifiers such as "Jaws 1993 Japanese" create distinct items. The external reference URL is publicly linked from the item page under the provider name; the provider id is not shown separately. Movies search TMDB (API key plus required attribution); cafes search OpenStreetMap Nominatim (identifying User-Agent plus ODbL attribution). IMDb is not used because its terms prohibit scraping/robots and its data is a paid license product. Structured cafe suburb/state fields are descoped. |
| FR-2 | **Categories.** Any logged-in user can create a category for a subject, with a name and a positive integer weight (default 1, maximum 1×10⁹). Categories are shared. Only the creator edits a category; deleting categories, items, and rating systems is restricted to the `Content Admins` group (and the Django superuser), and delete controls are shown only to them. Others may use or copy a category; copies display "Reimplemented from {username}". Each subject has its own categories page, linked from the subject page and from an `ADD CATEGORIES` button on item pages, listing shared categories and their accept/edit/copy/delete controls. |
| FR-3 | **Primary category and summaries.** Each user may choose zero or one primary category per subject and change it whenever they like; the selector is on the subject's categories page. A user's overall for an item is the normalised primary-category score when that category is selected and rated; otherwise it is the weighted all-category summary. The weighted summary excludes the primary category when one is selected and includes all rated categories when none is. Scores normalise as score ÷ maximum and are weighted by category weight. An item's displayed cross-user overall is the mean of users' normalised overalls. |
| FR-4 | **Rating systems.** Users create shared, reusable, owned rating systems. The maximum is any positive integer and is immutable after creation; 100/10/5/3 are encouraged. Scales start at 0.00 and accept at most two decimal places. A system is either ranges covering 0..max without gaps (a shared boundary belongs to the upper range; the final range includes max) or one description covering 0..max. On the rating form, the user's most recently used system for that category (across all its items) is preselected; categories with no history fall back to the most recently used system anywhere, then the newest system, then the oldest shared system. With no systems they may choose any shared system or create one. |
| FR-5 | **Versions.** Rating-system edits create displayed versions `v{major}.{minor}`, starting at `v1.0`. Range changes, structure changes, and description edits with Levenshtein distance over 15 are major bumps (major +1, minor 0); other description edits are minor bumps (minor +1). Old versions remain visible. Ratings use the latest version by default and can be frozen to a specific version. |
| FR-6 | **Copying and deletion.** Users may copy another user's category or rating system; the copy is owned by the copier and displays "Reimplemented from {original owner}". Only creators can change their content. When a rating system is deleted, a copy is made for each user with active ratings using it, linked to that user's ratings; copies for other users show attribution to the original owner. When a category is deleted, every other user using it (active rating, accepted category, or primary choice) gets an owned copy; their ratings, selections, primary choice, and related history events are relinked to the copy, and the deleting user gets no copy. Users can still delete their own ratings and lists. |
| FR-7 | **Access and accounts.** Anonymous visitors can read all public content; all writes require login. Use standard Django username/password authentication with no email integration. Users edit only their own items, categories, systems, ratings, and primary choices. Deleting items, categories, and rating systems requires membership in the `Content Admins` group or the Django superuser; deleting ratings and lists remains available to their owners. Only the Django superuser restores soft-deleted records. |
| FR-8 | **Privacy and location.** Only usernames are public. A user's country and optional state, if recorded, are private; the app never infers location from IP. Same-state cafe ordering is deferred with the descoped structured cafe location. |
| FR-9 | **History and soft delete.** Create, update, copy, and version events are retained. Public item, category, rating-system, rating, and primary-choice history is visible while the referenced content is active; soft-deleted content and delete/restore events are visible only to the superuser. History is viewable per item and per user. Every application model has `is_deleted`; built-in Django models keep native deletion. Soft-deleted records are hidden publicly until the superuser restores them. |
| FR-10 | **Future subjects.** Additional subjects beyond movies and cafes are expected. A subject provider declares its search endpoint/parser, search fields, allowed image hosts, canonical URL/id rules, rate-limit scope, attribution, subject type, and incomplete-item support; adding a subject must not require redesigning ratings, categories, systems, history, or provider-specific branches in views and templates. |
| FR-11 | **External ratings.** When a provider exposes a queryable per-item external rating, the item stores a nullable normalized fraction (0–1) of that provider rating. Providers without one leave it null. The public advanced item table shows the external rating and the difference between the site's cross-user average and the external rating, sortable alongside the existing columns. |

## Non-functional requirements

| ID | Requirement |
| --- | --- |
| NFR-1 | **Privacy.** Only usernames are public; user location data stays private; history never exposes private profile data. |
| NFR-2 | **Data integrity.** Scores stay within 0..max at two-decimal precision; ranges have no gaps; maxima are immutable; versions and history are retained. |
| NFR-3 | **Extensibility.** Adding a subject must not require redesigning rating, category, system, version, or history storage. Registering a provider plus seeding an admin subject is sufficient; the registry drives search forms, validation, image hosts/CSP, attribution, and incomplete-item behavior. |
| NFR-4 | **Public read access.** Reading public content requires no account. |
| NFR-5 | **Bounded listings.** Collection pages paginate after a configured maximum (default 20 entries); embedded previews and subject sections have explicit maxima; and the item-page add-to-list and list add-item pickers are capped or searchable with bounded results. Pager links preserve sort, filter, and search parameters. Rating-system versions contain at most 100 ranges. |
| NFR-6 | **Security, accessibility, and mobile use.** Production runs behind an HTTPS reverse proxy with secure cookies/HSTS, CSRF protection, a nonce-based CSP, auth throttling, images restricted to provider-declared hosts, signed provider-result selections, and superuser-only private admin data. Public pages provide keyboard focus, skip navigation, labeled tables/forms, responsive layouts, and reduced-motion support. |

## Excluded from the first release

Structured cafe suburb/state selection, same-state cafe ordering, subject types
beyond movies and cafes, free-text reviews/comments, reporting/flagging,
social features, notifications, email integration, and a mobile/API surface.

# RateEverything

A non-commercial Django web application for rating things.

Product requirements and build assumptions live in
[`.requirements/`](.requirements/README.md).

## Tech stack

- Python 3.15
- Django 6.1
- PostgreSQL 16
- [uv](https://docs.astral.sh/uv/) for dependency management

## What is included

- Movie and Cafe subjects, seeded by migration; items have unique names per
  subject and a private external reference URL and provider id.
- Subject-specific external search: movies are found through TMDB (requires a
  TMDB API key and attribution) and cafes through OpenStreetMap Nominatim
  (requires an identifying User-Agent and ODbL attribution). IMDb was rejected
  because its terms prohibit scraping/robots and its data is a paid license
  product, not a free API.
- If a cafe search returns no results, a signed-in user can create an item
  anyway from the cafe name and optional suburb. The name is title-cased as
  sensible, stored with a blank external URL/id, flagged `is_incomplete`, and
  displayed with an `INCOMPLETE` badge across item pages, lists, top lists,
  profiles, and advanced tables.
- Movie items store TMDB's small `w185` main image URL from the search result
  once at creation. Movie item pages display that image; later page views do
  not make another TMDB API request for it.
- Shared, user-created categories with weights and shared, reusable rating
  systems with automatic `v{major}.{minor}` versions and optional frozen
  versions on ratings.
- Each user keeps a personal accepted-category list per subject. New and copied
  categories are accepted automatically for their creator; categories can be
  added or removed on that subject's categories page, and item pages show only
  the accepted categories to signed-in users (anonymous visitors see all).
  Subject pages link to the categories page, and item pages have an
  `ADD CATEGORIES` button that links to it. The primary-category selector lives
  on the categories page.
- Category titles link to a category detail page showing metadata, rating/item
  counts and average, ratings using the category, and every public change under
  it. Signed-in users also see the distinct rating systems used by their active
  ratings in that subject, each linked to its rating-system detail page.
- Item lists on the home and subject pages are ordered by the most recent
  activity: item creation/editing or an active rating being created/edited.
- One current rating per user, item, and category with edit history, plus a
  per-user primary category and normalised weighted summaries.
- Collection pages paginate after `LIST_PAGE_SIZE` entries (default 20), with
  prev/next links that preserve sorting, filtering, and search parameters.
  Embedded previews stop at `LIST_PREVIEW_LIMIT` (default 10), subject cards,
  navigation, and top-by-subject sections stop at `SUBJECT_DISPLAY_LIMIT`
  (default 20), and the item-page add-to-list picker stops at
  `FORM_OPTION_LIMIT` (default 50). The list editor's add-item picker is
  searchable and shows at most one page of matches; the primary category
  selector lists the accepted categories on the current categories page plus
  the current primary. A rating-system version is limited to 100 ranges.
- Public user-created lists ("geeklists") that can collect items from any
  subject; owners add and remove items. The lists area also provides automatic
  top lists across all users, per subject, and for each user.
- A home dashboard with community stats, hottest items and hottest subject by
  active-rating engagement, top 5 items per subject, recently active items, and
  a recent-changes feed that refreshes automatically. The four stat boxes at the
  bottom of the home page link to a full site summary page at `/summary/`,
  broken into items, ratings, lists, and users sections.
- Public profiles with rating/item/list stats, automatic top lists per subject
  (user rating, average, difference), recent ratings, recent activity, and
  their lists.
- An advanced sortable item table with subject filtering and columns for item,
  subject, my rating, average rating, difference, rating count, and last
  activity.
- Copy any category or rating system with "Reimplemented from {username}"
  attribution; only creators can edit their content. Deleting items, categories,
  and rating systems is restricted to members of the `Content Admins` group
  (and the Django superuser), and those delete controls are only shown to them.
  Users can still remove their own ratings and lists.
- When a category is deleted, every other user using it receives an owned copy;
  their ratings, accepted-category selection, primary choice, and related
  history events are relinked to the copy.
- Public item and user history, soft deletion via `is_deleted`, and
  superuser restore through the Django admin.
- Standard Django login/register/logout with no email integration, and a
  private profile country/state.
- Dark mode is the default 80s terminal theme. A minimalist sun/moon icon in the
  nav submits a POST toggle that stores the choice in a `rateeverything_theme`
  cookie for a year. Light mode is a modern cyberpunk theme (sans-serif,
  rounded neon cards) and hides the ASCII banner, pixel logo, scanlines,
  typewriter effect, and terminal decorations via CSS.

## Getting started

### Prerequisites

- Python 3.15 (uv installs it automatically if needed)
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Docker (for the bundled PostgreSQL 16 service), or a local PostgreSQL 16 server

### Setup

1. Install dependencies and create the virtual environment:

   ```bash
   uv sync
   ```

2. Create your environment file and set a real secret key:

   ```bash
   cp .env.example .env
   uv run python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
   ```

   Paste the generated value into `DJANGO_SECRET_KEY` in `.env`. For movie
   search, also set `TMDB_API_KEY` to a TMDB API key. Cafe search works out of
   the box with the default `NOMINATIM_USER_AGENT`, but set it to include your
   contact details as Nominatim requires.

3. Start PostgreSQL:

   ```bash
   docker compose up -d db
   ```

4. Apply migrations (this also seeds the Movie and Cafe subjects):

   ```bash
   uv run python manage.py migrate
   ```

5. Create the superuser account:

   ```bash
   uv run python manage.py createsuperuser
   ```

6. Run the development server:

   ```bash
   uv run python manage.py runserver
   ```

   The app will be available at <http://127.0.0.1:8000/>. The Django admin is at
   <http://127.0.0.1:8000/admin/>. Content records are read-only in admin except
   for restore actions; manage content through the app to keep versioning and
   history intact. The superuser can add future subjects and edit subjects or
   private profiles in admin.

## Environment variables

| Variable | Description |
| --- | --- |
| `DJANGO_SECRET_KEY` | Django secret key. Required. Keep it out of version control. |
| `DEBUG` | Enable debug mode (`True`/`False`). Defaults to `False`. |
| `ALLOWED_HOSTS` | Comma-separated list of allowed hosts. |
| `DATABASE_URL` | PostgreSQL connection URL. |
| `TMDB_API_KEY` | TMDB API key for movie search (required for movie search). |
| `NOMINATIM_USER_AGENT` | Identifying User-Agent for OpenStreetMap Nominatim cafe search. |
| `PROVIDER_SEARCH_LIMIT` | Maximum results returned per search (default 8). |
| `PROVIDER_TIMEOUT` | External provider request timeout in seconds (default 5). |
| `PROVIDER_THROTTLE_SECONDS` | Minimum seconds between cafe searches (default 1). |
| `LIST_PAGE_SIZE` | Entries per collection page before pagination (default 20). |
| `LIST_PREVIEW_LIMIT` | Maximum rows shown in embedded previews (default 10). |
| `SUBJECT_DISPLAY_LIMIT` | Maximum subjects in nav, home, summary, and top sections (default 20). |
| `FORM_OPTION_LIMIT` | Maximum options in the item-page list picker (default 50). |

`.env` is gitignored; `.env.example` documents the expected variables.

## Common commands

```bash
uv run python manage.py check
uv run python manage.py test
uv run python manage.py makemigrations
uv run python manage.py migrate
uv run python manage.py runserver
uv run python manage.py seed_uat
```

Run the test suite:

```bash
uv run python manage.py test ratings
```

## UAT seed harness

Populate the local database with a UAT dataset:

```bash
uv run python manage.py seed_uat
```

- Makes at most **one TMDB search and one Nominatim search per run** and reuses
  the returned results for the seeded movie and cafe items. If a provider is
  unavailable, bundled sample items are used. Pass `--offline` to skip external
  calls entirely.
- Creates UAT accounts: `uat_alice` (member of `Content Admins`), `uat_bob`,
  `uat_carol`, and `uat_superuser` (superuser). The password defaults to
  `UAT-Password-2026!` and can be overridden with the `UAT_PASSWORD` environment
  variable. Change or remove these accounts before exposing the site.
- Seeds six shared categories, four rating systems with version history, 28
  ratings, primary-category choices, three lists, an incomplete cafe
  (`Runyeh Coffee, Heathridge`), and a soft-deleted item (`UAT Archived Film`)
  for superuser-restore testing. Database records are reused on later runs.

## License and non-commercial use

RateEverything is intended as a **non-commercial** project and is licensed under
the GNU General Public License v3.0 or later (`GPL-3.0-or-later`). See
[`LICENSE`](LICENSE) for the full license text.

The non-commercial intent is a project statement, not an extra restriction on
the GPL license. Third-party data and services keep their own terms: movie
search uses TMDB (non-commercial use unless a commercial TMDB agreement is in
place) and cafe search uses OpenStreetMap Nominatim data (© OpenStreetMap
contributors, ODbL).

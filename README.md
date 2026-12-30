# RateEverything

A non-commercial Django web application for rating things.

Product requirements and build assumptions live in
[`.requirements/`](.requirements/README.md).

## Tech stack

- Python 3.15
- Django 6.1
- PostgreSQL 16
- [uv](https://docs.astral.sh/uv/) for dependency management
- Gunicorn, Caddy, and Docker Compose for deployment

## What is included

- Movie and Cafe subjects, seeded by migration; items have unique names per
  subject, an external source URL linked from the item page using the provider
  name, and an internal provider id.
- Declarative subject providers: movies are found through TMDB (requires a
  TMDB API key and attribution) and cafes through OpenStreetMap Nominatim
  (requires an identifying User-Agent and ODbL attribution). Each provider
  declares its search endpoint/parser, extra search fields, allowed image
  hosts, canonical URL/id patterns, rate-limit scope, attribution, subject
  type, and incomplete-item support in `ratings/providers.py`. Search forms,
  image validation/CSP, footer attribution, and incomplete-item behavior read
  those declarations instead of branching on provider names. IMDb was rejected
  because its terms prohibit scraping/robots and its data is a paid license
  product, not a free API.
- Providers may opt into an incomplete-item fallback. For cafes, when a search
  returns no results, a signed-in user can create an item from the cafe name
  and optional suburb. The name is title-cased as sensible, stored with a blank
  external URL/id, flagged `is_incomplete`, and displayed with an `INCOMPLETE`
  badge across item pages, lists, top lists, profiles, and advanced tables.
- Providers declare image hosts; movie items store TMDB's small `w185` main
  image URL from the search result once at creation. Item pages display images
  only for providers that support them; later page views do not make another
  TMDB API request for it.
- Shared, user-created categories with weights and shared, reusable rating
  systems with automatic `v{major}.{minor}` versions and optional frozen
  versions on ratings. The rating form remembers the most recently used rating
  system per user and category, so separate categories can keep separate
  scales without reselecting them.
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
- The rating form shows the selected rating system/version's ranges and
  descriptions beside the form on desktop, and below the Save button on mobile.
  Numeric displays trim trailing zeroes (`2.00` becomes `2`, `2.50` becomes
  `2.5`) for scores, percentages, ranges, and rating history.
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
  a recent-changes feed that refreshes every 20 seconds with a pause control.
  The four stat boxes at the bottom of the home page link to a full site summary
  page at `/summary/`, broken into items, ratings, lists, and users sections.
- Public profiles with rating/item/list stats, automatic top lists per subject
  (user rating, average, difference), recent ratings, recent activity, and
  their lists.
- An advanced sortable item table with subject filtering and columns for item,
  subject, my rating, average rating, difference, external rating, external
  difference, rating count, and last activity.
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
- Two CSS themes: the default is a classic blue-and-white 2000s desktop portal,
  and an optional dark green/black early-2000s terminal theme adds a pixel
  logo, monospace status, and ASCII banner. Both use square beveled panels,
  title bars, underlined links, and Verdana/Trebuchet typography. A minimalist
  sun/moon icon in the nav submits a POST toggle that stores the choice in a
  `rateeverything_theme` cookie for a year. The light theme hides the ASCII
  banner, pixel logo, and terminal-only decorations.
- Responsive layout: the header reflows into a compact mobile bar, long
  navigation opens as a dropdown menu, data tables scroll horizontally inside
  accessible regions, controls get larger touch targets, and content drops to
  one column on narrow screens. `site.js` checks viewport and table widths
  dynamically.
- Security hardening: production HTTPS/cookie/HSTS settings, a nonce-based
  Content Security Policy, CSRF protection, login/registration throttling,
  configurable trusted-proxy headers, HTTPS image-host allowlisting, and
  signed provider-result selection tokens. Admin access to private profiles
  and subject maintenance is superuser-only; restrict `/admin/` at the edge
  proxy or VPN if the deployment is public.
- Accessibility: skip link, visible focus rings, landmarks and labeled
  breadcrumbs/pagination, table captions and scoped headers, associated form
  help/errors, fieldset grouping for range rows, live status announcements for
  dynamic controls, and reduced-motion support.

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

   If you use the bundled local PostgreSQL container, choose a local database
   password and use the same value in `DATABASE_URL` and `POSTGRES_PASSWORD`.
   The bundled database is bound to `127.0.0.1` only.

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
| `PROVIDER_THROTTLE_SECONDS` | Default minimum seconds between searches per user for each provider (default 1). |
| `PROVIDER_MAX_RESPONSE_BYTES` | Maximum provider response size in bytes (default 1000000). |
| `INCOMPLETE_ITEM_THROTTLE_SECONDS` | Minimum seconds between incomplete-item creations per user (default 2). |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated trusted HTTPS origins for CSRF checks. |
| `TRUST_PROXY_HEADERS` | Trust `X-Forwarded-*` headers from the deployment proxy (default `False`). |
| `SECURE_SSL_REDIRECT` | Redirect HTTP to HTTPS; defaults to `True` when `DEBUG=False`. |
| `SESSION_COOKIE_SECURE` | Secure-only session cookie; defaults to `True` when `DEBUG=False`. |
| `CSRF_COOKIE_SECURE` | Secure-only CSRF cookie; defaults to `True` when `DEBUG=False`. |
| `CSRF_COOKIE_HTTPONLY` | Prevent JavaScript from reading the CSRF cookie (default `True`). |
| `SECURE_HSTS_SECONDS` | HSTS max-age; defaults to one year when `DEBUG=False`. |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` | Include subdomains in HSTS (default `False`; enable only if all subdomains are HTTPS). |
| `SECURE_HSTS_PRELOAD` | Enable HSTS preload (default `False`; optional and difficult to undo). |
| `LOGIN_RATE_LIMIT_ATTEMPTS` | Failed auth attempts allowed per IP+username+flow (default 10). |
| `LOGIN_RATE_LIMIT_IP_ATTEMPTS` | Failed logins and registration attempts allowed per IP (default 30). |
| `LOGIN_RATE_LIMIT_WINDOW` | Auth throttling window in seconds (default 900). |
| `CACHE_DIR` | Shared file-cache directory for multi-worker auth throttling; in-memory when empty. |
| `EMAIL_BACKEND` | Django mail backend; defaults to SMTP, though the app sends no email. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_PORT` | Local Docker PostgreSQL settings; the password must match `DATABASE_URL`. |
| `LIST_PAGE_SIZE` | Entries per collection page before pagination (default 20). |
| `LIST_PREVIEW_LIMIT` | Maximum rows shown in embedded previews (default 10). |
| `SUBJECT_DISPLAY_LIMIT` | Maximum subjects in nav, home, summary, and top sections (default 20). |
| `FORM_OPTION_LIMIT` | Maximum options in the item-page list picker (default 50). |

`.env` is gitignored; `.env.example` documents the expected variables.
Production deployment variables are documented in `deploy/env.example`.

## Search providers

Subject providers are declared in `ratings/providers.py`. A `ProviderSpec`
owns everything provider-specific:

- `endpoint`, `build_params`, and `parse_results` for search;
- `query_label`, `query_placeholder`, and `search_fields` for the search form;
- `external_url_pattern` and `external_id_pattern` for canonical references;
- `image_hosts` and `supports_images` for item images and the CSP image list;
- `external_rating` and its scale/extractor for provider ratings, if the
  provider exposes one;
- `attribution`, `homepage`, and footer text;
- `subject_type`, `config_setting`, and rate-limit fields; and
- `allows_incomplete` and `incomplete_name_fields` for the no-results fallback.

To add a subject, register a spec and seed a subject whose `provider` is its
key. For example, a books provider needs functions that build the API query and
parse its JSON, then a spec such as:

```python
BOOKS = ProviderSpec(
    key='books',
    name='Example Books',
    subject_type='book',
    endpoint='https://api.example.test/search',
    query_label='Book title',
    query_placeholder='e.g. Dune',
    external_url_pattern=r'https://www\.example\.test/book/\d+',
    external_id_pattern=r'\d+',
    build_params=build_book_params,
    parse_results=parse_book_results,
    attribution='Book data © Example Books.',
    homepage='https://www.example.test/',
    search_fields=(SearchField('edition', 'Edition'),),
    image_hosts=('covers.example.test',),
    supports_images=True,
    config_setting='BOOKS_API_KEY',
)
PROVIDERS = {'tmdb': TMDB, 'nominatim': NOMINATIM, 'books': BOOKS}
```

Parsers must return dictionaries with at least `name`, `external_url`, and
`external_id`; `subtitle`, `address`, and `image_url` are optional. Add the
config setting and any provider-specific rate-limit setting to
`rateeverything/settings.py` and `.env.example`. A spec can set
`rate_limit_setting` to a new setting name; otherwise the shared
`PROVIDER_THROTTLE_SECONDS` applies. New providers then appear in the subject
admin provider picker, use provider-declared image hosts for validation and
CSP, and get their search fields, validation, attribution, and incomplete-item
behavior without editing views or templates.

Seed the new subject through the Django admin or a migration, with a unique
name/slug and the chosen provider key. See `ratings/providers.py` for the TMDB
and Nominatim specs as working examples.

Providers that expose a per-item rating also declare an `ExternalRatingSource`
with the provider's raw rating scale, an optional details endpoint, and an
extractor. Their result parser includes the raw rating as `external_rating`;
the registry normalizes it using the declared scale. Search results and items
store the normalized value as a nullable
0.00–1.00 fraction; providers without a rating source leave the item value
null. TMDB uses `vote_average` (0–10, ignored when `vote_count` is zero), so a
7.4 becomes `0.74`. Existing items can be populated or refreshed with:

```bash
uv run python manage.py refresh_external_ratings
```

The advanced item table displays the external rating as a percentage and an
external difference defined as the site's cross-user average minus the
external rating.

## Common commands

```bash
uv run python manage.py check
uv run python manage.py test
uv run python manage.py makemigrations
uv run python manage.py migrate
uv run python manage.py runserver
uv run python manage.py refresh_external_ratings
UAT_PASSWORD='choose-a-strong-password' uv run python manage.py seed_uat
```

Run the test suite:

```bash
uv run python manage.py test ratings
```

## Continuous integration

[`.github/workflows/tests.yml`](.github/workflows/tests.yml) runs on every pull
request targeting `main` and can also be started manually. It starts a
PostgreSQL 16 service, installs the Python 3.15 dependencies, runs Django system
and migration checks, and runs the full test suite. It does not deploy or
require provider credentials.

To make the test result mandatory, enable branch protection for `main` and
require the `Django tests / test` check before merging.

## Production deployment

The `deploy/` directory contains a Docker Compose deployment:

- `Dockerfile` and `entrypoint.sh`: Gunicorn app container; migrations and
  static collection run at startup.
- `compose.yaml`: uniquely named app, PostgreSQL, and opt-in Caddy services,
  volumes, and networks. The bundled Caddy service uses the `bundled-caddy`
  profile; PostgreSQL is on a private internal network.
- `Caddyfile`: automatic HTTPS reverse proxy for the bundled Caddy, plus
  static-file serving from a shared volume.
- `Caddyfile.existing` and `existing-caddy.compose.yaml`: a copy-ready site
  block and Compose fragment for an existing Caddy container.
- `env.example`: production environment template.

With the bundled Caddy:

```bash
cp deploy/env.example deploy/.env
# edit deploy/.env and replace the secret, database password, and hostname
cd deploy
docker compose --profile bundled-caddy up -d --build
```

The default hostname is `rate.ymir.xyz`, and Caddy publishes ports 80/443. Set
`RATEEVERYTHING_DOMAIN`, `ALLOWED_HOSTS`, and `CSRF_TRUSTED_ORIGINS` together
when using another hostname. If another proxy already owns 80/443, run the
stack without the profile and connect the existing Caddy container to the
shared network/static volume; copy the site block from
`deploy/Caddyfile.existing`. See [`deploy/README.md`](deploy/README.md) for
exact steps.

After the stack is running, validate the production security configuration:

```bash
cd deploy
docker compose --profile bundled-caddy exec rateeverything-web python manage.py check --deploy
```

For an existing-Caddy deployment, omit `--profile bundled-caddy` from the
commands and start the Caddy stack with the extra network and volume after the
RateEverything stack.

## UAT seed harness

Populate a local database (with `DEBUG=True`) with a UAT dataset:

```bash
UAT_PASSWORD='choose-a-strong-password' uv run python manage.py seed_uat
```

- Makes at most **one TMDB search and one Nominatim search per run** and reuses
  the returned results for the seeded movie and cafe items. If a provider is
  unavailable, bundled sample items are used. Pass `--offline` to skip external
  calls entirely.
- Creates UAT accounts: `uat_alice` (member of `Content Admins`), `uat_bob`,
  `uat_carol`, and `uat_superuser` (superuser). `UAT_PASSWORD` is required, must
  be at least 12 characters, and must not be the retired default password. The
  command refuses to run when `DEBUG=False`. Rerun with a new `UAT_PASSWORD` to
  rotate existing UAT accounts. Change or remove these accounts before exposing
  the site.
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

# RateEverything

A Django web application for rating things.

Product requirements and open questions live in
[`.requirements/`](.requirements/README.md).

## Tech stack

- Python 3.15
- Django 6.1
- PostgreSQL 16
- [uv](https://docs.astral.sh/uv/) for dependency management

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

   Paste the generated value into `DJANGO_SECRET_KEY` in `.env`.

3. Start PostgreSQL:

   ```bash
   docker compose up -d db
   ```

4. Apply migrations:

   ```bash
   uv run python manage.py migrate
   ```

5. Run the development server:

   ```bash
   uv run python manage.py runserver
   ```

   The app will be available at <http://127.0.0.1:8000/>. Create an admin user with
   `uv run python manage.py createsuperuser` and sign in at <http://127.0.0.1:8000/admin/>.

## Environment variables

| Variable | Description |
| --- | --- |
| `DJANGO_SECRET_KEY` | Django secret key. Required. Keep it out of version control. |
| `DEBUG` | Enable debug mode (`True`/`False`). Defaults to `False`. |
| `ALLOWED_HOSTS` | Comma-separated list of allowed hosts. |
| `DATABASE_URL` | PostgreSQL connection URL. |

`.env` is gitignored; `.env.example` documents the expected variables.

## Common commands

```bash
uv run python manage.py check
uv run python manage.py test
uv run python manage.py makemigrations
uv run python manage.py migrate
uv run python manage.py runserver
```

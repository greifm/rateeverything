# RateEverything deployment

This directory contains a Docker Compose deployment with two supported ways to
terminate TLS:

- **Bundled Caddy (option A):** the stack includes its own Caddy service that
  obtains certificates and publishes ports 80/443.
- **Existing Caddy (option B):** run only PostgreSQL and the Django/Gunicorn
  web container here, and route to the web container from a Caddy instance you
  already run.

In both modes the database is private and the web container is not published
directly to the host. The bundled Caddy service is opt-in via a Compose profile,
so an existing Caddy deployment does not accidentally start a second process on
ports 80/443.

## Files

- `Dockerfile` and `entrypoint.sh`: Python 3.15, Gunicorn, migrations, and
  static collection on startup.
- `compose.yaml`: PostgreSQL and web services. The bundled Caddy service is
  gated behind the `bundled-caddy` profile.
- `Caddyfile`: site configuration for the bundled Caddy container.
- `Caddyfile.existing`: the site block to copy into an existing Caddyfile.
- `existing-caddy.compose.yaml`: a Compose overlay fragment for an existing
  Caddy service.
- `existing-cady.md`: worked example for a server already running a radioplay
  Compose and Caddy stack.
- `env.example`: production environment template.

All container, network, and volume names are prefixed with `rateeverything` so
the stack can coexist with other applications on the same server.

## A. Bundled Caddy

```bash
cp deploy/env.example deploy/.env
# Edit deploy/.env and replace the secret, database password, and hostname.
# Use a URL-safe database password because the stack builds DATABASE_URL from it.
cd deploy
docker compose --profile bundled-caddy up -d --build
```

The default hostname is `rate.ymir.xyz`. Set `RATEEVERYTHING_DOMAIN`,
`ALLOWED_HOSTS`, and `CSRF_TRUSTED_ORIGINS` together when using another host.

This publishes 80 and 443 on the host. If those ports are already owned by
another reverse proxy, use option B instead of overriding the ports. To recover
from a failed bundled-Caddy start caused by a port conflict, run
`docker compose --profile bundled-caddy down`, then follow option B.

Create an application superuser once the web container is healthy:

```bash
docker compose --profile bundled-caddy exec rateeverything-web python manage.py createsuperuser
```

## B. Existing Caddy

Start the RateEverything services without the bundled Caddy profile. This creates
the `rateeverything-edge` network and the `rateeverything-static` named volume:

```bash
cp deploy/env.example deploy/.env
# Edit deploy/.env and replace the secret, database password, and hostname.
cd deploy
docker compose up -d --build
```

The Caddy container you already run must be able to reach `rateeverything-web`
by name and serve the collected static files. Add both to that Caddy service:

1. Join the external `rateeverything-edge` network.
2. Mount the external `rateeverything-static` volume at `/srv/static` read-only.
3. Add the site block from `deploy/Caddyfile.existing` to its Caddyfile.

`deploy/existing-caddy.compose.yaml` contains the Compose fragment. It assumes
the Caddy service is named `caddy`; change that key if yours is named
differently, and retain the Caddy service's existing settings. A typical merge
into an existing Caddy Compose project is:

```bash
docker compose \
  -f /path/to/your-caddy/compose.yaml \
  -f /path/to/rateeverything/deploy/existing-caddy.compose.yaml \
  up -d
```

If the existing Caddy service already declares `networks` or `volumes`, make
sure the RateEverything network and volume are added alongside the existing
entries rather than replacing them. The network and volume are external on the
Caddy side, so start the RateEverything stack first as shown above. When
Caddy is recreated it will join the network and see the static volume.

For an existing Caddyfile, copy just the site block from
`deploy/Caddyfile.existing`. The placeholder uses `RATEEVERYTHING_DOMAIN` with
`rate.ymir.xyz` as the default; replace it with the real hostname or set that
environment variable in the Caddy container. Do not also start the bundled
Caddy profile, because both Caddy processes would try to own the domain and
ports 80/443.

For a step-by-step example matching a server that already runs the radioplay
Compose/Caddy stack, see [existing-cady.md](existing-cady.md).

If the existing Caddy is managed with plain `docker` commands rather than
Compose, create/recreate it with the volume and network attached:

```bash
docker network connect rateeverything-edge <existing-caddy-container>
docker run -v rateeverything-static:/srv/static:ro ...
```

Adding the volume generally requires recreating the container. Join the network
and mount the volume before reloading the copied site block.

In this mode Caddy terminates HTTPS and proxies to Django at
`rateeverything-web:8000`. Django trusts the forwarded protocol because
`TRUST_PROXY_HEADERS=True` is set by `compose.yaml`. The app also emits its own
security headers and nonce-based CSP; the Caddy headers are for static files and
defence in depth.

To switch from bundled Caddy to an existing Caddy later, first stop the bundled
stack with `docker compose --profile bundled-caddy down`, then start the
web-only stack and reconnect the existing Caddy as described above. Application
data stays in the named volumes.

## Environment

`deploy/env.example` documents every supported variable. The important ones
are:

- `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, `ALLOWED_HOSTS`,
  `CSRF_TRUSTED_ORIGINS`, and `DATABASE_URL` (constructed by Compose from the
  `POSTGRES_*` values).
- `RATEEVERYTHING_DOMAIN` for the bundled Caddy site address.
- `TMDB_API_KEY` and `NOMINATIM_USER_AGENT` for search providers. Search is
  disabled with a visible configuration message when a provider's setting is
  missing.
- `PROVIDER_THROTTLE_SECONDS` is the default per-provider search rate limit.
  A provider spec can name its own setting; add that setting to `env.example`
  and `rateeverything/settings.py` when you register such a provider.
- Session, CSRF, HSTS, and proxy settings. The optional `HSTS` include-subdomains
  and preload flags affect every subdomain and are difficult to undo. Enable
  them only after verifying that all subdomains use HTTPS.

Provider image hosts, canonical URL/ID rules, attribution, and search fields
live in `ratings/providers.py`. They are not deployment environment variables;
adding a provider there automatically updates search forms, validation, image
CSP sources, and attribution.

## Validate and operate

With the production environment loaded, validate the deployment configuration:

```bash
cd deploy
docker compose exec rateeverything-web python manage.py check --deploy
```

The database is only reachable from the web container on the internal
`rateeverything-data` network. PostgreSQL data, static files, and bundled Caddy
certificates live in named volumes. Back up `rateeverything-postgres-data`
before upgrades. Do not run `seed_uat` against this deployment: it requires
`DEBUG=True`, and its accounts are for local UAT only.

The Django admin is at `/admin/`. It uses Django authentication, login
throttling, role restrictions for private data, and a compatible CSP, but it
does not implement MFA. Restrict `/admin/` to trusted networks at the edge
proxy, VPN, or firewall when this stack is exposed to the public internet.

Common operations:

```bash
cd deploy

# Bundled Caddy mode
docker compose --profile bundled-caddy logs -f rateeverything-web
docker compose --profile bundled-caddy exec rateeverything-web python manage.py createsuperuser
docker compose --profile bundled-caddy pull
docker compose --profile bundled-caddy up -d --build
docker compose --profile bundled-caddy down

# Existing Caddy mode
docker compose logs -f rateeverything-web
docker compose exec rateeverything-web python manage.py createsuperuser
docker compose pull
docker compose up -d --build
docker compose down
```

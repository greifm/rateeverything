# RateEverything deployment

This directory contains a self-contained Docker Compose deployment:

- `rateeverything-db`: PostgreSQL 16 on a private internal network.
- `rateeverything-web`: Django under Gunicorn, with migrations and static-file
  collection run on startup.
- `rateeverything-caddy`: Caddy reverse proxy with automatic HTTPS, serving the
  collected static files and proxying the app.

All container, network, and volume names are prefixed with `rateeverything` so
the stack can coexist with other applications on the same server.

## Start

```bash
cp deploy/env.example deploy/.env
# Edit deploy/.env and replace the secret, database password, and hostname.
# Use a URL-safe database password because the stack builds DATABASE_URL from it.
cd deploy
docker compose up -d --build
```

The default hostname is `rate.ymir.xyz`. Set `RATEEVERYTHING_DOMAIN`,
`ALLOWED_HOSTS`, and `CSRF_TRUSTED_ORIGINS` together when using another host.

Create an application superuser once the web container is healthy:

```bash
docker compose exec rateeverything-web python manage.py createsuperuser
```

## Networking and ports

The database is only reachable from the web container on the internal
`rateeverything-data` network. Caddy joins `rateeverything-edge` and publishes
ports 80/443 by default. If another reverse proxy on the server already owns
those ports, override `RATEEVERYTHING_BIND_ADDRESS`,
RATEEVERYTHING_HTTP_PORT`, and `RATEEVERYTHING_HTTPS_PORT` and route the domain
to this stack from the existing edge proxy.

Automatic Let's Encrypt certificates require the chosen domain to reach Caddy
on public ports 80 and 443. If a shared proxy terminates TLS, point that proxy
at this stack instead of exposing Caddy's ports directly.

With the production environment loaded, validate the deployment configuration:

```bash
cd deploy
docker compose exec rateeverything-web python manage.py check --deploy
```

The HSTS include-subdomains and preload options are disabled by default because
they affect every subdomain and are difficult to undo. Enable them only after
verifying that all subdomains use HTTPS.

## Admin access

The Django admin is at `/admin/`. It uses Django authentication, login
throttling, role restrictions for private data, and a compatible CSP, but it
does not implement MFA. Restrict `/admin/` to trusted networks at the edge
proxy, VPN, or firewall when this stack is exposed to the public internet.

## Operations

```bash
cd deploy
docker compose logs -f rateeverything-web
docker compose exec rateeverything-web python manage.py createsuperuser
docker compose pull
docker compose up -d --build
docker compose down
```

Database data, static files, and Caddy certificates live in named volumes.
Back up `rateeverything-postgres-data` before upgrades. Do not run `seed_uat`
against this deployment: it requires `DEBUG=True`, and its accounts are for
local UAT only.

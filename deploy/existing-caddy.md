# Deploying beside an existing Caddy/radioplay stack

This guide assumes the server already runs a `radioplay` Compose stack with a
`caddy` service, `web` service, and PostgreSQL database. It adds RateEverything
as a second Compose stack and lets the existing Caddy front both applications.

The examples assume:

- RateEverything is checked out at `/srv/rateeverything`.
- The existing radioplay Compose project is in `/path/to/radioplay`.
- RateEverything will be available at `rate.ymir.xyz`.
- The existing Caddy owns public ports 80 and 443.

Replace the paths and hostname to match the server.

```text
Internet
  -> existing caddy :443
       -> web:8000                 (radioplay)
       -> rateeverything-web:8000  (RateEverything)
       -> /static/* from the rateeverything-static volume
```

Do not start RateEverything's bundled Caddy. Its Compose profile is only for a
standalone deployment where RateEverything owns ports 80 and 443.

## 1. Check DNS and prepare RateEverything

Create an A and/or AAAA record for `rate.ymir.xyz` pointing at the server. Caddy
needs the hostname to resolve to the server before it can obtain a certificate.

Copy the project to the server and create the production environment file:

```bash
cd /srv/rateeverything/deploy
cp env.example .env
nano .env
```

Set at least these values:

```dotenv
RATEEVERYTHING_DOMAIN=rate.ymir.xyz
ALLOWED_HOSTS=rate.ymir.xyz
CSRF_TRUSTED_ORIGINS=https://rate.ymir.xyz

DJANGO_SECRET_KEY=<long-random-secret>
DEBUG=False

POSTGRES_DB=rateeverything
POSTGRES_USER=rateeverything
POSTGRES_PASSWORD=<url-safe-strong-password>

TMDB_API_KEY=<your-tmdb-key>
NOMINATIM_USER_AGENT=RateEverything/0.1 (+https://rate.ymir.xyz)
```

Use a URL-safe PostgreSQL password because Compose builds `DATABASE_URL` from
the `POSTGRES_*` values. Use a separate `deploy/.env`; the existing radioplay
environment uses different variable names such as `DATABASE_NAME` and
`DJANGO_ALLOWED_HOSTS`.

Start the database and web services only:

```bash
cd /srv/rateeverything/deploy
docker compose up -d --build
```

Do not add `--profile bundled-caddy`. This creates:

- The `rateeverything-db` and `rateeverything-web` containers.
- The external-facing `rateeverything-edge` network.
- The internal `rateeverything-data` network for PostgreSQL.
- The shared `rateeverything-static` volume.

Neither the RateEverything web container nor its database publishes a host
port. The existing Caddy will reach the web container by service name on the
shared network.

Create the superuser and check the production configuration:

```bash
docker compose exec rateeverything-web python manage.py createsuperuser
docker compose exec rateeverything-web python manage.py check --deploy
docker compose logs -f rateeverything-web
```

Migrations and static collection run automatically in the web container's
entrypoint.

## 2. Attach the existing Caddy

The existing Caddy service must:

- Join `rateeverything-edge` in addition to its existing `webnet` network.
- Mount `rateeverything-static` at `/srv/static` read-only.
- Have the external network and volume declared in the Compose file.

The repository provides a Compose overlay for this:
[existing-caddy.compose.yaml](existing-caddy.compose.yaml). It assumes the Caddy
service is named `caddy`, which matches the radioplay stack.

From the radioplay Compose directory, after the RateEverything stack is
running:

```bash
cd /path/to/radioplay

docker compose \
  -f compose.yaml \
  -f /srv/rateeverything/deploy/existing-caddy.compose.yaml \
  up -d caddy
```

Use the actual radioplay Compose filename if it is not `compose.yaml`.

Check the merged configuration before applying it if desired:

```bash
docker compose \
  -f compose.yaml \
  -f /srv/rateeverything/deploy/existing-caddy.compose.yaml \
  config
```

The overlay adds the equivalent of these changes to the radioplay Compose
file:

```yaml
services:
  caddy:
    networks:
      - webnet
      - rateeverything-edge
    volumes:
      # Keep the existing volumes.
      - rateeverything-static:/srv/static:ro

networks:
  webnet:
    driver: bridge
  rateeverything-edge:
    external: true
    name: rateeverything-edge

volumes:
  # Keep the existing volumes.
  rateeverything-static:
    external: true
    name: rateeverything-static
```

The network and volume are external on the Caddy side, so the RateEverything
stack must be started first on a fresh server. After that first start, the
Caddy stack can run independently as long as those Docker resources are not
removed.

## 3. Add the site block to the existing Caddyfile

Keep the existing `radioplay.ymir.xyz` block and append the RateEverything site
block. The block below is the same as
[Caddyfile.existing](Caddyfile.existing), with the hostname written explicitly
instead of using the optional environment placeholder.

```caddy
rate.ymir.xyz {
    encode zstd gzip

    header {
        -Server
        X-Content-Type-Options "nosniff"
        X-Frame-Options "DENY"
        Referrer-Policy "same-origin"
        Permissions-Policy "camera=(), microphone=(), geolocation=(), payment=()"
    }

    handle_path /static/* {
        root * /srv/static
        file_server
        header Cache-Control "public, max-age=604800"
    }

    handle {
        reverse_proxy rateeverything-web:8000
    }
}
```

The static route is required. Without the `rateeverything-static` volume mounted
in Caddy, RateEverything will serve HTML but its CSS and JavaScript will return
404s.

Recreate Caddy so it picks up the new network, volume, and Caddyfile:

```bash
docker compose \
  -f compose.yaml \
  -f /srv/rateeverything/deploy/existing-caddy.compose.yaml \
  up -d caddy
```

If only the Caddyfile changes later and the network/volume are already attached,
a reload is enough:

```bash
docker exec caddy caddy reload --config /etc/caddy/Caddyfile
```

Verify the new site:

```bash
curl -I https://rate.ymir.xyz/
docker logs caddy --tail 100
```

## Important points

- **Do not run `deploy/compose.yaml` with `--profile bundled-caddy`** on this
  server. Both Caddy instances would try to own ports 80 and 443 and the same
  site block.
- **Keep RateEverything on its own PostgreSQL container.** It avoids colliding
  with the radioplay database and its credentials. Do not point both apps at
  the same database.
- **Mount `rateeverything-static` into Caddy.** The static volume is where the
  web container's entrypoint collects CSS, JavaScript, and other assets.
- **The existing Caddy must be able to resolve `rateeverything-web`.** That
  requires joining `rateeverything-edge`; Caddy should not join
  `rateeverything-data`, which is the private database network.
- **Use `docker compose up -d --build` for RateEverything updates.** Avoid
  `docker compose down -v`; `-v` deletes the RateEverything database volume.
  On a fresh server, start RateEverything before bringing up the Caddy stack so
  the external network and volume already exist.

## Optional security cleanup on the radioplay stack

The provided radioplay Compose file publishes PostgreSQL `5432` and Gunicorn
`8000` on all host interfaces, and mounts the Docker socket into Caddy. None of
that is required by RateEverything:

- Consider binding the database to `127.0.0.1:5432:5432` or removing the host
  port mapping entirely.
- Consider removing the `8000` host port if Caddy is the only caller.
- Remove `/var/run/docker.sock` from Caddy unless a Docker-integrated Caddy
  plugin needs it.

These are hardening suggestions for the existing stack, not requirements for
the RateEverything deployment.

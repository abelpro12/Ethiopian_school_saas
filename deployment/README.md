# Deploying EthioSchool

Deployment is manual for now. CI builds the Docker image and runs Django's checks
inside it (`.github/workflows/deploy.yml`) but does not push anywhere.

A production install needs **four processes**:

| Process | What it does | Docker service | systemd unit |
|---|---|---|---|
| Web (gunicorn) | Serves the site and API | `web` | `gunicorn.service` |
| Celery worker | Bulk SMS/Telegram/email, backups, reminders | `celery-worker` | `celery-worker.service` |
| Celery beat | Schedules the nightly backup and daily payment reminders. **Run exactly one.** | `celery-beat` | `celery-beat.service` |
| Redis | Cache, sessions, rate limits, task queue | `redis` | `redis-server` (OS package) |

PostgreSQL runs separately (managed database or its own server), set with `DATABASE_URL`.

## 1. Configure `.env`

Copy `.env.example` to `.env` and fill it in. These are required:

- `DJANGO_SETTINGS_MODULE=config.settings.production`. Without it the app falls back to development settings, with DEBUG on.
- `SECRET_KEY`, `ALLOWED_HOSTS`, `DATABASE_URL`
- `REDIS_URL`, `CELERY_BROKER_URL`
- `AWS_*` bucket settings, so that backups and uploads go to S3
- SMS, Telegram and Chapa keys, and optionally `SENTRY_DSN`

## 2a. Docker Compose

```sh
docker compose -f deployment/docker/docker-compose.prod.yml up -d --build
```

The `web` container runs migrations and `collectstatic` on start (`deployment/docker/entrypoint.sh`).
Put nginx in front of it, using `deployment/nginx/ethiopia_saas.conf`.

## 2b. systemd (no Docker)

```sh
sudo cp deployment/systemd/*.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now gunicorn celery-worker celery-beat
```

## 3. Check it works

- `/health/` and `/ready/` return 200. `/ready/` really writes to and reads from Redis, so it fails
  if the cache is down. Point the load balancer at `/ready/`.
- Within about a minute of starting, `/health/workers/` returns 200. It turns 503 when no Celery
  worker has run the heartbeat task for 5 minutes (`CELERY_HEARTBEAT_MAX_AGE`), meaning a dead
  worker or beat: backups, reminders and bulk SMS stop. **Add it to your uptime monitor** (for
  example UptimeRobot) so you get alerted.
- `celery -A config inspect ping` answers from the worker.
- **Backups:** run `python manage.py dbbackup --compress` once, confirm the file appears in the bucket,
  then restore it into a scratch database (`python manage.py dbrestore`). A backup you have never
  restored is not a backup.

## Settings worth knowing

- `TWO_FACTOR_ENFORCED`: staff two-factor login (default on).
- `CSP_REPORT_ONLY`: Content-Security-Policy is report-only by default. Watch the `security.csp`
  log warnings, and once they show only noise, set it to `False` to enforce.

## Dependencies

`requirements/production.lock` pins exact versions of every package, and the Docker image installs from it.
After changing `requirements/*.txt`, regenerate the lock:

```sh
pip install uv
uv pip compile requirements/production.txt --universal --python-version 3.11 -o requirements/production.lock
```

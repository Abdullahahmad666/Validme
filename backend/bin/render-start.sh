#!/usr/bin/env bash
# Start ValidMe's backend on Render.
#
# Free plan: Render has no background workers or cron jobs on free, so the Celery worker (research jobs, emails) and
# the scheduler (weekly digest, monitoring, data clean-up, stuck-job recovery) run inside this same service, next to
# the web server. Set RUN_WORKER_IN_WEB=false once you move them to their own paid "worker" service.
#
# If either process stops, the script exits so Render restarts the whole service (never a web server without its
# worker, or the reverse).
set -euo pipefail

python manage.py migrate --noinput

# Render's free plan has no shell: create the /admin login from settings once (set DJANGO_SUPERUSER_USERNAME,
# DJANGO_SUPERUSER_EMAIL and DJANGO_SUPERUSER_PASSWORD, deploy, then delete the password setting).
if [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
  python manage.py createsuperuser --noinput 2>/dev/null && echo "Admin user created." || echo "Admin user already exists."
fi

pids=()
if [ "${RUN_WORKER_IN_WEB:-true}" = "true" ]; then
  # --beat: the scheduler runs inside this worker (only ever one copy: this service runs a single instance).
  # --pool solo: tasks run in this process one at a time (no forked child), which keeps memory inside the free
  # plan's 512 MB. A paid worker service can use the default pool with more concurrency.
  celery -A config worker --beat --schedule /tmp/celerybeat-schedule \
    --pool "${CELERY_POOL:-solo}" -l info &
  pids+=("$!")
fi

# One process with threads (and the app loaded once) instead of several processes: same concurrency for an
# I/O-bound API, a fraction of the memory.
gunicorn config.wsgi \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-1}" --threads "${GUNICORN_THREADS:-4}" --worker-class gthread --preload \
  --timeout 60 --graceful-timeout 30 \
  --access-logfile - &
pids+=("$!")

# Render stops a service with SIGTERM: pass it on so jobs and requests finish cleanly.
trap 'kill -TERM "${pids[@]}" 2>/dev/null; wait' TERM INT
wait -n "${pids[@]}"
status=$?
kill -TERM "${pids[@]}" 2>/dev/null || true
wait || true
exit "$status"

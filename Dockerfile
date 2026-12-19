FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    postgresql-client \
    gettext \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Exact versions from the lockfile (regenerate: see deployment/README.md)
COPY requirements/production.lock /app/requirements/
RUN pip install --no-cache-dir -r requirements/production.lock

COPY . /app/

EXPOSE 8000

CMD ["gunicorn", "--config", "deployment/gunicorn/gunicorn_conf.py", "config.wsgi:application"]

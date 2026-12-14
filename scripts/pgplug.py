"""Runs the tests on PostgreSQL, one empty database per test:

docker run -d --rm --name quanta-pgtest --tmpfs /var/lib/postgresql/data -e POSTGRES_PASSWORD=x -p 127.0.0.1:55432:5432 postgres:17-alpine -c max_connections=600
PYTHONPATH=scripts uv run --with 'psycopg[binary]' pytest -q -p pgplug
"""

import uuid

import psycopg

import quanta.config as config

SERVER = "postgres:x@127.0.0.1:55432"
real = config.load_settings


def load(data_dir=None, database_url=None):
    if database_url is None:
        name = "q" + uuid.uuid4().hex[:12]
        with psycopg.connect(f"postgresql://{SERVER}/postgres", autocommit=True) as c:
            c.execute(f"create database {name}")
        database_url = f"postgresql+psycopg://{SERVER}/{name}"
    return real(data_dir, database_url)


config.load_settings = load

"""Prepares the database and the file storage online. Safe to repeat, and needed again after every new migration.

    $env:PAPERMOTION_ENV=".env.online"; ..\\venv\\Scripts\\python.exe -m app.online
"""

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from botocore.exceptions import ClientError
from sqlalchemy import text

from app.config import settings
from app.database import engine
from app.storage import s3


def close_tables() -> list[str]:
    """Supabase also offers all tables over its own web address. With this lock and no rules, it shows nothing.

    Our app is not affected, because the tables belong to it.
    """
    with engine.begin() as connection:
        tables = connection.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).all()
        for table in tables:
            connection.execute(text(f'ALTER TABLE public."{table}" ENABLE ROW LEVEL SECURITY'))
    return list(tables)


def prepare() -> None:
    from app.vectors_postgres import make_table

    command.upgrade(Config(Path(__file__).parents[1] / "alembic.ini"), "head")
    make_table()
    print(f"The database is ready. {len(close_tables())} tables are closed to the outside.")
    try:
        s3.head_bucket(Bucket=settings.s3_bucket)
    except ClientError:
        s3.create_bucket(Bucket=settings.s3_bucket)
    print("The file storage is ready.")


if __name__ == "__main__":
    if not settings.online:
        sys.exit("This is only for the app online. Set PAPERMOTION_ENV to .env.online, with ONLINE=true in it.")
    prepare()

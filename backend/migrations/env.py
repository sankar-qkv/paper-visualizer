from logging.config import fileConfig

from alembic import context

from app.database import engine
from app.models import Base

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name)

if context.is_offline_mode():
    raise SystemExit("Offline mode is not set up. Run Alembic with the database started.")

# The address comes from .env through app.database, never from alembic.ini.
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()

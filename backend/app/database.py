from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config import settings

options = {"connect_timeout": 5}
if settings.online:
    # Many short programs share a few connections there, so nothing may be remembered between two commands.
    options["prepare_threshold"] = None

engine = create_engine(settings.database_url, pool_pre_ping=True, pool_recycle=300, connect_args=options)
SessionLocal = sessionmaker(bind=engine)


def get_db():
    """Give a route a database session, and close it when the route is done."""
    with SessionLocal() as session:
        yield session


if __name__ == "__main__":
    # Connection check. From the backend folder: python -m app.database
    with engine.connect() as connection:
        print("Connected to:", connection.scalar(text("SELECT version()")))

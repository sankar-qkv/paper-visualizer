from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
SessionLocal = sessionmaker(bind=engine)


def get_db():
    """Give a route a database session, and close it when the route is done."""
    with SessionLocal() as session:
        yield session


if __name__ == "__main__":
    # Connection check. From the backend folder: python -m app.database
    with engine.connect() as connection:
        print("Connected to:", connection.scalar(text("SELECT version()")))

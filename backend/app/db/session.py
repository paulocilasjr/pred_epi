from functools import lru_cache
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ..config import Settings


@lru_cache
def session_factory(database_url: str | None = None):
    database_url = database_url or Settings.from_env().database_url
    engine = create_engine(database_url, pool_pre_ping=True)
    return sessionmaker(engine, expire_on_commit=False)

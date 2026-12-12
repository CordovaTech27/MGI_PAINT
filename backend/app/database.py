from pymongo import MongoClient
from pymongo.database import Database

from app.config import MONGODB_URI

_client: MongoClient | None = None
_db: Database | None = None


def connect_mongo() -> Database:
    global _client, _db
    _client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=5000)
    _client.admin.command("ping")
    _db = _client.get_default_database()
    if _db.name == "test":
        _db = _client["mg-paint"]
    print(f"MongoDB connected: {_db.name}")
    return _db


def get_db() -> Database:
    if _db is None:
        raise RuntimeError("Database not initialized")
    return _db


def ping_mongo() -> None:
    if _client is None:
        raise RuntimeError("Database not initialized")
    _client.admin.command("ping")


def close_mongo() -> None:
    global _client, _db
    if _client is not None:
        _client.close()
    _client = None
    _db = None

import bcrypt

from app.database import get_db

DEFAULT_USERS = [
    {
        "email": "admin@morrisgarage.com",
        "password": "Admin@123",
        "name": "Admin User",
        "role": "admin",
    },
    {
        "email": "ops@morrisgarage.com",
        "password": "Ops@123",
        "name": "Operations User",
        "role": "operational",
    },
]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=10)).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))


def seed_users() -> None:
    db = get_db()
    if db.users.count_documents({}) > 0:
        return

    for user in DEFAULT_USERS:
        db.users.insert_one(
            {
                "email": user["email"].lower(),
                "password": hash_password(user["password"]),
                "name": user["name"],
                "role": user["role"],
            }
        )

    print("Default users seeded: Admin & Operational")

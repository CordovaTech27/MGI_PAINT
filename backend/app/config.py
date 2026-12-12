import os

from dotenv import load_dotenv

from app.paths import get_runtime_dir

RUNTIME_DIR = get_runtime_dir()
load_dotenv(RUNTIME_DIR / ".env")

PORT = int(os.getenv("PORT", "3001"))
MES_RECEIVER_PORT = int(os.getenv("MES_RECEIVER_PORT", "8765"))
MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://127.0.0.1:27017/mg-paint")
JWT_SECRET = os.getenv("JWT_SECRET", "mg-paint-dev-secret")
JWT_EXPIRY_HOURS = float(os.getenv("JWT_EXPIRY_HOURS", "8760"))  # 1 year

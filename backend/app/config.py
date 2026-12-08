import os
from pathlib import Path

from dotenv import dotenv_values


def load_config():
    env = {**dotenv_values(Path(__file__).resolve().parents[2] / ".env"), **os.environ}
    return {
        "DATABASE_URL": env.get("DATABASE_URL"),
        "JWT_SECRET_KEY": env.get("JWT_SECRET_KEY"),
        "DB_POOL_MAX_SIZE": int(env.get("DB_POOL_MAX_SIZE", "5")),
        "DB_POOL_TIMEOUT": float(env.get("DB_POOL_TIMEOUT", "3")),
    }

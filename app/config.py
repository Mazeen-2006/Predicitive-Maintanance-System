"""Application configuration loaded from .env."""

import os
from dotenv import load_dotenv

load_dotenv()

MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
MYSQL_USER = os.getenv("MYSQL_USER", "pdm_user")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
MYSQL_DB = os.getenv("MYSQL_DB", "pdm")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "pdm")

SESSION_SECRET = os.getenv("SESSION_SECRET", "dev-insecure-change-me")
SUP_DB_USER = os.getenv("SUP_DB_USER", "r.sharma")
SUP_DB_PASSWORD = os.getenv("SUP_DB_PASSWORD", "")
TECH_DB_PASSWORD = os.getenv("TECH_DB_PASSWORD", "")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip() or None

# core/config.py
# Standard library
import logging
import os

# Third-party
from dotenv import load_dotenv
from typing import Final, List

# Load environment variables from .env file
load_dotenv()

# Logging setup
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.ERROR)

# Environment Variables
TOKEN: Final[str] = os.getenv("BOT_TOKEN") or ""
if not TOKEN:
    raise ValueError("BOT_TOKEN is missing in .env")

DB_NAME: Final[str] = os.getenv("DB_NAME") or ""
if not DB_NAME:
    raise ValueError("DB_NAME is missing in .env")

ADMIN_IDS: Final[List[int]] = [
    int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()
]
if not ADMIN_IDS:
    raise ValueError("ADMIN_IDS is missing in .env")

CHANNEL_ID: Final[int] = int(os.getenv("CHANNEL_ID", "0"))
if not CHANNEL_ID:
    raise ValueError("CHANNEL_ID is missing in .env")

GROUP_ID: Final[int] = int(os.getenv("GROUP_ID", "0"))
if not GROUP_ID:
    raise ValueError("GROUP_ID is missing in .env")

SUPPORT_GROUP_ID: Final[int] = int(os.getenv("SUPPORT_GROUP_ID", "0"))
if not SUPPORT_GROUP_ID:
    raise ValueError("SUPPORT_GROUP_ID is missing in .env")

PRIVATE_GROUP_INVITE_LINK: Final[str] = os.getenv("PRIVATE_GROUP_INVITE_LINK") or ""
if not PRIVATE_GROUP_INVITE_LINK:
    raise ValueError("PRIVATE_GROUP_INVITE_LINK is missing in .env")

PROJECT_REQUIREMENTS_URL: Final[str] = os.getenv("PROJECT_REQUIREMENTS_URL") or ""
if not PROJECT_REQUIREMENTS_URL:
    raise ValueError("PROJECT_REQUIREMENTS_URL is missing in .env")
import os
import subprocess
from datetime import datetime
import logging

from fastapi import APIRouter, HTTPException

from app.db import DB_USER, DB_PASS, DB_HOST, DB_PORT, DB_NAME

router = APIRouter(prefix="/backup", tags=["backup"])

BACKUP_DIR = os.path.join(os.getcwd(), "backup")
os.makedirs(BACKUP_DIR, exist_ok=True)

# Setup logging
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
log_dir = os.path.join(BASE_DIR, "logs")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "backup.log")
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s in %(module)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=5)
    ]
)
logger = logging.getLogger(__name__)


@router.get("/export-json")
def backup_database():
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")  # fixed typos
    filename = f"{DB_NAME}_backup_{ts}.sql"
    filepath = os.path.join(BACKUP_DIR, filename)

    try:
        cmd = [
            "mysqldump",
            f"-h{DB_HOST}",
            f"-P{DB_PORT}",
            f"-u{DB_USER}",
            f"-p{DB_PASS}",
            DB_NAME
        ]

        with open(filepath, "w", encoding="utf-8") as f:
            subprocess.run(cmd, stdout=f, stderr=subprocess.PIPE, check=True)

        logger.info(f"Database backup successful: {filepath}")
    except subprocess.CalledProcessError as e:
        error_msg = e.stderr.decode()
        logger.error(f"Database backup failed: {error_msg}")
        raise HTTPException(status_code=500, detail=f"Backup failed: {error_msg}")

    return {"message": "Backup successful", "file": filepath}

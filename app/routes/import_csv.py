import csv
import os
import re
import logging

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models.user import User
from app.security import auth_required

router = APIRouter(prefix="/import", tags=["import"])

DATA_DIR = os.path.join(os.getcwd(), "data")
USERS_CSV = os.path.join(DATA_DIR, "Employeelist.csv")

# Setup logging
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
log_dir = os.path.join(BASE_DIR, "logs")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "import_csv.log")
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s in %(module)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(log_file, maxBytes=5*1024*1024, backupCount=5)
    ]
)
logger = logging.getLogger(__name__)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def import_users_from_file_core(db: Session) -> dict:
    logger.info(f"Starting import from {USERS_CSV}")

    if not os.path.exists(USERS_CSV):
        logger.error(f"File not found: {USERS_CSV}")
        return {"error": f"{USERS_CSV} not found"}

    created, skipped = 0, 0
    seen = set()

    with open(USERS_CSV, newline="", encoding="latin1") as f:
        reader = csv.DictReader(f)

        for r in reader:
            username = (r.get("EmployeeName") or "").strip()
            username_clean = re.sub(r'\s+', ' ', username)
            role = (r.get("Grade") or "OPERATOR").lower()
            section = (r.get("Section") or "General").strip()
            mobile = (r.get("MobileNumber") or "").strip()
            status = (r.get("Status") or "working").strip()

            if not username or not mobile or status.lower() != "working":
                skipped += 1
                logger.debug(f"Skipping user due to missing fields or status: {username}")
                continue

            if username_clean in seen:
                skipped += 1
                logger.debug(f"Skipping duplicate username in file: {username_clean}")
                continue

            if db.query(User).filter(User.username == username_clean).first():
                skipped += 1
                logger.debug(f"Skipping duplicate user in DB: {username_clean}")
                continue

            u = User(
                username=username_clean,
                number=mobile,
                role=role,
                section=section,
                status="working",
            )

            db.add(u)
            created += 1
            seen.add(username_clean)
            logger.info(f"User imported: {username_clean}")

    db.commit()
    logger.info(f"Import completed: created={created}, skipped={skipped}")

    return {"imported": created, "skipped": skipped}


@router.post("/user/import-from-file")
def import_users_from_file(user=Depends(auth_required), db: Session = Depends(get_db)) -> dict:
    logger.info(f"User {user['username']} initiated user import")
    return import_users_from_file_core(db)

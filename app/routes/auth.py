import logging
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.db import SessionLocal
from app.models.user import User
from app.security import create_token, auth_required

# Setup logging
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
log_dir = os.path.join(BASE_DIR, "logs")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "auth.log")
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s in %(module)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=5)
    ]
)
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class LoginRequest(BaseModel):
    number: str


@router.post("/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    input_number = body.number.strip()
    logger.info(f"[LOGIN ATTEMPT] Number: '{input_number}'")

    user = db.query(User).filter(User.number == input_number, User.status == "Working").first()

    if not user:
        logger.warning(f"[LOGIN_FAIL] No user found with number: '{input_number}'")
        raise HTTPException(status_code=401, detail="Invalid phone number", headers={"WWW-authenticate": "Bearer"})

    logger.info(f"[LOGIN_SUCCESS] User: {user.username}, Role: {user.role}")

    if hasattr(user, 'status') and user.status and user.status.lower() not in ["working"]:
        logger.warning(f"[LOGIN_FAIL] User inactive. Status: '{user.status}'")
        raise HTTPException(status_code=403, detail="User is not active")

    token = create_token(user)

    return {
        "access_token": token,
        "token_type": "bearer",
        "id": user.id,
        "username": user.username,
        "name": user.username,  # Using username as name
        "number": user.number,
        "role": user.role,
        "section": user.section
    }


@router.get("/me")
def me(user=Depends(auth_required)):
    return user

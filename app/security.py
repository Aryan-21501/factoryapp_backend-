from datetime import datetime, timedelta
import logging
import jwt

from fastapi import HTTPException, status, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from app.db import SessionLocal
from app.models.user import User

# Setup logging
import os
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
log_dir = os.path.join(BASE_DIR, "logs")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "security.log")
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s in %(module)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(log_file, maxBytes=5*1024*1024, backupCount=5)
    ]
)
logger = logging.getLogger(__name__)

JWT_SECRET = "change-me"
JWT_EXPIRES_DAYS = 7


class CustomHTTPBearer(HTTPBearer):
    """Custom HTTPBearer that returns 401 instead of 403"""

    def __init__(self, bearerFormat: str = None, scheme_name: str = None, description: str = None,
                 auto_error: bool = True):
        super().__init__(bearerFormat=bearerFormat, scheme_name=scheme_name, description=description,
                         auto_error=auto_error)

    async def __call__(self, request: Request) -> str:
        try:
            credentials: HTTPAuthorizationCredentials = await super().__call__(request)
        except HTTPException as e:
            logger.warning(f"Authentication required: {e.detail}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
                headers={"WWW-Authenticate": "Bearer"}
            )
        if credentials and credentials.scheme == "Bearer":
            logger.info(f"Bearer token received for {request.url}")
            return credentials.credentials
        else:
            logger.warning(f"Invalid authentication scheme for {request.url}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication scheme",
                headers={"WWW-Authenticate": "Bearer"}
            )


auth_scheme = CustomHTTPBearer()


def create_token(user: User):
    payload = {
        "sub": user.username,
        "role": user.role,
        "section": user.section,
        "exp": datetime.utcnow() + timedelta(days=JWT_EXPIRES_DAYS),
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm="HS256")
    logger.info(f"JWT token created for user: {user.username}")
    return token


def auth_required(token: str = Depends(auth_scheme)):
    # token is already the string, no need for .credentials

    # Decode JWT
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        logger.info(f"Token decoded successfully for user: {payload.get('sub')}")
    except jwt.PyJWTError as e:
        logger.warning(f"Invalid or expired token: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Validate user in database
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == payload.get("sub")).first()
        if not user:
            logger.warning(f"User not found during auth: {payload.get('sub')}")
            raise HTTPException(401, "User not found")
        if user.status.lower() != "working":
            logger.warning(f"Access denied for user: {user.username}, status: {user.status}")
            raise HTTPException(403, "Access denied: user not active")

        logger.info(f"User auth succeeded: {user.username}")
        return {
            "username": user.username,
            "role": user.role,
            "section": user.section
        }
    finally:
        db.close()

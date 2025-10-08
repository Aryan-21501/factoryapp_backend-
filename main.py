import os
import sys
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.exceptions import RequestValidationError

from app.db import Base, engine, SessionLocal
from app.models.user import User
from app.models.task_completion import TaskCompletion  # noqa: F401
from app.models.task_in_progress import TaskInProgress  # noqa: F401

from app.routes.auth import router as auth_router
from app.routes.tasks import router as tasks_router
from app.routes.backup import router as backup_router
from app.routes.import_csv import router as import_csv_router
from app.routes.chats import router as chat_router

from app.routes.tasks import import_tasks_from_excel_core
from app.routes.import_csv import import_users_from_file_core

# ------------------------------------------------------------------------------
# Paths and logging
# ------------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = BASE_DIR
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

log_dir = os.path.join(BASE_DIR, "logs")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "app.log")

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s in %(module)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=5)
    ]
)
logger = logging.getLogger(__name__)

# ------------------------------------------------------------------------------
# App
# ------------------------------------------------------------------------------
app = FastAPI(
    title="Factory Backend (Python)",
    description="Backend API for Factory Task Management System",
    version="1.0.0"
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # For production, specify allowed origins explicitly
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ------------------------------------------------------------------------------
# Exception Handlers (single source of truth)
# ------------------------------------------------------------------------------

# All HTTP errors (includes 404/401/403/etc.)
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    logger.warning(f"[HTTP {exc.status_code}] {exc.detail!r} at {request.method} {request.url}")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.detail if exc.detail else "HTTP error",
            "url": str(request.url),
        },
    )


# Validation errors
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    logger.warning(f"[422 Validation] at {request.method} {request.url}: {exc.errors()}")
    return JSONResponse(
        status_code=422,
        content={
            "detail": exc.errors(),
            "url": str(request.url),
        },
    )


# Last-resort 500 handler
@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception(f"[500] Unhandled error at {request.method} {request.url}: {exc}")
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error",
            "url": str(request.url),
            "message": "Please contact support if this persists"
        },
    )


# ------------------------------------------------------------------------------
# Startup / Shutdown
# ------------------------------------------------------------------------------
@app.on_event("startup")
async def startup_event():
    logger.info("Starting Factory Backend API...")
    try:
        Base.metadata.create_all(bind=engine)
        logger.info("Tables ensured (including task_completions, task_in_progress)")
        logger.info(f"Registered tables: {list(Base.metadata.tables.keys())}")
    except Exception as e:
        logger.error(f"Table creation error: {e}")

    # Ensure default owners
    db = SessionLocal()
    try:
        owners = [
            {
                "id": "1",
                "username": "Kintesh Patel",
                "number": "9448076879",
                "role": "OWNER",
                "section": "Management",
                "status": "Working"
            },
            {
                "id": "2",
                "username": "Nikhil Patel",
                "number": "94498961870",
                "role": "OWNER",
                "section": "Management",
                "status": "Working"
            }
        ]
        for o in owners:
            try:
                exists = db.query(User).filter(User.username == o["username"]).first()
                if not exists:
                    db.add(User(**o))
            except Exception as e:
                logger.error(f"Owner creation error for {o['username']}: {e}")
        db.commit()
        logger.info("Default owners ensured")
    except Exception as e:
        logger.error(f"Owner creation error: {e}")
    finally:
        db.close()

    # Import users
    db = SessionLocal()
    try:
        logger.info("Importing users from Employeelist.csv...")
        import_users_from_file_core(db)
        logger.info("Users imported successfully")
    except Exception as e:
        logger.error(f"User import failed: {e}")
    finally:
        db.close()

    # Import daily tasks
    db = SessionLocal()
    try:
        logger.info("Importing daily tasks from Excel...")
        result = import_tasks_from_excel_core(db)
        logger.info(f"Daily tasks imported: {result}")
    except Exception as e:
        logger.error(f"Task import failed: {e}")
    finally:
        db.close()

    logger.info("Factory Backend API startup completed!")


@app.on_event("shutdown")
async def shutdown_event():
    logger.info("Shutting down Factory Backend API...")
    logger.info("Factory Backend API shutdown completed!")


# ------------------------------------------------------------------------------
# Health + Root
# ------------------------------------------------------------------------------
@app.get("/")
def root():
    return {
        "message": "Factory Backend API is running",
        "version": "1.0.0",
        "status": "healthy",
        "endpoints": {
            "docs": "/docs",
            "redoc": "/redoc",
            "health": "/health"
        }
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "database": "connected",
        "tables": list(Base.metadata.tables.keys()) if Base.metadata.tables else []
    }


# ------------------------------------------------------------------------------
# Routers
# ------------------------------------------------------------------------------
app.include_router(auth_router, prefix="/api/v1", tags=["Authentication"])
app.include_router(tasks_router, prefix="/api/v1", tags=["Tasks"])
app.include_router(backup_router, prefix="/api/v1", tags=["Backup"])
app.include_router(import_csv_router, prefix="/api/v1", tags=["Import"])
app.include_router(chat_router, prefix="/api/v1", tags=["Chat"])

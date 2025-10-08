from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from datetime import datetime
from sqlalchemy.orm import Session
from typing import Optional
import os
import uuid
import logging

from pydantic import BaseModel

from app.db import SessionLocal
from app.models.chat import Chat
from app.security import auth_required

router = APIRouter(prefix="/chats", tags=["chats"])

UPLOAD_AUDIO_DIR = os.path.join(os.getcwd(), "uploads", "audio")
os.makedirs(UPLOAD_AUDIO_DIR, exist_ok=True)

UPLOAD_IMAGE_DIR = os.path.join(os.getcwd(), "uploads", "images")
os.makedirs(UPLOAD_IMAGE_DIR, exist_ok=True)

log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "chats.log")
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s in %(module)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=5)
    ]
)
logger = logging.getLogger(__name__)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def serialize_chat(c: Chat):
    return {
        "id": str(c.id),
        "senderId": c.senderId,
        "section": c.section,
        "message": c.message or "",
        "audioUrl": c.audioUrl,
        "imageUrl": getattr(c, 'imageUrl', None),  # Add imageUrl if exists
        "timestamp": c.timestamp.isoformat() if c.timestamp else None,
        "universal": c.universal,
        "isSent": c.isSent,
    }


class ChatCreateRequest(BaseModel):
    senderId: str
    section: str
    message: Optional[str] = ""
    universal: Optional[bool] = False


@router.get("/")
def get_chats(
        section: Optional[str] = None,
        universal: Optional[bool] = False,
        db: Session = Depends(get_db),
):
    universal_bool = universal if isinstance(universal, bool) else str(universal).lower() in ['true', '1', 'yes']
    logger.info(f"Fetching chats - section={section}, universal={universal_bool}")
    query = db.query(Chat)
    if universal_bool:
        query = query.filter(Chat.universal == True)
    elif section:
        query = query.filter(
            (Chat.section == section) | (Chat.universal == True)
        )
    chats = query.order_by(Chat.timestamp.desc()).limit(100).all()
    logger.info(f"Returning {len(chats)} chats")
    return [serialize_chat(c) for c in chats]


@router.post("/")
def create_text_chat(
        body: ChatCreateRequest,
        user=Depends(auth_required),
        db: Session = Depends(get_db),
):
    logger.info(f"Creating text chat from user: {user['username']} in section {body.section}")
    chat = Chat(
        senderId=body.senderId,
        section=body.section,
        message=body.message or "",
        audioUrl=None,
        timestamp=datetime.utcnow(),
        universal=body.universal or False,
        isSent=True,
    )
    db.add(chat)
    db.commit()
    db.refresh(chat)
    logger.info(f"Chat created with id: {chat.id}")
    return {"chat": serialize_chat(chat)}


@router.post("/upload/audio")
def upload_audio_chat(
        file: UploadFile = File(...),
        senderId: str = Form(...),
        section: str = Form(...),
        universal: str = Form("false"),
        user=Depends(auth_required),
        db: Session = Depends(get_db),
):
    logger.info(f"Uploading audio chat from user: {user['username']} in section {section}")

    if not file.content_type or not file.content_type.startswith('audio'):
        logger.warning("Upload failed: file not audio")
        raise HTTPException(400, "File must be an audio file")

    file_extension = os.path.splitext(file.filename)[1] if file.filename else '.m4a'
    unique_filename = f"audio_{uuid.uuid4()}{file_extension}"
    file_path = os.path.join(UPLOAD_AUDIO_DIR, unique_filename)

    try:
        with open(file_path, "wb") as buffer:
            content = file.file.read()
            buffer.write(content)
        logger.info(f"Audio file saved: {unique_filename}")
    except Exception as e:
        logger.error(f"Error saving audio file: {e}")
        raise HTTPException(500, f"Failed to save audio file: {e}")

    audio_url = f"/chats/audio/{unique_filename}"

    chat = Chat(
        senderId=senderId,
        section=section,
        message="",
        audioUrl=audio_url,
        timestamp=datetime.utcnow(),
        universal=universal.lower() == "true",
        isSent=True,
    )
    db.add(chat)
    db.commit()
    db.refresh(chat)
    logger.info(f"Audio chat created with id: {chat.id}")
    return {
        "id": str(chat.id),
        "audioUrl": audio_url,
        "chat": serialize_chat(chat)
    }


@router.get("/audio/{filename}")
def get_audio_file(filename: str):
    file_path = os.path.join(UPLOAD_AUDIO_DIR, filename)
    if not os.path.exists(file_path):
        logger.warning(f"Audio file not found: {filename}")
        raise HTTPException(404, "Audio file not found")
    logger.info(f"Serving audio file: {filename}")
    return FileResponse(
        file_path,
        media_type="audio/mpeg",
        filename=filename
    )


# === New image upload endpoint ===
@router.post("/upload/image")
def upload_image_chat(
        file: UploadFile = File(...),
        senderId: str = Form(...),
        section: str = Form(...),
        universal: str = Form("false"),
        user=Depends(auth_required),
        db: Session = Depends(get_db),
):
    logger.info(f"Uploading image chat from user: {user['username']} in section {section}")

    if not file.content_type or not file.content_type.startswith('image'):
        logger.warning("Upload failed: file not an image")
        raise HTTPException(400, "File must be an image file")

    unique_filename = f"image_{uuid.uuid4()}{os.path.splitext(file.filename)[1] if file.filename else '.jpg'}"
    file_path = os.path.join(UPLOAD_IMAGE_DIR, unique_filename)

    try:
        with open(file_path, "wb") as buffer:
            content = file.file.read()
            buffer.write(content)
        logger.info(f"Image file saved: {unique_filename}")
    except Exception as e:
        logger.error(f"Error saving image file: {e}")
        raise HTTPException(500, f"Failed to save image file: {e}")

    image_url = f"/chats/image/{unique_filename}"

    chat = Chat(
        senderId=senderId,
        section=section,
        message="",  # Empty message since it's an image
        audioUrl=None,
        timestamp=datetime.utcnow(),
        universal=universal.lower() == "true",
        isSent=True,
    )

    # Assuming your Chat model has an imageUrl field
    setattr(chat, 'imageUrl', image_url)

    db.add(chat)
    db.commit()
    db.refresh(chat)
    logger.info(f"Image chat created with id: {chat.id}")

    return {
        "id": str(chat.id),
        "imageUrl": image_url,
        "chat": serialize_chat(chat)
    }


@router.get("/image/{filename}")
def get_image_file(filename: str):
    file_path = os.path.join(UPLOAD_IMAGE_DIR, filename)
    if not os.path.exists(file_path):
        logger.warning(f"Image file not found: {filename}")
        raise HTTPException(404, "Image file not found")
    logger.info(f"Serving image file: {filename}")
    return FileResponse(
        file_path,
        media_type="image/jpeg",  # or detect dynamically
        filename=filename
    )


@router.delete("/{chat_id}")
def delete_chat(
        chat_id: str,
        user=Depends(auth_required),
        db: Session = Depends(get_db),
):
    if user.get("role") != "OWNER":
        logger.warning(f"User {user['username']} unauthorized chat delete attempt")
        raise HTTPException(403, "Only owners can delete chats")

    chat = db.query(Chat).filter(Chat.id == chat_id).first()
    if not chat:
        logger.warning(f"Chat not found for delete: {chat_id}")
        raise HTTPException(404, "Chat not found")

    if getattr(chat, 'imageUrl', None):
        filename = os.path.basename(chat.imageUrl)
        file_path = os.path.join(UPLOAD_IMAGE_DIR, filename)
        if os.path.exists(file_path):
            os.remove(file_path)
            logger.info(f"Deleted image file: {filename}")

    if chat.audioUrl:
        filename = os.path.basename(chat.audioUrl)
        file_path = os.path.join(UPLOAD_AUDIO_DIR, filename)
        if os.path.exists(file_path):
            os.remove(file_path)
            logger.info(f"Deleted audio file: {filename}")

    db.delete(chat)
    db.commit()
    logger.info(f"Chat deleted with id: {chat_id}")
    return {"message": "Chat deleted successfully"}


@router.get("/export")
def export_chats(
        section: Optional[str] = None,
        user=Depends(auth_required),
        db: Session = Depends(get_db),
):
    if user.get("role") not in ["OWNER", "SUPERVISOR"]:
        logger.warning(f"User {user['username']} unauthorized chat export attempt")
        raise HTTPException(403, "Access denied")

    query = db.query(Chat)
    if section:
        query = query.filter(
            (Chat.section == section) | (Chat.universal == True)
        )

    chats = query.order_by(Chat.timestamp.asc()).all()

    export_lines = [
        "=== CHAT EXPORT ===",
        f"Exported at: {datetime.utcnow().isoformat()}",
        f"Section: {section or 'ALL'}",
        "=" * 50,
    ]

    for chat in chats:
        timestamp = chat.timestamp.strftime("%Y-%m-%d %H:%M:%S") if chat.timestamp else "Unknown"
        section_label = f"[{chat.section}]" + (" [UNIVERSAL]" if chat.universal else "")
        if getattr(chat, 'imageUrl', None):
            export_lines.append(f"{timestamp} - {chat.senderId} {section_label}: [IMAGE MESSAGE] {chat.imageUrl}")
        elif chat.audioUrl:
            export_lines.append(f"{timestamp} - {chat.senderId} {section_label}: [AUDIO MESSAGE] {chat.audioUrl}")
        else:
            export_lines.append(f"{timestamp} - {chat.senderId} {section_label}: {chat.message}")

    logger.info(f"Exported {len(chats)} chats for section: {section or 'ALL'}")
    return {"export": "\n".join(export_lines), "total": len(chats)}

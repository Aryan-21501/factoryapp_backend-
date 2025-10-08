# app/models/chat.py
from sqlalchemy import Column, String, Text, DateTime, Boolean
import uuid
from datetime import datetime
from app.db import Base


def generate_uuid():
    return str(uuid.uuid4())


class Chat(Base):
    __tablename__ = "chats"
    id = Column(String(36), primary_key=True, default=generate_uuid)
    senderId = Column(String(100), nullable=False)  # username of sender
    section = Column(String(100), nullable=False)  # which section/department
    message = Column(Text)  # text message (empty for audio-only)
    audioUrl = Column(String(500))  # path/URL to audio file
    timestamp = Column(DateTime, default=datetime.utcnow)
    universal = Column(Boolean, default=False)  # if true, visible to all sections
    isSent = Column(Boolean, default=True)  # always True for server messages

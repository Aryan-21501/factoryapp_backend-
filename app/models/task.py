from sqlalchemy import Column, String, Text, DateTime, Integer, Boolean
from sqlalchemy.orm import relationship
import uuid
from app.db import Base


def generate_uuid():
    return str(uuid.uuid4())


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = {"extend_existing": True}
    id = Column(String(36), primary_key=True, default=generate_uuid)
    title = Column(String(255), nullable=False)
    description = Column(Text)
    section = Column(String(100))
    assignedTo = Column(String(100))
    assignedBy = Column(String(100))
    assignedDate = Column(DateTime)
    startedAt = Column(DateTime)
    completedAt = Column(DateTime)
    status = Column(Integer, nullable=False, default=0)
    criteria = Column(Text)
    createdBy = Column(String(100))
    estimatedCompletionTime = Column(String(50))
    isDaily = Column(Boolean, nullable=False, default=False)
    shiftFrequency = Column(String(50), default='Per Batch')   # NEW COLUMN
    frequencyType = Column(Integer, nullable=False, default=1)  # NEW COLUMN
    subtasks = relationship("Subtask", back_populates="task", cascade="all, delete-orphan")


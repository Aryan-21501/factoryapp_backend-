from sqlalchemy import Column, String, Text, DateTime, Integer, ForeignKey
from sqlalchemy.orm import relationship
import uuid
from app.db import Base


def generate_uuid():
    return str(uuid.uuid4())


class Subtask(Base):
    __tablename__ = "subtasks"
    id = Column(String(36), primary_key=True, default=generate_uuid)
    taskId = Column(String(36), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text)
    startedAt = Column(DateTime)
    completedAt = Column(DateTime)
    status = Column(Integer, nullable=False, default=0)

    task = relationship("Task", back_populates="subtasks")

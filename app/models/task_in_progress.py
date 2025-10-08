from sqlalchemy import Column, Integer, String, DateTime, Text
from sqlalchemy.ext.declarative import declarative_base
from datetime import datetime

Base = declarative_base()


class TaskInProgress(Base):
    __tablename__ = 'task_in_progress'

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(String(255), nullable=False, index=True)
    task_title = Column(String(500), nullable=False)
    task_description = Column(Text, nullable=True)
    section = Column(String(100), nullable=False, index=True)
    assigned_to = Column(String(255), nullable=True)
    started_by = Column(String(255), nullable=False, index=True)
    assigned_date = Column(DateTime, nullable=True)
    started_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    # Additional metadata for analytics
    estimated_completion_time = Column(String(50), nullable=True)
    task_criteria = Column(Text, nullable=True)
    shift_frequency = Column(String(50), nullable=True)
    frequency_type = Column(Integer, nullable=True)
    is_daily_task = Column(Integer, default=0)

    # Analytics fields
    elapsed_time_minutes = Column(Integer, nullable=True)  # Calculated on completion

    def __repr__(self):
        return f"<TaskInProgress(id={self.id}, task_id={self.task_id}, started_by={self.started_by})>"

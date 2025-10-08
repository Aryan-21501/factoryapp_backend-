from sqlalchemy import Column, Integer, String, DateTime, Text, Float
from datetime import datetime
from app.db import Base


class TaskCompletion(Base):
    __tablename__ = 'task_completion'

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(String(255), nullable=False, index=True)
    task_title = Column(String(500), nullable=False)
    task_description = Column(Text, nullable=True)
    section = Column(String(100), nullable=False, index=True)
    assigned_to = Column(String(255), nullable=True)
    completed_by = Column(String(255), nullable=False, index=True)
    assigned_date = Column(DateTime, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)

    estimated_completion_time = Column(String(50), nullable=True)
    task_criteria = Column(Text, nullable=True)
    completion_notes = Column(Text, nullable=True)

    # Metrics
    total_time_taken_minutes = Column(Integer, nullable=True)
    efficiency_percentage = Column(Float, nullable=True)
    is_on_time = Column(Integer, default=1)
    is_daily_task = Column(Integer, default=0)

    # ✅ NEW: Soft delete fields
    is_deleted = Column(Integer, default=0, index=True)  # 0 = active, 1 = deleted
    deleted_at = Column(DateTime, nullable=True)
    deleted_by = Column(String(255), nullable=True)
    deletion_reason = Column(Text, nullable=True)

    def calculate_metrics(self):
        if self.started_at and self.completed_at:
            time_taken = (self.completed_at - self.started_at).total_seconds() / 60
            self.total_time_taken_minutes = int(time_taken)

            if self.estimated_completion_time:
                try:
                    estimated = int(self.estimated_completion_time)
                    if estimated > 0:
                        self.efficiency_percentage = round((estimated / time_taken) * 100, 2)
                        self.is_on_time = 1 if time_taken <= estimated else 0
                except:
                    pass

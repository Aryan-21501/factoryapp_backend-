import logging
from fastapi import APIRouter, Depends, HTTPException, Response, Request

from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from typing import Optional
from pydantic import BaseModel
from openpyxl import load_workbook, Workbook
import os
import io

from app.db import SessionLocal
from app.models.task import Task
from app.models.subtask import Subtask
from app.models.task_in_progress import TaskInProgress
from app.models.user import User
from app.models.task_completion import TaskCompletion
from app.security import auth_required

# Setup logging
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
log_dir = os.path.join(BASE_DIR, "logs")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "tasks.log")
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s in %(module)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=5)
    ]
)
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tasks", tags=["tasks"])


# DB dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Serializers
def serialize_task(t: Task):
    # Always prefer lowercase columns; camelCase is a fallback alias only
    shift_frequency = getattr(t, 'shiftfrequency', getattr(t, 'shiftFrequency', 'Per Batch'))  # TEXT
    frequency_type = getattr(t, 'frequencytype', getattr(t, 'frequencyType', 1))  # NUMBER
    return {
        "id": str(t.id),
        "title": t.title,
        "description": t.description,
        "section": t.section,
        "assignedTo": t.assignedTo,
        "assignedBy": t.assignedBy,
        "assignedDate": t.assignedDate,
        "startedAt": t.startedAt,
        "completedAt": t.completedAt,
        "status": t.status,
        "criteria": t.criteria,
        "createdBy": t.createdBy,
        "estimatedCompletionTime": t.estimatedCompletionTime,
        "isDaily": t.isDaily,
        "shiftFrequency": shift_frequency,
        "frequencyType": frequency_type,
    }


def serialize_subtask(s: Subtask):
    return {
        "id": str(s.id),
        "taskId": str(s.taskId),
        "title": s.title,
        "description": s.description,
        "startedAt": s.startedAt,
        "completedAt": s.completedAt,
        "status": s.status,
    }


# Request models
class TaskCreateRequest(BaseModel):
    title: str
    description: Optional[str] = ""
    section: Optional[str] = None
    assignedTo: Optional[str] = None
    assignedBy: Optional[str] = None
    criteria: Optional[str] = ""
    estimatedCompletionTime: Optional[str] = None
    isDaily: Optional[bool] = False
    shiftFrequency: Optional[str] = "Per Batch"
    frequencyType: Optional[int] = 1


class SubtaskCreateRequest(BaseModel):
    title: str
    description: Optional[str] = ""


# Helpers
def _get_current_batch_times(current_time, section):
    if section and section.upper() == "LU":
        if 8 <= current_time.hour < 20:
            start = current_time.replace(hour=8, minute=0, second=0, microsecond=0)
            end = current_time.replace(hour=20, minute=0, second=0, microsecond=0)
        else:
            if current_time.hour >= 20:
                start = current_time.replace(hour=20, minute=0, second=0, microsecond=0)
                end = (current_time + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
            else:
                start = (current_time - timedelta(days=1)).replace(hour=20, minute=0, second=0, microsecond=0)
                end = current_time.replace(hour=8, minute=0, second=0, microsecond=0)
    else:
        if 6 <= current_time.hour < 18:
            start = current_time.replace(hour=6, minute=0, second=0, microsecond=0)
            end = current_time.replace(hour=18, minute=0, second=0, microsecond=0)
        else:
            if current_time.hour >= 18:
                start = current_time.replace(hour=18, minute=0, second=0, microsecond=0)
                end = (current_time + timedelta(days=1)).replace(hour=6, minute=0, second=0, microsecond=0)
            else:
                start = (current_time - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
                end = current_time.replace(hour=6, minute=0, second=0, microsecond=0)
    return start, end


def _get_completions_in_current_period(db, task_id, frequency_type_text, user, section):
    now = datetime.utcnow()
    ftxt = str(frequency_type_text).lower()
    if ftxt == "daily":
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_day = start_of_day + timedelta(days=1)
        return db.query(TaskCompletion).filter(
            TaskCompletion.task_id == task_id,
            TaskCompletion.completed_by == user,
            TaskCompletion.completed_at >= start_of_day,
            TaskCompletion.completed_at < end_of_day
        ).count()
    elif ftxt in ["per batch", "batch"]:
        start_time, end_time = _get_current_batch_times(now, section)
        return db.query(TaskCompletion).filter(
            TaskCompletion.task_id == task_id,
            TaskCompletion.completed_by == user,
            TaskCompletion.completed_at >= start_time,
            TaskCompletion.completed_at < end_time
        ).count()
    return 0


def _should_mark_task_done(db, task_id, frequency_type_text, shift_frequency_num, user, section):
    now = datetime.utcnow()
    ftxt = str(frequency_type_text).lower()
    if ftxt == "daily":
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_day = start_of_day + timedelta(days=1)
        completions_today = db.query(TaskCompletion).filter(
            TaskCompletion.task_id == task_id,
            TaskCompletion.completed_by == user,
            TaskCompletion.completed_at >= start_of_day,
            TaskCompletion.completed_at < end_of_day
        ).count()
        return completions_today >= shift_frequency_num
    elif ftxt in ["per batch", "batch"]:
        start_time, end_time = _get_current_batch_times(now, section)
        completions_current_batch = db.query(TaskCompletion).filter(
            TaskCompletion.task_id == task_id,
            TaskCompletion.completed_by == user,
            TaskCompletion.completed_at >= start_time,
            TaskCompletion.completed_at < end_time
        ).count()
        return completions_current_batch >= shift_frequency_num
    return True


# Routes
@router.post("/")
def create_task(body: TaskCreateRequest, user=Depends(auth_required), db: Session = Depends(get_db)):
    t = Task(
        title=body.title,
        description=body.description or "",
        section=body.section,
        assignedTo=body.assignedTo,
        assignedBy=body.assignedBy or user["username"],
        assignedDate=datetime.utcnow(),
        status=0,
        criteria=body.criteria or "",
        createdBy=user["username"],
        estimatedCompletionTime=body.estimatedCompletionTime,
        isDaily=body.isDaily,
        # Persist into lowercase DB columns
        shiftfrequency=body.shiftFrequency or "Per Batch",
        frequencytype=body.frequencyType or 1,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    logger.info(f"Task created: {t.title} by {user['username']}")
    return {"task": serialize_task(t)}


@router.get("/{task_id}/progress")
def get_task_progress(task_id: str, user=Depends(auth_required), db: Session = Depends(get_db)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "Task not found")

    frequency_type = getattr(task, 'shiftfrequency', getattr(task, 'shiftFrequency', 'Per Batch'))  # TEXT
    shift_frequency = getattr(task, 'frequencytype', getattr(task, 'frequencyType', 1))  # NUMBER

    current_completions = _get_completions_in_current_period(
        db, task_id, frequency_type, user["username"], task.section
    )

    remaining = max(0, shift_frequency - current_completions)
    is_max_completed = current_completions >= shift_frequency

    return {
        "task_id": task_id,
        "completed_count": current_completions,
        "total_required": shift_frequency,
        "remaining": remaining,
        "progress_text": f"{current_completions}/{shift_frequency}",
        "is_max_completed": is_max_completed,
        "status": "MAX COMPLETED" if is_max_completed else f"{current_completions}/{shift_frequency} completed"
    }


@router.get("/")
def list_tasks(section: Optional[str] = None, user=Depends(auth_required), db: Session = Depends(get_db)):
    if section and section.lower() == "management":
        tasks = db.query(Task).filter(Task.section != "Management").order_by(Task.assignedDate.desc()).all()
    else:
        q = db.query(Task)
        if section:
            q = q.filter(Task.section == section)
        tasks = q.order_by(Task.assignedDate.desc()).all()

    tasks_with_progress = []
    for t in tasks:
        task_data = serialize_task(t)

        frequency_type = getattr(t, 'shiftfrequency', getattr(t, 'shiftFrequency', 'Per Batch'))  # TEXT
        shift_frequency = getattr(t, 'frequencytype', getattr(t, 'frequencyType', 1))  # NUMBER

        current_completions = _get_completions_in_current_period(
            db, t.id, frequency_type, user["username"], t.section
        )

        task_data['completed_count'] = current_completions
        task_data['total_required'] = shift_frequency
        task_data['progress_text'] = f"{current_completions}/{shift_frequency}"
        task_data['is_max_completed'] = current_completions >= shift_frequency

        tasks_with_progress.append(task_data)

    return {"tasks": tasks_with_progress}


@router.put("/{task_id}/start")
def start_task(task_id: str, user=Depends(auth_required), db: Session = Depends(get_db)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "Task not found")

    existing_in_progress = db.query(TaskInProgress).filter(
        TaskInProgress.task_id == task_id,
        TaskInProgress.started_by == user["username"]
    ).first()
    if existing_in_progress:
        raise HTTPException(400, "Task already in progress. Complete it first.")

    frequency_type = getattr(task, 'shiftfrequency', getattr(task, 'shiftFrequency', 'Per Batch'))  # TEXT
    shift_frequency = getattr(task, 'frequencytype', getattr(task, 'frequencyType', 1))  # NUMBER
    current_completions = _get_completions_in_current_period(
        db, task_id, frequency_type, user["username"], task.section
    )
    if current_completions >= shift_frequency:
        raise HTTPException(400, "Maximum completions for this period reached")

    # Update main task fields
    task.startedAt = datetime.utcnow()
    task.completedAt = None
    task.status = 0  # In progress

    # Create TaskInProgress record
    task_in_progress = TaskInProgress(
        task_id=task.id,
        task_title=task.title or "Unknown Task",
        task_description=task.description or "",
        section=task.section or "Unknown",
        assigned_to=task.assignedTo,
        started_by=user["username"],
        assigned_date=task.assignedDate,
        started_at=datetime.utcnow(),
        estimated_completion_time=task.estimatedCompletionTime,
        shift_frequency=frequency_type,
        frequency_type=shift_frequency,
        is_daily_task=1 if str(frequency_type).lower() == 'daily' else 0,
        task_criteria=task.criteria or ""
    )

    db.add(task_in_progress)
    db.commit()
    db.refresh(task)
    db.refresh(task_in_progress)

    return {
        "message": "Task started successfully",
        "task": serialize_task(task),
        "in_progress_id": task_in_progress.id,
        "started_at": task_in_progress.started_at.isoformat()
    }


@router.put("/{task_id}/complete")
def complete_task(task_id: str, user=Depends(auth_required), db: Session = Depends(get_db)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "Task not found")

    task_in_progress = db.query(TaskInProgress).filter(
        TaskInProgress.task_id == task_id,
        TaskInProgress.started_by == user["username"]
    ).first()
    if not task_in_progress:
        raise HTTPException(400, "Task was not started. Start the task first.")

    pending = db.query(Subtask).filter(Subtask.taskId == task_id, Subtask.status != 1).count() > 0
    if pending:
        raise HTTPException(400, "All subtasks must be completed first")

    completion_time = datetime.utcnow()

    # Create TaskCompletion record
    task_completion = TaskCompletion(
        task_id=task.id,
        task_title=task.title or "Unknown Task",
        task_description=task.description or "",
        section=task.section or "Unknown",
        assigned_to=task.assignedTo,
        completed_by=user["username"],
        assigned_date=task.assignedDate,
        started_at=task_in_progress.started_at,
        completed_at=completion_time,
        estimated_completion_time=task.estimatedCompletionTime,
        is_daily_task=1 if getattr(task, 'shiftfrequency',
                                   getattr(task, 'shiftFrequency', '')).lower() == 'daily' else 0,
        task_criteria=task.criteria or "",
        completion_notes=None,
    )
    try:
        task_completion.calculate_metrics()
    except Exception as e:
        logger.warning(f"Error calculating metrics for TaskCompletion: {e}")

    db.add(task_completion)
    db.flush()

    # Remove from TaskInProgress
    db.delete(task_in_progress)

    # Update task status by current period rules
    frequency_type = getattr(task, 'shiftfrequency', getattr(task, 'shiftFrequency', 'Per Batch'))  # TEXT
    shift_frequency = getattr(task, 'frequencytype', getattr(task, 'frequencyType', 1))  # NUMBER
    current_completions = _get_completions_in_current_period(
        db, task_id, frequency_type, user["username"], task.section
    )
    should_mark_done = _should_mark_task_done(
        db, task_id, frequency_type, shift_frequency, user["username"], task.section
    )

    if should_mark_done:
        task.status = 1
        task.completedAt = completion_time
    else:
        task.status = 0
        task.completedAt = None
        task.startedAt = None

    db.commit()

    return {
        "message": "Task completed successfully",
        "task": serialize_task(task),
        "completion_time": completion_time.isoformat(),
        "is_done_for_period": should_mark_done,
        "completions_count": current_completions + 1,
        "total_required": shift_frequency,
        "remaining": max(0, shift_frequency - (current_completions + 1))
    }


# ✅ NEW: Get task status with remaining count
@router.get("/{task_id}/status")
def get_task_status(task_id: str, user=Depends(auth_required), db: Session = Depends(get_db)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "Task not found")

    frequency = task.frequencytype

    total_completed = db.query(TaskCompletion).filter(
        TaskCompletion.task_id == task_id,
        TaskCompletion.completed_by == user["username"],
        TaskCompletion.completed_at.isnot(None)
    ).count()

    can_complete_more = total_completed < frequency

    return {
        "task_id": task_id,
        "status": "completed" if not can_complete_more else "available",
        "frequency_type": frequency,
        "completions_done": total_completed,
        "remaining": max(0, frequency - total_completed),
        "can_complete_more": can_complete_more
    }


# ✅ NEW: Get completions endpoint
@router.get("/completions")
def get_task_completions(
        section: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        limit: int = 100,
        user=Depends(auth_required),
        db: Session = Depends(get_db),
):
    """Get task completion history"""
    query = db.query(TaskCompletion)

    # Filter by current user (security)
    query = query.filter(TaskCompletion.completed_by == user["username"])

    if section:
        query = query.filter(TaskCompletion.section == section)

    if date_from:
        try:
            date_from_dt = datetime.fromisoformat(date_from.replace('Z', '+00:00'))
            query = query.filter(TaskCompletion.completed_at >= date_from_dt)
        except:
            pass

    if date_to:
        try:
            date_to_dt = datetime.fromisoformat(date_to.replace('Z', '+00:00'))
            query = query.filter(TaskCompletion.completed_at <= date_to_dt)
        except:
            pass

    completions = query.order_by(TaskCompletion.completed_at.desc()).limit(limit).all()
    print(f"📊 Found {len(completions)} completions for user {user['username']} in section {section}")

    return {
        "completions": [
            {
                "id": str(c.id),
                "task_id": c.task_id,
                "task_title": c.task_title,
                "task_description": c.task_description,
                "section": c.section,
                "assigned_to": c.assigned_to,
                "completed_by": c.completed_by,
                "completed_at": c.completed_at.isoformat() if c.completed_at else None,
                "total_time_taken_minutes": getattr(c, 'total_time_taken_minutes', None),
                "efficiency_percentage": getattr(c, 'efficiency_percentage', None),
            }
            for c in completions
        ]
    }


@router.delete("/completions/{completion_id}")
def delete_completion_by_id(
        completion_id: str,
        request: Request,  # ✅ Change from Query to Request
        user=Depends(auth_required),
        db: Session = Depends(get_db)
):
    """
    Soft delete a task completion record (marks as deleted, keeps record in DB)
    - Decreases completion count (3/5 → 2/5)
    - Reverts task to pending/available if under threshold
    - Maintains audit trail with deletion reason
    """
    # ✅ Read reason manually from query params
    reason = request.query_params.get('reason', 'No reason provided')

    logger.info(f"Soft deleting completion: {completion_id} by {user['username']}, reason: {reason}")

    try:
        # Check authorization (only owner/supervisor can delete)
        if user['role'] not in ['OWNER', 'SUPERVISOR']:
            raise HTTPException(403, "Only owners and supervisors can delete completions")

        # Find the ACTIVE completion record
        completion = db.query(TaskCompletion).filter(
            TaskCompletion.id == completion_id,
            TaskCompletion.is_deleted == 0  # Only active completions
        ).first()

        if not completion:
            logger.warning(f"Active completion record not found: {completion_id}")
            raise HTTPException(404, "Completion record not found or already deleted")

        task_id = completion.task_id
        section = completion.section
        completed_by = completion.completed_by

        # Get the task to check frequency requirements
        task = db.query(Task).filter(Task.id == task_id).first()
        if not task:
            raise HTTPException(404, f"Task {task_id} not found")

        # ✅ SOFT DELETE: Mark as deleted instead of removing
        completion.is_deleted = 1
        completion.deleted_at = datetime.utcnow()
        completion.deleted_by = user['username']
        completion.deletion_reason = reason

        # ✅ Count remaining ACTIVE completions in current period
        shift_frequency = task.shiftFrequency or "Per Batch"
        frequency_type = task.frequencyType or 1

        active_completions = _count_active_completions_in_period(
            db, task_id, shift_frequency, completed_by, section
        )

        # ✅ Update task status based on new completion count
        if active_completions < frequency_type:
            # Task should revert to available/pending
            task.status = 0
            task.completedAt = None
            logger.info(f"Task {task_id} reverted to AVAILABLE ({active_completions}/{frequency_type})")
            task_status = "available"
        else:
            # Task is still complete
            logger.info(f"Task {task_id} remains COMPLETED ({active_completions}/{frequency_type})")
            task_status = "completed"

        db.commit()

        logger.info(f"Completion {completion_id} soft-deleted successfully")

        return {
            "message": "Completion deleted successfully",
            "completion_id": completion_id,
            "task_id": task_id,
            "section": section,
            "deleted_by": user['username'],
            "deletion_reason": reason,
            # ✅ Return updated progress info
            "new_completion_count": active_completions,
            "total_required": frequency_type,
            "progress_text": f"{active_completions}/{frequency_type}",
            "task_status": task_status,
            "is_max_completed": active_completions >= frequency_type
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error soft-deleting completion: {e}")
        db.rollback()
        raise HTTPException(500, f"Failed to delete completion: {str(e)}")


# ✅ Helper function to count ACTIVE completions only (excludes deleted)
def _count_active_completions_in_period(db: Session, task_id: str, shift_frequency: str, user: str,
                                        section: str) -> int:
    """
    Count only NON-DELETED completions in the current period
    """
    now = datetime.utcnow()

    # Daily frequency
    if shift_frequency.lower() == "daily":
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_day = start_of_day + timedelta(days=1)

        count = db.query(TaskCompletion).filter(
            TaskCompletion.task_id == task_id,
            TaskCompletion.completed_by == user,
            TaskCompletion.completed_at >= start_of_day,
            TaskCompletion.completed_at < end_of_day,
            TaskCompletion.is_deleted == 0  # ✅ Only count active
        ).count()

        return count

    # Batch frequency
    elif "batch" in shift_frequency.lower() or shift_frequency.lower() == "per batch":
        batch_start, batch_end = _get_current_batch_times(now, section)

        count = db.query(TaskCompletion).filter(
            TaskCompletion.task_id == task_id,
            TaskCompletion.completed_by == user,
            TaskCompletion.completed_at >= batch_start,
            TaskCompletion.completed_at < batch_end,
            TaskCompletion.is_deleted == 0  # ✅ Only count active
        ).count()

        return count

    # For other frequencies, count all active completions
    else:
        count = db.query(TaskCompletion).filter(
            TaskCompletion.task_id == task_id,
            TaskCompletion.completed_by == user,
            TaskCompletion.is_deleted == 0
        ).count()

        return count


def _get_current_batch_times(current_time: datetime, section: str):
    """
    Calculate batch start and end times based on section
    """
    hour = current_time.hour

    if section.upper() == "LU":
        # LU section: 8am-8pm and 8pm-8am
        if 8 <= hour < 20:
            start = current_time.replace(hour=8, minute=0, second=0, microsecond=0)
            end = current_time.replace(hour=20, minute=0, second=0, microsecond=0)
        elif hour >= 20:
            start = current_time.replace(hour=20, minute=0, second=0, microsecond=0)
            end = (current_time + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
        else:
            start = (current_time - timedelta(days=1)).replace(hour=20, minute=0, second=0, microsecond=0)
            end = current_time.replace(hour=8, minute=0, second=0, microsecond=0)
    else:
        # Other sections: 6am-6pm and 6pm-6am
        if 6 <= hour < 18:
            start = current_time.replace(hour=6, minute=0, second=0, microsecond=0)
            end = current_time.replace(hour=18, minute=0, second=0, microsecond=0)
        elif hour >= 18:
            start = current_time.replace(hour=18, minute=0, second=0, microsecond=0)
            end = (current_time + timedelta(days=1)).replace(hour=6, minute=0, second=0, microsecond=0)
        else:
            start = (current_time - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
            end = current_time.replace(hour=6, minute=0, second=0, microsecond=0)

    return start, end


@router.get("/{task_id}/subtasks")
def get_subtasks(task_id: str, db: Session = Depends(get_db)):
    logger.info(f"Fetching subtasks for task_id: {task_id}")
    subs = db.query(Subtask).filter(Subtask.taskId == task_id).order_by(Subtask.startedAt.asc()).all()
    return {"subtasks": [serialize_subtask(s) for s in subs]}


@router.post("/{task_id}/subtasks")
def create_subtask(task_id: str, body: SubtaskCreateRequest, db: Session = Depends(get_db)):
    logger.info(f"Creating subtask for task_id: {task_id} with title: {body.title}")
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        logger.warning(f"Task not found for subtask creation: {task_id}")
        raise HTTPException(404, "Task not found")

    sub = Subtask(taskId=task_id, title=body.title, description=body.description or "", status=0)
    db.add(sub)
    db.commit()
    db.refresh(sub)
    logger.info(f"Subtask created with id: {sub.id}")
    return {"subtask": serialize_subtask(sub)}


@router.put("/subtasks/{sub_id}/complete")
def complete_subtask(sub_id: str, db: Session = Depends(get_db)):
    logger.info(f"Completing subtask with id: {sub_id}")
    sub = db.query(Subtask).filter(Subtask.id == sub_id).first()
    if not sub:
        logger.warning(f"Subtask not found for completion: {sub_id}")
        raise HTTPException(404, "Subtask not found")

    if not sub.startedAt:
        sub.startedAt = datetime.utcnow()

    sub.status = 1
    sub.completedAt = datetime.utcnow()
    db.commit()
    db.refresh(sub)
    logger.info(f"Subtask {sub_id} marked as complete")
    return {"subtask": serialize_subtask(sub)}


@router.put("/{task_id}/start")
def start_task(task_id: str, db: Session = Depends(get_db)):
    logger.info(f"Starting task with id: {task_id}")
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        logger.warning(f"Task not found to start: {task_id}")
        raise HTTPException(404, "Task not found")

    if not task.startedAt:
        task.startedAt = datetime.utcnow()
        task.status = 0

    db.commit()
    db.refresh(task)
    logger.info(f"Task {task_id} marked as started")
    return {"task": serialize_task(task)}


@router.get("/completion-summary")
def get_completion_summary(
        section: Optional[str] = None,
        db: Session = Depends(get_db),
):
    logger.info(f"Fetching completion summary for section: {section}")
    query = db.query(TaskCompletion)
    if section:
        query = query.filter(TaskCompletion.section == section)

    completions = query.all()
    total_completions = len(completions)
    avg_efficiency = 0

    if completions:
        efficiencies = [getattr(c, 'efficiency_percentage', 0) for c in completions if
                        hasattr(c, 'efficiency_percentage') and getattr(c, 'efficiency_percentage')]
        avg_efficiency = sum(efficiencies) / len(efficiencies) if efficiencies else 0

    logger.info(f"Completion summary: Total: {total_completions}, Avg Efficiency: {avg_efficiency:.2f}")
    return {
        "total_completions": total_completions,
        "average_efficiency": round(avg_efficiency, 2),
        "section": section,
    }


@router.get("/export-excel")
def export_excel(db: Session = Depends(get_db)):
    logger.info("Exporting tasks and subtasks to Excel")
    tasks = db.query(Task).order_by(Task.assignedDate.desc()).all()
    subs = db.query(Subtask).order_by(Subtask.startedAt.desc()).all()

    wb = Workbook()

    # Tasks sheet
    ws_tasks = wb.active
    ws_tasks.title = "Tasks"
    task_fields = [
        "id", "title", "description", "section", "assignedTo", "assignedBy",
        "assignedDate", "startedAt", "completedAt", "status", "criteria",
        "createdBy", "estimatedCompletionTime", "isDaily",
    ]
    ws_tasks.append(task_fields)

    for t in tasks:
        row = [
            str(t.id), t.title, t.description, t.section, t.assignedTo,
            t.assignedBy, t.assignedDate, t.startedAt, t.completedAt,
            t.status, t.criteria, t.createdBy, t.estimatedCompletionTime, t.isDaily,
        ]
        ws_tasks.append(row)

    # Subtasks sheet
    ws_subs = wb.create_sheet(title="Subtasks")
    sub_fields = ["id", "taskId", "title", "description", "startedAt", "completedAt", "status"]
    ws_subs.append(sub_fields)

    for s in subs:
        row = [str(s.id), str(s.taskId), s.title, s.description, s.startedAt, s.completedAt, s.status]
        ws_subs.append(row)

    stream = io.BytesIO()
    wb.save(stream)
    stream.seek(0)

    headers = {"Content-Disposition": 'attachment; filename="tasks_export.xlsx"'}
    logger.info("Tasks export generated successfully")
    return Response(
        content=stream.read(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers
    )


@router.get("/test")
def test():
    return {"status": "ok"}


# ================== IMPORT FROM EXCEL ==================
def import_tasks_from_excel_core(db: Session) -> dict:
    owners = db.query(User).filter(User.role == "OWNER").all()
    system_users = db.query(User).filter(User.role.in_(["OWNER", "SUPERVISOR"])).all()

    if not system_users or not owners:
        raise HTTPException(400, "Required users (OWNER or SUPERVISOR) not found in database.")

    created_by_user = owners[0].username
    user_index = 0

    DATA_DIR = os.path.join(os.getcwd(), "data")
    TASKS_XLSX = os.path.join(DATA_DIR, "daily task.xlsx")

    if not os.path.exists(TASKS_XLSX):
        raise HTTPException(404, f"{TASKS_XLSX} not found")

    created, skipped, sub_created = 0, 0, 0
    wb = load_workbook(TASKS_XLSX, data_only=True)

    MAIN_HEADERS = {
        "task code", "machine/system", "task description",
        "shift frequency", "frequency type", "estimatedcompletiontime"
    }
    HELPER_HEADERS = {
        "helper code", "assigned task", "machine/area", "area/equipment",
        "estimatedcompletiontime"
    }

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        section = sheet_name
        logger.info(f"Importing section: {section}")

        header_row_idx = None
        for r in range(1, min(11, ws.max_row + 1)):
            row_vals = [str(cell.value).strip() if cell.value else "" for cell in ws[r]]
            lower_vals = [v.lower() for v in row_vals]

            if any(h in lower_vals for h in MAIN_HEADERS.union(HELPER_HEADERS)):
                header_row_idx = r
                logger.info(f"Header row detected at {header_row_idx}: {row_vals}")
                break

        if header_row_idx is None:
            header_row_idx = 1
            logger.warning("No header detected, defaulting to row 1.")

        header_cells = ws[header_row_idx]
        headers = [str(cell.value).strip() if cell.value else "" for cell in header_cells]
        col_map = {h.strip().lower(): i for i, h in enumerate(headers) if h}

        logger.info(f"Extracted headers: {headers}")
        logger.debug(f"Column map: {col_map}")

        current_parent = None

        for i, row in enumerate(ws.iter_rows(min_row=header_row_idx + 1, values_only=True), start=header_row_idx + 1):
            if not any(row):
                logger.debug(f"Skipping empty row {i}")
                continue

            def get_by_lower(col_lower: str) -> str:
                idx = col_map.get(col_lower)
                if idx is not None and idx < len(row):
                    value = row[idx]
                    return str(value).strip() if value is not None else ""
                return ""

            task_code = get_by_lower("task code")
            task_desc = get_by_lower("task description")
            task_category = get_by_lower("task category")
            remarks = get_by_lower("remarks/notes")
            frequency_raw = get_by_lower("frequency")
            est_time = get_by_lower("estimated completion time") or get_by_lower("estimatedcompletiontime") or None
            shift_frequency_raw = get_by_lower("shift frequency") or "Per Batch"
            frequency_type_number = get_by_lower("frequency type") or get_by_lower(" frequency type") or "1"

            if not task_desc:
                logger.warning(f"Skipping row {i}: Missing task description")
                skipped += 1
                continue

            existing = db.query(Task).filter(Task.title == task_desc, Task.section == section).first()
            if existing:
                logger.info(f"Skipping duplicate task: {section}/{task_desc}")
                skipped += 1
                continue

            frequency_type_int = _parse_frequency_type(frequency_type_number)
            shift_frequency_str = _parse_shift_frequency(shift_frequency_raw)

            assigned_user = system_users[user_index % len(system_users)]
            user_index += 1

            desc_parts = []
            if task_desc:
                desc_parts.append(task_desc)
            if task_category:
                desc_parts.append(f"Category: {task_category}")
            if remarks:
                desc_parts.append(f"Remarks: {remarks}")
            if frequency_raw:
                desc_parts.append(f"Frequency: {frequency_raw}")
            desc = " | ".join(desc_parts)

            if task_code:  # Main task
                parent = Task(
                    title=task_desc.strip(),
                    description=desc or "No description",
                    section=section,
                    assignedTo=None,
                    assignedBy=assigned_user.username,
                    assignedDate=datetime.utcnow(),
                    status=0,
                    criteria="",
                    createdBy=created_by_user,
                    estimatedCompletionTime=est_time,
                    isDaily=(frequency_type_int == "daily" if frequency_type_int else False),
                    frequencytype=frequency_type_int,
                    shiftfrequency=shift_frequency_str,
                )
                db.add(parent)
                db.flush()
                current_parent = parent
                created += 1
                logger.info(
                    f"Task INSERTED: {section}/{task_desc.strip()} - {frequency_type_int} x{shift_frequency_str}")

            else:  # Subtask
                if current_parent:
                    sub = Subtask(
                        taskId=current_parent.id,
                        title=task_desc.strip(),
                        description=desc or "No description",
                        status=0,
                    )
                    db.add(sub)
                    sub_created += 1
                    logger.info(f"Subtask INSERTED under parent '{current_parent.title}': {task_desc.strip()}")
                else:
                    logger.warning(f"Skipping subtask at row {i}: no parent task found")
                    skipped += 1

            # Helper tasks handling skipped for brevity, but can also have similar logging updates

    db.commit()
    logger.info(f"IMPORT SUMMARY: Sections: {len(wb.sheetnames)}, "
                f"Imported: {created}, "
                f"Subtasks: {sub_created}, "
                f"Skipped: {skipped}")
    return {"imported": created, "subtasks": sub_created, "skipped": skipped}


@router.post("/import-from-excel")
def import_tasks_from_excel(db: Session = Depends(get_db)) -> dict:
    return import_tasks_from_excel_core(db)


# ✅ FREQUENCY PARSING FUNCTIONS
def _parse_shift_frequency(shift_frequency_text: str) -> str:
    freq_text = str(shift_frequency_text).lower().strip() if shift_frequency_text else ""

    if "daily" in freq_text:
        return "Daily"
    elif "batch" in freq_text:
        return "Per Batch"
    elif "hour" in freq_text:
        return "Per Batch"
    elif "continuous" in freq_text:
        return "Continuous"
    elif "needed" in freq_text:
        return "As Needed"
    elif "once" in freq_text:
        return "Once"
    else:
        return "Per Batch"


def _parse_frequency_type(frequency_type_number) -> int:
    try:
        if frequency_type_number is not None:
            if isinstance(frequency_type_number, (int, float)):
                return int(frequency_type_number)
            elif str(frequency_type_number).strip().isdigit():
                return int(str(frequency_type_number).strip())
    except Exception as e:
        logger.error(f"Error parsing frequency type: {e}")
    return 1

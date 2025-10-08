# test_server.py - MINIMAL TEST SERVER
from fastapi import FastAPI, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.db import SessionLocal
from app.models.task import Task
import logging
import os


app = FastAPI()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class TaskCreateRequest(BaseModel):
    title: str
    shiftFrequency: str
    frequencyType: int


@app.post("test/create_task")
def create_task(body: TaskCreateRequest, db: Session = Depends(get_db)):
    print(f"Recevied task create request: {body}")


    task = Task(
        title=body.title,
        shiftFrequency=body.shiftFrequency,
        frequencyType=body.frequencyType,
        section=None,
        assignedTo=None,
        assignedBy=None,
        assignedDate=None,
        status=0,
        criteria=None,
        createdBy="TestUser",
        estimatedCompletionTime=None,
        despriction="Test Task for shiftfrequency and frequencytupe",
        isDaily=None,
    )
    db.add(task)
    db.commit()
    db.refresh(task)



    print(f"Task stored: id={task.id}, shiftfrequency={task.shiftfrequency}, frequecytype={task.frequencytype}")            
    return {
                "id": task.id,
                "title": task.title,
                "shiftfrequency" :task.shiftfrequency,
                "frequecytype": task.frequencytype
    }

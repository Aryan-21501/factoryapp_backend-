import uuid
from sqlalchemy import Column, String, Enum, Integer
from app.db import Base


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, autoincrement=True)  # Use string IDs
    username = Column(String(100), unique=True, nullable=False)
    number = Column(String(20), nullable=False)
    role = Column(Enum("OWNER", "SUPERVISOR", "OPERATOR", "HELPER", "GUARD", name="user_roles"), default="OPERATOR")
    section = Column(String(100), default="General")
    status = Column(String(50), default="working")

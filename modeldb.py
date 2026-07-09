from sqlalchemy import Column, Integer, String, Text, DateTime, Float
from datetime import datetime
from db import Base

class User(Base):
    __tablename__ = "user"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, index=True)
    session_id = Column(String, index=True)

    name = Column(String, index=True)
    stage = Column(String, default="greeting")

    goal = Column(String)
    age = Column(String)
    gender = Column(String)
    height = Column(String)
    weight = Column(String)
    activity_level = Column(String)
    diet_preference = Column(String)

    workout_experience = Column(String)
    available_time = Column(String)

    food_allergies = Column(String)
    meal_frequency = Column(String)
    preferred_cuisine = Column(String)
    workout_location = Column(String)   # gym / home
    wake_up_time = Column(String)
    sleep_time = Column(String)

    additional_details = Column(String)


class Plan(Base):
    __tablename__ = "plan"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, index=True)
    name = Column(String, index=True)
    session_id = Column(String, index=True)
    plan_text = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)


class ProgressLog(Base):
    """Stores daily weight check-in entries for the Weekly Progress Tracker."""
    __tablename__ = "progress_log"

    id         = Column(Integer, primary_key=True, index=True)
    user_id    = Column(String, index=True)
    date       = Column(String, index=True)   # YYYY-MM-DD string for easy querying
    weight     = Column(Float)                # weight in kg
    note       = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
from sqlalchemy import Column, Integer, String, Text, DateTime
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

# from sqlalchemy import Column, Integer, String, Text, DateTime
# from datetime import datetime
# from db import Base

# class User(Base):
#     __tablename__ = "user"

#     id = Column(Integer, primary_key=True, index=True)
#     user_id = Column(String, index=True) # Persistent ID (e.g., email or random ID)
#     session_id = Column(String, index=True)
#     name = Column(String, index=True) 
#     stage = Column(String, default="greeting")
#     goal = Column(String)
#     age = Column(String)
#     gender = Column(String)
#     height = Column(String)
#     weight = Column(String)
#     activity_level = Column(String)
#     diet_preference = Column(String)
#     workout_experience = Column(String)
#     available_time = Column(String)
#     additional_details = Column(String) 

# class Plan(Base):
#     __tablename__ = "plan"

#     id = Column(Integer, primary_key=True, index=True)
#     user_id = Column(String, index=True) # Linked to the persistent ID
#     name = Column(String, index=True) 
#     session_id = Column(String, index=True)
#     plan_text = Column(Text)
#     created_at = Column(DateTime, default=datetime.utcnow)
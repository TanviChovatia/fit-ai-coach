from sqlalchemy.orm import Session
from modeldb import User, Plan

def create_or_update_user(db: Session, session_id: str, user_id: str, profile: dict):
    """Find user by stable user_id (email) and update, or create if new."""
    user = db.query(User).filter(User.user_id == user_id).first()
    if user:
        user.session_id = session_id
        for key, value in profile.items():
            if value: setattr(user, key, value)
    else:
        user = User(session_id=session_id, user_id=user_id, **profile)
        db.add(user)
    db.commit()
    db.refresh(user)
    return user

def get_user(db: Session, session_id: str):
    return db.query(User).filter(User.session_id == session_id).first()

def save_plan(db: Session, session_id: str, user_id: str, plan_text: str, name: str):
    """Save a new plan entry. Each generation creates a new record (full history kept)."""
    plan = Plan(session_id=session_id, user_id=user_id, plan_text=plan_text, name=name)
    db.add(plan)
    db.commit()
    return plan

def get_latest_plan_by_identity(db: Session, user_id: str, name: str):
    """Fetch the most recent plan for this user by both user_id and name."""
    if not name or not user_id: return None
    return (
        db.query(Plan)
        .filter(Plan.user_id == user_id, Plan.name == name)
        .order_by(Plan.created_at.desc())
        .first()
    )
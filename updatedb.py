from sqlalchemy.orm import Session
from modeldb import User, Plan, ProgressLog

# FIX: use sentinel to distinguish "not provided" from intentional None/clear
_UNSET = object()

def create_or_update_user(db: Session, session_id: str, user_id: str, profile: dict):
    """
    Find user by stable user_id (email) and update, or create if new.

    FIX: fields explicitly set to None in profile dict now CLEAR the DB column.
    Previously, None values were silently skipped — this broke goal clearing
    for returning users who want a new goal, and prevented stage resets.

    Rule:
      - Key missing from dict  → don't touch that column
      - Key present, value=""  → skip (empty string, probably accidental)
      - Key present, value=None → SET column to None (intentional clear)
      - Key present, value=x   → SET column to x
    """
    user = db.query(User).filter(User.user_id == user_id).first()
    if user:
        user.session_id = session_id
        for key, value in profile.items():
            if value == "":
                continue          # skip empty strings — accidental
            # None is allowed — it clears the column intentionally
            setattr(user, key, value)
    else:
        # On creation, filter out None values so defaults apply
        clean = {k: v for k, v in profile.items() if v is not None and v != ""}
        user = User(session_id=session_id, user_id=user_id, **clean)
        db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_user(db: Session, user_id: str):
    """Fetch user by persistent user_id (email)."""
    return db.query(User).filter(User.user_id == user_id).first()


def save_plan(db: Session, session_id: str, user_id: str, plan_text: str, name: str):
    """Save a new plan entry. Each generation creates a new record (full history kept)."""
    plan = Plan(session_id=session_id, user_id=user_id, plan_text=plan_text, name=name)
    db.add(plan)
    db.commit()
    return plan


def get_latest_plan_by_identity(db: Session, user_id: str, name: str):
    """Fetch the most recent plan for this user by both user_id and name."""
    if not name or not user_id:
        return None
    return (
        db.query(Plan)
        .filter(Plan.user_id == user_id, Plan.name == name)
        .order_by(Plan.created_at.desc())
        .first()
    )


def get_all_plans_by_user(db: Session, user_id: str):
    """Fetch all plans for a user, newest first — used by the Plan History tab."""
    return (
        db.query(Plan)
        .filter(Plan.user_id == user_id)
        .order_by(Plan.created_at.desc())
        .all()
    )


def log_progress_entry(db: Session, user_id: str, date: str, weight: float, note: str = ""):
    """
    Upsert a daily progress entry.
    If an entry for this user+date already exists, overwrite it.
    Otherwise create a new record.
    """
    entry = db.query(ProgressLog).filter(
        ProgressLog.user_id == user_id,
        ProgressLog.date == date
    ).first()
    if entry:
        entry.weight = weight
        entry.note   = note
    else:
        entry = ProgressLog(user_id=user_id, date=date, weight=weight, note=note)
        db.add(entry)
    db.commit()
    return entry


def get_progress_entries(db: Session, user_id: str):
    """Fetch all progress log entries for a user, sorted chronologically."""
    return (
        db.query(ProgressLog)
        .filter(ProgressLog.user_id == user_id)
        .order_by(ProgressLog.date.asc())
        .all()
    )
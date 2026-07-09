from pydantic import BaseModel

class ChatRequest(BaseModel):
    user_id: str       # Email — unique per user
    session_id: str
    message: str
    is_returning: bool = False  # True when UI detected an existing user from DB

class ChatResponse(BaseModel):
    reply: str
    is_plan: bool = False

class GroceryRequest(BaseModel):
    """Request body for the /generate_grocery_list endpoint."""
    plan_text: str
    user_name: str = "User"

class ProgressRequest(BaseModel):
    """Request body for the /log_progress endpoint."""
    user_id: str
    date: str        # YYYY-MM-DD
    weight: float    # kg
    note: str = ""
from pydantic import BaseModel

class ChatRequest(BaseModel):
    user_id: str       # Email — unique per user
    session_id: str
    message: str
    is_returning: bool = False  # True when UI detected an existing user from DB

class ChatResponse(BaseModel):
    reply: str
    is_plan: bool = False
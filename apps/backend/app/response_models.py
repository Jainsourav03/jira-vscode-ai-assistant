from typing import Optional
from pydantic import BaseModel
from app.models import JiraTicketEvent, StructuredTicketSummary


class MockTicketResponse(BaseModel):
    broadcast_attempted: bool
    connected_clients: int
    ticket_event: JiraTicketEvent

# Response Model

class DeveloperContextResponse(BaseModel):
    success: bool
    message: str
    ticketKey: str
    submittedAt: str


class AiAnalyzeResponse(BaseModel):
    success: bool
    ticketKey: str
    structured: StructuredTicketSummary
    analysis: str
    provider: str
    model: str
    createdAt: Optional[str] = None
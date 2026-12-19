"""HTTP contract of README:139-167. Unknown request fields are ignored; every response field is always sent."""
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

# PostgreSQL refuses NUL characters: without this, a message holding one would escape the logs.
Text = Annotated[str, AfterValidator(lambda s: s.replace("\x00", ""))]


class Request(BaseModel):
    model_config = ConfigDict(extra="ignore")


class User(Request):
    """Simulated SSO: the only trusted source of identity and role."""
    employee_id: int
    role: Literal["employee", "manager", "hr_admin"]


class ChatRequest(Request):
    session_id: Text
    user: User
    message: Text


class FeedbackRequest(Request):
    session_id: Text
    user: User
    message_id: Text | None = None
    rating: int | None = None
    correction: Text | None = None


class SqlResult(BaseModel):
    columns: list[str]
    rows: list[list[Any]] = Field(max_length=200)


class Source(BaseModel):
    source_id: str          # path relative to data/sharepoint/
    locator: str
    snippet: str


class Retrieved(BaseModel):
    source_id: str
    chunk_id: str
    score: float


class ChatResponse(BaseModel):
    answer: str
    refused: bool = False
    needs_clarification: bool = False
    sql: str | None = None
    # null when no SQL ran. An empty result ({"rows": []}) means "the query found nobody".
    sql_result: SqlResult | None = None
    sources: list[Source] = []
    retrieved: list[Retrieved] = Field(default=[], max_length=10)
    rewritten_question: str
    message_id: UUID


class FeedbackResponse(BaseModel):
    ok: bool

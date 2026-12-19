"""Question -> result. A stub for now: router, NL2SQL, RAG and guardrails plug in here."""
from dataclasses import dataclass, field

from api.contract import ChatRequest, Retrieved, Source, SqlResult


@dataclass
class Result:
    answer: str
    rewritten_question: str
    route: str
    refused: bool = False
    needs_clarification: bool = False
    sql: str | None = None
    sql_result: SqlResult | None = None
    sources: list[Source] = field(default_factory=list)
    retrieved: list[Retrieved] = field(default_factory=list)
    guardrail_decisions: list[dict] = field(default_factory=list)
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    failure: str | None = None      # logged, never sent to the user


def answer(req: ChatRequest) -> Result:
    return Result(answer="Cette fonction n'est pas encore disponible.",
                  rewritten_question=req.message, route="stub")

"""Learning from feedback: a correction becomes a definition that later questions can use, if it passes every filter.

handle_feedback(payload, user)          called by POST /feedback
get_learned_knowledge(question, user)   called before each SQL generation
judge(text, user)                       the decision alone, without writing anything
"""

from learning.service import handle_feedback, judge
from learning.store import get_learned_knowledge

__all__ = ["get_learned_knowledge", "handle_feedback", "judge"]

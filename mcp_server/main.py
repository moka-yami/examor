from datetime import date
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, ValidationError

from backend import BackendError, read_backend


mcp = FastMCP('Examor')
read_only = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


class LearningStats(BaseModel):
	note_id: int
	as_of: date
	total: int
	unlearned: int
	today: int
	overdue: int


class DueQuestion(BaseModel):
	id: int
	content: str
	question_type: str | None
	push_date: date
	status: Literal['overdue', 'today']


class DueQuestions(BaseModel):
	note_id: int
	as_of: date
	limit: int
	questions: list[DueQuestion]


@mcp.tool(annotations=read_only, structured_output=True)
async def get_learning_stats(note_id: Annotated[int, Field(gt=0)]) -> LearningStats:
	"""Return current learning counts for one note without changing its state."""
	data = await read_backend(f'/mcp/v1/notes/{note_id}/stats')
	try:
		return LearningStats.model_validate(data)
	except ValidationError:
		raise BackendError('Invalid backend response') from None


@mcp.tool(annotations=read_only, structured_output=True)
async def get_due_questions(
	note_id: Annotated[int, Field(gt=0)],
	limit: Annotated[int, Field(ge=1, le=50)] = 10,
) -> DueQuestions:
	"""Return overdue and today's questions ordered by due date and ID."""
	data = await read_backend(f'/mcp/v1/notes/{note_id}/due-questions', {'limit': limit})
	try:
		return DueQuestions.model_validate(data)
	except ValidationError:
		raise BackendError('Invalid backend response') from None


if __name__ == '__main__':
	mcp.run(transport='stdio')

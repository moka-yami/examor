import os
import secrets
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from db_services import mcp as mcp_db


bearer = HTTPBearer(auto_error=False)


def require_mcp_token(credentials: HTTPAuthorizationCredentials = Security(bearer)):
	token = os.environ.get('EXAMOR_MCP_TOKEN', '')
	if not token:
		raise HTTPException(status_code=503, detail='MCP API is not configured')
	if credentials is None or not secrets.compare_digest(credentials.credentials.encode(), token.encode()):
		raise HTTPException(status_code=401, detail='Invalid MCP token', headers={'WWW-Authenticate': 'Bearer'})


router = APIRouter(prefix='/mcp/v1', dependencies=[Depends(require_mcp_token)])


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


def _get_stats_or_404(note_id: int, today: date):
	stats = mcp_db.get_stats(note_id, today)
	if stats is None:
		raise HTTPException(status_code=404, detail='Note not found')
	return stats


@router.get('/notes/{note_id}/stats', response_model=LearningStats)
def get_learning_stats(note_id: int = Path(..., gt=0)):
	today = date.today()
	return {'note_id': note_id, 'as_of': today, **_get_stats_or_404(note_id, today)}


@router.get('/notes/{note_id}/due-questions', response_model=DueQuestions)
def get_due_questions(note_id: int = Path(..., gt=0), limit: int = Query(10, ge=1, le=50)):
	today = date.today()
	_get_stats_or_404(note_id, today)
	questions = mcp_db.get_due_questions(note_id, today, limit)
	return {
		'note_id': note_id,
		'as_of': today,
		'limit': limit,
		'questions': [
			{**question, 'status': 'overdue' if question['push_date'] < today else 'today'}
			for question in questions
		],
	}

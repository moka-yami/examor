import datetime
import os
import unittest
from unittest.mock import patch

import httpx

from main import app


class McpApiTests(unittest.IsolatedAsyncioTestCase):
	async def asyncSetUp(self):
		self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test')
		self.env = patch.dict(os.environ, {'EXAMOR_MCP_TOKEN': 'test-token'})
		self.env.start()
		self.addCleanup(self.env.stop)

	async def asyncTearDown(self):
		await self.client.aclose()

	async def test_authentication_and_disabled_mode(self):
		with patch('apis.mcp.mcp_db.get_stats') as stats:
			self.assertEqual((await self.client.get('/mcp/v1/notes/1/stats')).status_code, 401)
			self.assertEqual((await self.client.get('/mcp/v1/notes/1/stats', headers={'Authorization': 'Bearer wrong'})).status_code, 401)
			with patch.dict(os.environ, {'EXAMOR_MCP_TOKEN': ''}):
				self.assertEqual((await self.client.get('/mcp/v1/notes/1/stats', headers={'Authorization': 'Bearer test-token'})).status_code, 503)
			stats.assert_not_called()

	async def test_validation_and_missing_note(self):
		headers = {'Authorization': 'Bearer test-token'}
		with patch('apis.mcp.mcp_db.get_stats', return_value=None):
			self.assertEqual((await self.client.get('/mcp/v1/notes/0/stats', headers=headers)).status_code, 422)
			for limit in [0, 51]:
				self.assertEqual((await self.client.get(f'/mcp/v1/notes/1/due-questions?limit={limit}', headers=headers)).status_code, 422)
			self.assertEqual((await self.client.get('/mcp/v1/notes/999/stats', headers=headers)).status_code, 404)
			self.assertEqual((await self.client.get('/mcp/v1/notes/999/due-questions', headers=headers)).status_code, 404)

	async def test_stats_and_due_results(self):
		today = datetime.date.today()
		headers = {'Authorization': 'Bearer test-token'}
		counts = {'total': 3, 'unlearned': 1, 'today': 1, 'overdue': 1}
		rows = [
			{'id': 1, 'content': 'Question 1', 'question_type': 'short', 'push_date': today - datetime.timedelta(days=1)},
			{'id': 2, 'content': 'Question 2', 'question_type': 'short', 'push_date': today},
		]
		with patch('apis.mcp.mcp_db.get_stats', return_value=counts), \
			 patch('apis.mcp.mcp_db.get_due_questions', return_value=rows) as due:
			stats = await self.client.get('/mcp/v1/notes/7/stats', headers=headers)
			self.assertEqual(stats.json(), {'note_id': 7, 'as_of': today.isoformat(), **counts})
			response = await self.client.get('/mcp/v1/notes/7/due-questions?limit=2', headers=headers)
			self.assertEqual(response.status_code, 200)
			self.assertEqual([q['status'] for q in response.json()['questions']], ['overdue', 'today'])
			due.assert_called_once_with(7, today, 2)

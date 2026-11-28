import os
import sys
import unittest
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@unittest.skipUnless(os.environ.get('EXAMOR_MCP_E2E') == '1', 'requires isolated MCP test stack')
class McpEndToEndTests(unittest.IsolatedAsyncioTestCase):
	async def test_stdio_through_fastapi_to_mysql(self):
		url = os.environ.get('EXAMOR_MCP_E2E_URL')
		token = os.environ.get('EXAMOR_MCP_E2E_TOKEN')
		self.assertEqual(url, 'http://127.0.0.1:51719')
		self.assertEqual(token, 'isolated-test-token')
		env = os.environ.copy()
		env.update({'EXAMOR_API_URL': url, 'EXAMOR_MCP_TOKEN': token})
		params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).with_name('main.py'))], env=env)
		async with stdio_client(params) as (read, write):
			async with ClientSession(read, write) as session:
				await session.initialize()
				tools = await session.list_tools()
				self.assertEqual({tool.name for tool in tools.tools}, {'get_learning_stats', 'get_due_questions'})
				stats = await session.call_tool('get_learning_stats', {'note_id': 1})
				self.assertFalse(stats.isError)
				self.assertEqual({k: stats.structuredContent[k] for k in ('total', 'unlearned', 'today', 'overdue')},
					{'total': 4, 'unlearned': 1, 'today': 1, 'overdue': 2})
				for _ in range(2):
					due = await session.call_tool('get_due_questions', {'note_id': 1, 'limit': 2})
					self.assertFalse(due.isError)
					self.assertEqual([q['id'] for q in due.structuredContent['questions']], [3, 4])
					self.assertEqual([q['status'] for q in due.structuredContent['questions']], ['overdue', 'overdue'])
				today = await session.call_tool('get_due_questions', {'note_id': 1})
				self.assertEqual([q['status'] for q in today.structuredContent['questions']], ['overdue', 'overdue', 'today'])
				empty = await session.call_tool('get_learning_stats', {'note_id': 2})
				self.assertEqual(empty.structuredContent['total'], 0)
				missing = await session.call_tool('get_learning_stats', {'note_id': 999})
				self.assertTrue(missing.isError)
				self.assertIn('Note not found', str(missing.content))
				invalid = await session.call_tool('get_due_questions', {'note_id': 1, 'limit': 51})
				self.assertTrue(invalid.isError)

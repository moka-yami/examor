import asyncio
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from backend import BackendError, backend_settings, read_backend
from main import get_due_questions, get_learning_stats


class BackendTests(unittest.IsolatedAsyncioTestCase):
	def test_only_local_origins_are_allowed(self):
		for url in ['https://localhost:51717', 'http://example.com', 'http://localhost.evil',
					'http://user:password@localhost', 'http://127.0.0.1/path', 'http://localhost?x=1']:
			with self.subTest(url=url), patch.dict(os.environ, {'EXAMOR_MCP_TOKEN': 'secret', 'EXAMOR_API_URL': url}):
				with self.assertRaises(BackendError):
					backend_settings()
		with patch.dict(os.environ, {'EXAMOR_MCP_TOKEN': '', 'EXAMOR_API_URL': 'http://localhost'}):
			with self.assertRaisesRegex(BackendError, 'not configured'):
				backend_settings()

	async def test_safe_errors_and_no_redirects(self):
		for status, expected in [(401, 'authentication'), (404, 'not found'), (422, 'Invalid request'),
								 (503, 'not configured'), (500, 'request failed'), (302, 'request failed')]:
			async def handler(request):
				self.assertEqual(request.headers['authorization'], 'Bearer secret-token')
				return httpx.Response(status, json={'detail': 'secret-token'}, headers={'Location': 'http://example.com'})
			client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
			with self.subTest(status=status), patch.dict(os.environ, {'EXAMOR_MCP_TOKEN': 'secret-token', 'EXAMOR_API_URL': 'http://127.0.0.1:51717'}), \
					patch('backend.httpx.AsyncClient', return_value=client) as factory:
				with self.assertRaisesRegex(BackendError, expected) as error:
					await read_backend('/mcp/v1/notes/1/stats')
				self.assertNotIn('secret-token', str(error.exception))
				self.assertFalse(factory.call_args.kwargs['follow_redirects'])
				self.assertFalse(factory.call_args.kwargs['trust_env'])

	async def test_invalid_backend_response_does_not_expose_data(self):
		with patch('main.read_backend', new_callable=AsyncMock, return_value={'secret': 'private-value'}):
			for tool in (get_learning_stats, get_due_questions):
				with self.subTest(tool=tool.__name__), self.assertRaises(BackendError) as error:
					await tool(1)
				self.assertEqual(str(error.exception), 'Invalid backend response')
				self.assertNotIn('private-value', str(error.exception))


class SyntheticBackend(BaseHTTPRequestHandler):
	def do_GET(self):
		if self.headers.get('Authorization') != 'Bearer synthetic-token':
			self.send_response(401)
			self.end_headers()
			return
		if self.path == '/mcp/v1/notes/1/stats':
			body = {'note_id': 1, 'as_of': '2026-01-01', 'total': 1, 'unlearned': 0, 'today': 1, 'overdue': 0}
		elif self.path == '/mcp/v1/notes/1/due-questions?limit=2':
			body = {'note_id': 1, 'as_of': '2026-01-01', 'limit': 2, 'questions': []}
		else:
			self.send_response(404)
			self.end_headers()
			return
		encoded = json.dumps(body).encode()
		self.send_response(200)
		self.send_header('Content-Type', 'application/json')
		self.send_header('Content-Length', str(len(encoded)))
		self.end_headers()
		self.wfile.write(encoded)

	def log_message(self, format, *args):
		pass


class StdioTests(unittest.IsolatedAsyncioTestCase):
	async def test_real_stdio_client_and_tools(self):
		server = ThreadingHTTPServer(('127.0.0.1', 0), SyntheticBackend)
		thread = threading.Thread(target=server.serve_forever, daemon=True)
		thread.start()
		self.addCleanup(server.server_close)
		self.addCleanup(thread.join)
		self.addCleanup(server.shutdown)
		env = os.environ.copy()
		env.update({'EXAMOR_MCP_TOKEN': 'synthetic-token', 'EXAMOR_API_URL': f'http://127.0.0.1:{server.server_port}'})
		params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).with_name('main.py'))], env=env)
		async with stdio_client(params) as (read, write):
			async with ClientSession(read, write) as session:
				await session.initialize()
				tools = await session.list_tools()
				self.assertEqual({tool.name for tool in tools.tools}, {'get_learning_stats', 'get_due_questions'})
				stats = await session.call_tool('get_learning_stats', {'note_id': 1})
				self.assertFalse(stats.isError)
				self.assertEqual(stats.structuredContent['total'], 1)
				due = await session.call_tool('get_due_questions', {'note_id': 1, 'limit': 2})
				self.assertFalse(due.isError)
				self.assertEqual(due.structuredContent['questions'], [])
				invalid = await session.call_tool('get_due_questions', {'note_id': 0, 'limit': 51})
				self.assertTrue(invalid.isError)
				missing = await session.call_tool('get_learning_stats', {'note_id': 99})
				self.assertTrue(missing.isError)
				self.assertNotIn('synthetic-token', str(missing))

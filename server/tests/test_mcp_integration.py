import datetime
import os
import unittest
from unittest.mock import patch

import httpx

from db_services.MySQLHandler import MySQLHandler
from main import app


@unittest.skipUnless(os.environ.get('EXAMOR_ISOLATED_INTEGRATION') == '1', 'requires isolated test MySQL')
class McpIntegrationTests(unittest.IsolatedAsyncioTestCase):
	async def test_stats_due_order_and_read_only(self):
		original_init = MySQLHandler.__init__

		def use_test_database(handler):
			original_init(handler)
			handler.config['host'] = 'examor-learning-test-db'
			handler.config['port'] = '3306'

		with patch.object(MySQLHandler, '__init__', use_test_database), \
			 patch.dict(os.environ, {'EXAMOR_MCP_TOKEN': 'test-token'}):
			db = MySQLHandler()
			note_id = db.insert_table_data('INSERT INTO t_note (name) VALUES (%s)', ('MCP note',))
			empty_id = db.insert_table_data('INSERT INTO t_note (name) VALUES (%s)', ('Empty MCP note',))
			file_id = db.insert_table_data('INSERT INTO t_file (note_id, file_name) VALUES (%s, %s)', (note_id, 'test.md'))
			doc_id = db.insert_table_data('INSERT INTO t_document (note_id, file_id, document) VALUES (%s, %s, %s)', (note_id, file_id, 'test'))
			today = datetime.date.today()
			ids = []
			for push_date in [today, None, today - datetime.timedelta(days=2), today - datetime.timedelta(days=2), today + datetime.timedelta(days=1)]:
				ids.append(db.insert_table_data(
					'INSERT INTO t_question (content, document_id, question_type, designated_role, push_date, is_pushed_today, is_answered_today) VALUES (%s, %s, %s, %s, %s, %s, %s)',
					('Synthetic question', doc_id, 'short', 'examiner', push_date, '1', '1'),
				))
			before = db.execute_query('SELECT id, is_pushed_today, is_answered_today, push_date, progress FROM t_question WHERE document_id = %s ORDER BY id', (doc_id,))
			async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
				headers = {'Authorization': 'Bearer test-token'}
				stats = (await client.get(f'/mcp/v1/notes/{note_id}/stats', headers=headers)).json()
				self.assertEqual({key: stats[key] for key in ('total', 'unlearned', 'today', 'overdue')}, {'total': 5, 'unlearned': 1, 'today': 1, 'overdue': 2})
				for _ in range(2):
					due = (await client.get(f'/mcp/v1/notes/{note_id}/due-questions?limit=2', headers=headers)).json()
					self.assertEqual([q['id'] for q in due['questions']], [ids[2], ids[3]])
					self.assertEqual([q['status'] for q in due['questions']], ['overdue', 'overdue'])
				due = (await client.get(f'/mcp/v1/notes/{note_id}/due-questions', headers=headers)).json()
				self.assertEqual([q['id'] for q in due['questions']], [ids[2], ids[3], ids[0]])
				self.assertEqual(due['questions'][-1]['status'], 'today')
				empty = (await client.get(f'/mcp/v1/notes/{empty_id}/stats', headers=headers)).json()
				self.assertEqual([empty[k] for k in ('total', 'unlearned', 'today', 'overdue')], [0, 0, 0, 0])
				self.assertEqual((await client.get(f'/mcp/v1/notes/{empty_id}/due-questions', headers=headers)).json()['questions'], [])
			after = db.execute_query('SELECT id, is_pushed_today, is_answered_today, push_date, progress FROM t_question WHERE document_id = %s ORDER BY id', (doc_id,))
			self.assertEqual(before, after)

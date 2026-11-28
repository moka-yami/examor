import asyncio
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import httpx

from db_services.MySQLHandler import MySQLHandler
from db_services.migrations import run_migrations
from db_services.question import update_question_state
from main import app


@unittest.skipUnless(os.environ.get('EXAMOR_HISTORY_INTEGRATION') == '1', 'requires isolated history test MySQL')
class AnswerHistoryIntegrationTests(unittest.TestCase):
	def setUp(self):
		original_init = MySQLHandler.__init__

		def use_test_database(handler):
			original_init(handler)
			handler.config['host'] = 'examor-history-test-db'
			handler.config['port'] = '3306'

		self.database_patch = patch.object(MySQLHandler, '__init__', use_test_database)
		self.database_patch.start()
		self.addCleanup(self.database_patch.stop)
		self.db = MySQLHandler()
		run_migrations()
		run_migrations()
		self.note_id = self.db.insert_table_data('INSERT INTO t_note (name) VALUES (%s)', ('History test',))
		file_id = self.db.insert_table_data('INSERT INTO t_file (note_id, file_name) VALUES (%s, %s)', (self.note_id, 'test.md'))
		doc_id = self.db.insert_table_data('INSERT INTO t_document (note_id, file_id, document) VALUES (%s, %s, %s)', (self.note_id, file_id, 'synthetic'))
		self.question_id = self.db.insert_table_data('INSERT INTO t_question (content, document_id, designated_role) VALUES (%s, %s, %s)', ('Question?', doc_id, 'teacher'))
		self.addCleanup(self.db.delete_table_data, 'DELETE FROM t_note WHERE id = %s', (self.note_id,))

	def state(self):
		return self.db.execute_query('SELECT last_answer, progress, is_answered_today, push_date FROM t_question WHERE id = %s', (self.question_id,), single=True)

	def history(self):
		return self.db.execute_query('SELECT answer, feedback, score FROM t_answer_history WHERE question_id = %s ORDER BY id', (self.question_id,))

	def test_repeated_answers_and_cascade(self):
		asyncio.run(update_question_state(self.question_id, '첫 답', '평가 1', 4, '2026-01-03'))
		asyncio.run(update_question_state(self.question_id, '둘째', '평가 2', 8, '2026-01-07'))
		self.assertEqual(self.history(), [{'answer': '첫 답', 'feedback': '평가 1', 'score': 4}, {'answer': '둘째', 'feedback': '평가 2', 'score': 8}])
		state = self.state()
		self.assertEqual((state['last_answer'], int(state['progress']), state['is_answered_today'], str(state['push_date'])), ('둘째 ||| 평가 2', 12, '1', '2026-01-07'))
		self.db.delete_table_data('DELETE FROM t_question WHERE id = %s', (self.question_id,))
		self.assertEqual(self.history(), [])

	def test_history_api_returns_newest_attempts_without_mixing_questions(self):
		asyncio.run(update_question_state(self.question_id, '첫 답', '첫 평가', 4, '2026-01-03'))
		asyncio.run(update_question_state(self.question_id, '둘째 ||| 답', '둘째 평가', 8, '2026-01-07'))
		async def fetch():
			async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
				return await client.get(f'/question/{self.question_id}/history')
		result = asyncio.run(fetch()).json()['data']
		self.assertEqual([row['answer'] for row in result['records']], ['둘째 ||| 답', '첫 답'])
		self.assertEqual([row['score'] for row in result['records']], [8, 4])
		self.assertTrue(all(row['answered_at'] for row in result['records']))
		self.assertFalse(result['has_more'])

	def test_evaluation_stream_completes_only_after_history_commit(self):
		async def feedback(prompt, **kwargs):
			yield '**점수**: 8\n**평가**: 좋습니다'

		async def submit():
			async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
				return await client.post('/question/examine/events', json={'id': self.question_id, 'language': 'ko-KR', 'answer': '답안'})

		with patch.dict(os.environ, {'CURRENT_MODEL': 'OpenAI'}), \
			 patch('llm_services.langchain_chain.providers.stream_text', feedback):
			response = asyncio.run(submit())
		self.assertEqual([json.loads(line)['type'] for line in response.text.splitlines()], ['text', 'complete'])
		self.assertEqual(self.history(), [{'answer': '답안', 'feedback': '**점수**: 8\n**평가**: 좋습니다', 'score': 8}])

	def test_insert_failure_rolls_back_question_state(self):
		before = self.state()
		self.db.update_table_data("CREATE TRIGGER history_test_failure BEFORE INSERT ON t_answer_history FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'synthetic history failure'")
		try:
			with self.assertRaises(Exception):
				asyncio.run(update_question_state(self.question_id, 'answer', 'feedback', 8, '2026-01-07'))
		finally:
			self.db.update_table_data('DROP TRIGGER history_test_failure')
		self.assertEqual(self.state(), before)
		self.assertEqual(self.history(), [])

	def test_concurrent_answers_preserve_both_increments(self):
		def save(score):
			asyncio.run(update_question_state(self.question_id, str(score), 'feedback', score, '2026-01-07'))
		with ThreadPoolExecutor(max_workers=2) as executor:
			list(executor.map(save, (4, 8)))
		self.assertEqual(int(self.state()['progress']), 12)
		self.assertEqual(sorted(row['score'] for row in self.history()), [4, 8])

	def test_missing_question_and_invalid_score_do_not_insert_history(self):
		with self.assertRaisesRegex(ValueError, 'no longer exists'):
			asyncio.run(update_question_state(2147483647, 'a', 'f', 8, '2026-01-07'))
		for score in (-1, 11, True):
			with self.subTest(score=score), self.assertRaises(ValueError):
				asyncio.run(update_question_state(self.question_id, 'a', 'f', score, '2026-01-07'))
		self.assertEqual(self.history(), [])

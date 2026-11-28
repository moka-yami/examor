import datetime
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from db_services.MySQLHandler import MySQLHandler
from llm_services import providers
from loaders import markdown, share
from main import app


@unittest.skipUnless(os.environ.get('EXAMOR_ISOLATED_INTEGRATION') == '1', 'requires isolated test MySQL')
class LearningIntegrationTests(unittest.IsolatedAsyncioTestCase):
	async def test_upload_generate_examine_and_save_review(self):
		original_init = MySQLHandler.__init__

		def use_test_database(handler):
			original_init(handler)
			handler.config['host'] = 'examor-learning-test-db'
			handler.config['port'] = '3306'

		async def feedback(*args, **kwargs):
			yield '**Score**: 8\n**Detect**: Good answer.'

		with patch.object(MySQLHandler, '__init__', use_test_database), \
			 patch.dict(os.environ, {'CURRENT_MODEL': 'OpenAI', 'CURRENT_ROLE': 'examiner', 'QUESTION_AMOUNT': '13'}), \
			 patch.object(markdown, 'len_token', len), \
			 patch.object(share, 'len_token', len), \
			 patch.object(providers, 'generate_text', new_callable=AsyncMock, return_value='- What is the central concept?') as generate, \
			 patch.object(providers, 'stream_text', feedback):
			await app.router.startup()
			try:
				transport = httpx.ASGITransport(app=app)
				async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
					content = ('A test concept is an example of a learning topic. ' * 20).encode()
					upload = await client.post('/note', data={
						'language': 'en', 'noteName': 'Integration test note',
						'questionType': 'short', 'uploadType': 'files',
					}, files={'files': ('test.md', content, 'text/markdown')})
					self.assertEqual(upload.status_code, 200)
					self.assertEqual(upload.json()['code'], 0, upload.text)
					generate.assert_awaited()

					notes = (await client.get('/note/notes')).json()['data']
					note = next(item for item in notes if item['name'] == 'Integration test note')
					files = (await client.get(f"/note/{note['id']}/files")).json()['data']
					self.assertEqual(len(files), 1)
					self.assertEqual(files[0]['question_count'], 1)
					questions = (await client.get(f"/note/{note['id']}/questions")).json()['data']
					self.assertEqual(len(questions['supplement']), 1)
					question = questions['supplement'][0]
					self.assertEqual(question['content'], 'What is the central concept?')

					response = await client.post('/question/examine', json={
						'id': question['id'], 'language': 'en', 'answer': 'An example answer',
					})
					self.assertEqual(response.status_code, 200)
					self.assertEqual(response.text, '**Score**: 8\n**Detect**: Good answer.')
					answer = (await client.get(f"/question/{question['id']}/lastAnswer")).json()['data']
					self.assertEqual(answer, 'An example answer ||| **Score**: 8\n**Detect**: Good answer.')

					row = MySQLHandler().execute_query(
						'SELECT progress, is_answered_today, push_date FROM t_question WHERE id = %s',
						(question['id'],), single=True,
					)
					self.assertEqual(row['progress'], 8)
					self.assertEqual(row['is_answered_today'], '1')
					self.assertEqual(row['push_date'], datetime.date.today() + datetime.timedelta(days=7))

					events = await client.post('/question/examine/events', json={
						'id': question['id'], 'language': 'en', 'answer': 'An example answer',
					})
					self.assertEqual([json.loads(line)['type'] for line in events.text.splitlines()], ['text', 'complete'])
					row = MySQLHandler().execute_query(
						'SELECT progress FROM t_question WHERE id = %s', (question['id'],), single=True,
					)
					self.assertEqual(row['progress'], 16)

					form = {'language': 'en', 'noteName': 'Retry note', 'questionType': 'short', 'uploadType': 'files'}
					failed = await client.post('/note', data=form, files={'files': ('bad.md', b'\xff', 'text/markdown')})
					self.assertEqual(failed.json()['code'], 1)
					self.assertIsNone(MySQLHandler().execute_query(
						'SELECT id FROM t_note WHERE name = %s', ('Retry note',), single=True,
					))
					retry = await client.post('/note', data=form, files={'files': ('good.md', content, 'text/markdown')})
					self.assertEqual(retry.json()['code'], 0, retry.text)

					form['noteName'] = 'Partial note'
					partial = await client.post('/note', data=form, files=[
						('files', ('bad.md', b'\xff', 'text/markdown')),
						('files', ('good.md', content, 'text/markdown')),
					])
					self.assertEqual(partial.json()['code'], 1)
					self.assertIn('Successfully processed files were kept', partial.json()['message'])
					partial_note = MySQLHandler().execute_query(
						'SELECT id FROM t_note WHERE name = %s', ('Partial note',), single=True,
					)
					self.assertIsNotNone(partial_note)
					partial_files = (await client.get(f"/note/{partial_note['id']}/files")).json()['data']
					self.assertEqual([item['file_name'] for item in partial_files], ['good.md'])
					self.assertEqual(partial_files[0]['question_count'], 1)
			finally:
				await app.router.shutdown()

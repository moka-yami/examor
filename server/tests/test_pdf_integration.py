import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from db_services.MySQLHandler import MySQLHandler
from db_services.migrations import run_migrations
from llm_services import providers
from main import app
from test_pdf import make_korean_pdf, make_pdf
from utils.file_handler import upload_file


@unittest.skipUnless(os.environ.get('EXAMOR_PDF_INTEGRATION') == '1', 'requires isolated PDF test MySQL')
class PdfIntegrationTests(unittest.IsolatedAsyncioTestCase):
	async def test_per_file_counts_pdf_source_and_cascade(self):
		original_init = MySQLHandler.__init__

		def use_test_database(handler):
			original_init(handler)
			handler.config['host'] = 'examor-pdf-integration-db'
			handler.config['port'] = '3306'

		pdf = make_pdf(['first page', 'second page'])
		with patch.object(MySQLHandler, '__init__', use_test_database), \
			 patch.dict(os.environ, {'CURRENT_MODEL': 'OpenAI', 'CURRENT_ROLE': 'examiner'}), \
			 patch('loaders.pdf.len_token', side_effect=len), \
			 patch.object(providers, 'generate_text', new_callable=AsyncMock, return_value='- What is the central concept?'):
			run_migrations()
			run_migrations()
			db = MySQLHandler()
			note_id = db.insert_table_data('INSERT INTO t_note (name) VALUES (%s)', ('Counts integration',))
			try:
				async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
					form = {'language': 'en', 'noteName': 'Counts integration', 'questionType': 'short', 'uploadType': 'files'}
					parts = [('questionCounts', (None, '2')), ('questionCounts', (None, '1')), ('files', ('a.pdf', pdf, 'application/pdf')), ('files', ('b.pdf', pdf, 'application/pdf'))]
					response = await client.post(f'/note/{note_id}/file', data=form, files=parts)
					self.assertEqual(response.json()['code'], 0, response.text)
					self.assertEqual([(item['requested'], item['generated']) for item in response.json()['data']['files']], [(2, 2), (1, 1)])
					files = db.execute_query('SELECT id, question_count FROM t_file WHERE note_id = %s ORDER BY id', (note_id,))
					self.assertEqual([row['question_count'] for row in files], [2, 1])
					self.assertEqual(db.execute_query('SELECT content FROM t_pdf_original WHERE file_id = %s', (files[0]['id'],), single=True)['content'], pdf)
					question = db.execute_query('SELECT q.id FROM t_question q JOIN t_document d ON d.id = q.document_id WHERE d.file_id = %s ORDER BY q.id LIMIT 1', (files[0]['id'],), single=True)
					source = await client.get(f"/question/{question['id']}/source")
					self.assertEqual((source.json()['data']['has_pdf'], source.json()['data']['page_start']), (True, 1))
					original = await client.get(f"/question/{question['id']}/source.pdf")
					self.assertEqual(original.content, pdf)
					db.delete_table_data('DELETE FROM t_file WHERE id = %s', (files[0]['id'],))
					self.assertIsNone(db.execute_query('SELECT file_id FROM t_pdf_original WHERE file_id = %s', (files[0]['id'],), single=True))
			finally:
				db.delete_table_data('DELETE FROM t_note WHERE id = %s', (note_id,))
			self.assertIsNone(db.execute_query('SELECT file_id FROM t_pdf_original WHERE file_id = %s', (files[1]['id'],), single=True))

	async def test_korean_pdf_upload_preserves_text_and_page(self):
		original_init = MySQLHandler.__init__

		def use_test_database(handler):
			original_init(handler)
			handler.config['host'] = 'examor-pdf-integration-db'
			handler.config['port'] = '3306'

		with patch.object(MySQLHandler, '__init__', use_test_database), \
			 patch.dict(os.environ, {'CURRENT_MODEL': 'OpenAI', 'CURRENT_ROLE': 'examiner'}), \
			 patch('loaders.pdf.len_token', side_effect=len), \
			 patch.object(providers, 'generate_text', new_callable=AsyncMock, return_value='- 핵심 내용은 무엇인가요?') as generate:
			run_migrations()
			form = {'language': 'ko-KR', 'noteName': '한글 PDF 테스트', 'questionType': 'short', 'uploadType': 'files'}
			async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
				response = await client.post('/note', data=form, files={'files': ('korean.pdf', make_korean_pdf(), 'application/pdf')})
			self.assertEqual(response.status_code, 200)
			self.assertEqual(response.json()['code'], 0, response.text)
			db = MySQLHandler()
			note = db.execute_query('SELECT id FROM t_note WHERE name = %s', ('한글 PDF 테스트',), single=True)
			docs = db.execute_query('SELECT id, document, source_type, page_start, page_end FROM t_document WHERE note_id = %s', (note['id'],))
			self.assertEqual([(doc['document'], doc['source_type'], doc['page_start'], doc['page_end']) for doc in docs],
				[('한글문서', 'pdf', 1, 1)])
			questions = db.execute_query('SELECT content FROM t_question WHERE document_id = %s', (docs[0]['id'],))
			self.assertEqual([question['content'] for question in questions], ['핵심 내용은 무엇인가요?'])
			self.assertIn('한글문서', generate.await_args.args[0])

	async def test_pdf_upload_api_and_invalid_pdf_cleanup(self):
		original_init = MySQLHandler.__init__

		def use_test_database(handler):
			original_init(handler)
			handler.config['host'] = 'examor-pdf-integration-db'
			handler.config['port'] = '3306'

		with patch.object(MySQLHandler, '__init__', use_test_database), \
			 patch.dict(os.environ, {'CURRENT_MODEL': 'OpenAI', 'CURRENT_ROLE': 'examiner'}), \
			 patch('loaders.pdf.len_token', side_effect=len), \
			 patch('utils.file_handler.recognize_image', new_callable=AsyncMock, return_value='[NO_TEXT]'), \
			 patch.object(providers, 'generate_text', new_callable=AsyncMock, return_value='- What is the central concept?'):
			run_migrations()
			form = {'language': 'en', 'noteName': 'PDF API note', 'questionType': 'short', 'uploadType': 'files'}
			async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
				response = await client.post('/note', data=form, files={'files': ('pages.PDF', make_pdf(['first', None, 'third']), 'application/pdf')})
				self.assertEqual(response.status_code, 200)
				self.assertEqual(response.json()['code'], 0, response.text)
				db = MySQLHandler()
				note = db.execute_query('SELECT id FROM t_note WHERE name = %s', ('PDF API note',), single=True)
				docs = db.execute_query('SELECT document, source_type, page_start, page_end FROM t_document WHERE note_id = %s ORDER BY page_start', (note['id'],))
				self.assertEqual([(row['document'], row['source_type'], row['page_start'], row['page_end']) for row in docs],
					[('first', 'pdf', 1, 1), ('third', 'pdf', 3, 3)])
				self.assertEqual(len(db.execute_query('SELECT q.id FROM t_question q JOIN t_document d ON d.id = q.document_id WHERE d.note_id = %s', (note['id'],))), 2)
				form['noteName'] = 'Invalid PDF API note'
				response = await client.post('/note', data=form, files={'files': ('invalid.pdf', b'not a PDF', 'application/pdf')})
				self.assertEqual(response.json()['code'], 1)
				self.assertIn('Invalid PDF', response.json()['message'])
				self.assertIsNone(db.execute_query('SELECT id FROM t_note WHERE name = %s', ('Invalid PDF API note',), single=True))

	async def test_pdf_metadata_and_failure_cleanup(self):
		original_init = MySQLHandler.__init__

		def use_test_database(handler):
			original_init(handler)
			handler.config['host'] = 'examor-pdf-integration-db'
			handler.config['port'] = '3306'

		with patch.object(MySQLHandler, '__init__', use_test_database), \
			 patch.dict(os.environ, {'CURRENT_MODEL': 'OpenAI', 'CURRENT_ROLE': 'examiner'}), \
			 patch('loaders.pdf.len_token', side_effect=len), \
			 patch('utils.file_handler.recognize_image', new_callable=AsyncMock, return_value='[NO_TEXT]'), \
			 patch.object(providers, 'generate_text', new_callable=AsyncMock, return_value='- What is the central concept?') as generate:
			run_migrations()
			db = MySQLHandler()
			note_id = db.insert_table_data('INSERT INTO t_note (name) VALUES (%s)', ('Synthetic PDF note',))
			pdf = make_pdf(['first page', None, 'third page'], compressed=True)
			file = SimpleNamespace(filename='synthetic.pdf', read=AsyncMock(return_value=pdf))
			await upload_file('en', 'short', note_id, 'Synthetic PDF note', [file])
			files = db.execute_query('SELECT id, file_name, is_uploading, question_count FROM t_file WHERE note_id = %s', (note_id,))
			self.assertEqual(len(files), 1)
			self.assertEqual((files[0]['file_name'], files[0]['is_uploading'], files[0]['question_count']), ('synthetic.pdf', '0', 2))
			docs = db.execute_query('SELECT id, document, source_type, page_start, page_end FROM t_document WHERE file_id = %s ORDER BY page_start', (files[0]['id'],))
			self.assertEqual([(row['document'], row['source_type'], row['page_start'], row['page_end']) for row in docs],
				[('first page', 'pdf', 1, 1), ('third page', 'pdf', 3, 3)])
			questions = db.execute_query('SELECT document_id, content FROM t_question WHERE document_id IN (%s, %s) ORDER BY document_id', (docs[0]['id'], docs[1]['id']))
			self.assertEqual([row['document_id'] for row in questions], [docs[0]['id'], docs[1]['id']])
			self.assertEqual([row['content'] for row in questions], ['What is the central concept?'] * 2)
			self.assertEqual(generate.await_count, 2)

			generate.side_effect = RuntimeError('synthetic generation failure')
			bad_file = SimpleNamespace(filename='failed.pdf', read=AsyncMock(return_value=pdf))
			with self.assertRaisesRegex(Exception, 'failed.pdf'):
				await upload_file('en', 'short', note_id, 'Synthetic PDF note', [bad_file])
			self.assertEqual(db.execute_query('SELECT file_name FROM t_file WHERE note_id = %s', (note_id,)), [{'file_name': 'synthetic.pdf'}])
			self.assertEqual(len(db.execute_query('SELECT id FROM t_document WHERE note_id = %s', (note_id,))), 2)
			self.assertEqual(len(db.execute_query('SELECT q.id FROM t_question q JOIN t_document d ON d.id = q.document_id WHERE d.note_id = %s', (note_id,))), 2)

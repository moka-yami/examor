import asyncio
import json
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call, patch

import mysql.connector
from langchain.schema import Document

from apis import note, profile
from db_services.MySQLHandler import MySQLHandler
from db_services import question
from llm_services.langchain_chain import Chain
from llm_services.providers import ProviderError
from loaders import _choose_loader, split_doc
from loaders.pdf import PdfError
from test_pdf import make_pdf
from utils import file_handler


class MySQLHandlerTests(unittest.TestCase):
	def setUp(self):
		self.connection = MagicMock()
		self.cursor = self.connection.cursor.return_value
		self.connection.is_connected.return_value = True
		self.handler = MySQLHandler()

	@patch('db_services.MySQLHandler.mysql.connector.connect')
	def test_query_returns_rows_and_closes_connection(self, connect):
		connect.return_value = self.connection
		self.cursor.fetchall.return_value = [{'id': 1}]

		self.assertEqual(self.handler.execute_query('SELECT 1'), [{'id': 1}])
		self.cursor.close.assert_called_once()
		self.connection.close.assert_called_once()

	@patch('db_services.MySQLHandler.mysql.connector.connect')
	def test_single_query_returns_none_for_no_result(self, connect):
		connect.return_value = self.connection
		self.cursor.fetchone.return_value = None

		self.assertIsNone(self.handler.execute_query('SELECT 1', single=True))
		self.connection.close.assert_called_once()

	@patch('db_services.MySQLHandler.mysql.connector.connect')
	def test_connection_failure_is_not_replaced_by_attribute_error(self, connect):
		connect.side_effect = mysql.connector.Error('connection failed')

		with self.assertRaisesRegex(mysql.connector.Error, 'connection failed'):
			self.handler.update_table_data('UPDATE t_note SET name = %s', ('x',))
		self.connection.rollback.assert_not_called()

	@patch('db_services.MySQLHandler.mysql.connector.connect')
	def test_write_failure_rolls_back_closes_and_raises(self, connect):
		connect.return_value = self.connection
		self.cursor.execute.side_effect = mysql.connector.Error('write failed')

		with self.assertRaisesRegex(mysql.connector.Error, 'write failed'):
			self.handler.insert_table_data('INSERT INTO t_note VALUES (%s)', ('x',))
		self.connection.rollback.assert_called_once()
		self.cursor.close.assert_called_once()
		self.connection.close.assert_called_once()

	@patch('db_services.MySQLHandler.mysql.connector.connect')
	def test_query_failure_closes_and_raises(self, connect):
		connect.return_value = self.connection
		self.cursor.execute.side_effect = mysql.connector.Error('query failed')

		with self.assertRaisesRegex(mysql.connector.Error, 'query failed'):
			self.handler.execute_query('SELECT 1')
		self.cursor.close.assert_called_once()
		self.connection.close.assert_called_once()


class QuestionStateTests(unittest.IsolatedAsyncioTestCase):
	@patch('db_services.question.MySQLHandler')
	async def test_missing_question_is_not_reported_as_saved(self, handler):
		handler.return_value.config = {}
		handler.return_value.cursor.rowcount = 0
		with self.assertRaisesRegex(ValueError, 'no longer exists'):
			await question.update_question_state(1, 'answer', 'feedback', 8, '2026-01-01')
		handler.return_value._rollback.assert_called_once()
		handler.return_value.conn.commit.assert_not_called()

	@patch('db_services.question.MySQLHandler')
	async def test_matched_question_is_saved(self, handler):
		handler.return_value.config = {}
		handler.return_value.cursor.rowcount = 1
		await question.update_question_state(1, 'answer', 'feedback', 8, '2026-01-01')
		self.assertEqual(handler.return_value.cursor.execute.call_count, 2)
		handler.return_value.conn.commit.assert_called_once()

	@patch('db_services.question.MySQLHandler')
	async def test_history_failure_rolls_back_question_update(self, handler):
		handler.return_value.config = {}
		handler.return_value.cursor.rowcount = 1
		handler.return_value.cursor.execute.side_effect = [None, RuntimeError('history failed')]
		with self.assertRaisesRegex(RuntimeError, 'history failed'):
			await question.update_question_state(1, 'answer', 'feedback', 8, '2026-01-01')
		handler.return_value._rollback.assert_called_once()
		handler.return_value.conn.commit.assert_not_called()


class LoaderTests(unittest.TestCase):
	def test_content_is_passed_to_markdown_loader(self):
		with patch('loaders.MarkdownLoader') as loader:
			loader.return_value.split_doc.return_value = ['document']
			self.assertEqual(split_doc('notes.md', '한국어 내용'), ['document'])
			loader.return_value.split_doc.assert_called_once_with('한국어 내용')

	def test_unsupported_extension_raises_value_error(self):
		with self.assertRaisesRegex(ValueError, 'not currently supported'):
			_choose_loader('.pdf')

	def test_uppercase_markdown_extension(self):
		with patch('loaders.MarkdownLoader') as loader:
			loader.return_value.split_doc.return_value = ['document']
			self.assertEqual(split_doc('notes.MD', 'content'), ['document'])


class FileUploadTests(unittest.IsolatedAsyncioTestCase):
	def make_file(self, name, content):
		return SimpleNamespace(filename=name, read=AsyncMock(return_value=content))

	@unittest.skipUnless(sys.platform.startswith('linux'), 'requires Linux PDF worker')
	async def test_pdf_bytes_and_page_metadata_reach_generation(self):
		chain = MagicMock()
		chain.agenerate_questions = AsyncMock(return_value=1)
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', return_value=7), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler._dbs_.file, 'set_file_is_uploading_state') as update, \
			 patch.object(file_handler._dbs_.file, 'save_pdf_original') as save_pdf, \
			 patch('loaders.pdf.len_token', side_effect=len), \
			 patch.object(file_handler._llms_, 'Chain', return_value=chain):
			await file_handler.upload_file('ko', 'short', 1, 'Note', [self.make_file('note.pdf', make_pdf(['first', 'second']))])
		docs = chain.agenerate_questions.await_args.args[0]
		self.assertEqual([doc.page_content for doc in docs], ['first', 'second'])
		self.assertEqual([(doc.metadata['source_type'], doc.metadata['page_start'], doc.metadata['page_end']) for doc in docs],
			[('pdf', 1, 1), ('pdf', 2, 2)])
		update.assert_called_once_with(7, 1)
		save_pdf.assert_called_once()
		delete.assert_not_called()

	async def test_pdf_failure_keeps_successful_markdown(self):
		chain = MagicMock()
		chain.agenerate_questions = AsyncMock(return_value=1)
		files = [self.make_file('bad.pdf', b'bad'), self.make_file('good.md', b'good')]
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', side_effect=[1, 2]), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler._dbs_.file, 'set_file_is_uploading_state') as update, \
			 patch.object(file_handler, '_split_pdf', side_effect=PdfError('Invalid PDF file')), \
			 patch.object(file_handler, 'split_doc', return_value=['doc']), \
			 patch.object(file_handler._llms_, 'Chain', return_value=chain):
			with self.assertRaisesRegex(Exception, 'bad.pdf: Invalid PDF file.*Successfully processed files were kept'):
				await file_handler.upload_file('en', 'short', 1, 'Note', files)
		delete.assert_called_once_with(1)
		update.assert_called_once_with(2, 1)

	async def test_cancelled_pdf_extraction_does_not_block_loop_or_generate_questions(self):
		started = threading.Event()
		release = threading.Event()
		finished = threading.Event()
		def extract(content):
			started.set()
			try:
				if not release.wait(5):
					raise RuntimeError('test timed out')
				return ['doc']
			finally:
				finished.set()
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', return_value=7), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler._dbs_.file, 'set_file_is_uploading_state') as update, \
			 patch.object(file_handler, '_split_pdf', side_effect=extract), \
			 patch.object(file_handler._llms_, 'Chain') as chain:
			task = asyncio.create_task(file_handler.upload_file('en', 'short', 1, 'Note', [self.make_file('note.pdf', b'%PDF-test')]))
			try:
				self.assertTrue(await asyncio.wait_for(asyncio.to_thread(started.wait, 2), 3))
				task.cancel()
				with self.assertRaises(asyncio.CancelledError):
					await asyncio.wait_for(task, 2)
				delete.assert_called_once_with(7)
				update.assert_not_called()
				chain.assert_not_called()
			finally:
				release.set()
				self.assertTrue(await asyncio.wait_for(asyncio.to_thread(finished.wait, 2), 3))

	async def test_success_updates_file_without_deleting_it(self):
		uploaded = self.make_file('note.md', b'valid markdown')
		chain = MagicMock()
		chain.agenerate_questions = AsyncMock(return_value=2)
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', return_value=7), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler._dbs_.file, 'set_file_is_uploading_state') as update, \
			 patch.object(file_handler, 'split_doc', return_value=['doc']) as split, \
			 patch.object(file_handler._llms_, 'Chain', return_value=chain):
			await file_handler.upload_file('en', 'short', 1, 'Note', [uploaded])

		split.assert_called_once_with('note.md', 'valid markdown')
		update.assert_called_once_with(7, 2)
		delete.assert_not_called()

	async def test_file_at_size_limit_is_processed(self):
		uploaded = self.make_file('note.md', b'abcd')
		chain = MagicMock()
		chain.agenerate_questions = AsyncMock(return_value=1)
		with patch.object(file_handler, 'MAX_UPLOAD_BYTES', 4), \
			 patch.object(file_handler._dbs_.file, 'add_file_to_db', return_value=7), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler._dbs_.file, 'set_file_is_uploading_state') as update, \
			 patch.object(file_handler, 'split_doc', return_value=['doc']), \
			 patch.object(file_handler._llms_, 'Chain', return_value=chain):
			await file_handler.upload_file('en', 'short', 1, 'Note', [uploaded])
		uploaded.read.assert_awaited_once_with(5)
		update.assert_called_once_with(7, 1)
		delete.assert_not_called()

	async def test_oversized_file_is_deleted_and_other_files_continue(self):
		files = [self.make_file('large.md', b'abcde'), self.make_file('good.md', b'abcd')]
		chain = MagicMock()
		chain.agenerate_questions = AsyncMock(return_value=1)
		with patch.object(file_handler, 'MAX_UPLOAD_BYTES', 4), \
			 patch.object(file_handler._dbs_.file, 'add_file_to_db', side_effect=[1, 2]), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler._dbs_.file, 'set_file_is_uploading_state') as update, \
			 patch.object(file_handler, 'split_doc', return_value=['doc']) as split, \
			 patch.object(file_handler._llms_, 'Chain', return_value=chain):
			with self.assertRaisesRegex(Exception, 'large.md: File exceeds the 20 MiB limit'):
				await file_handler.upload_file('en', 'short', 1, 'Note', files)
		files[0].read.assert_awaited_once_with(5)
		split.assert_called_once_with('good.md', 'abcd')
		delete.assert_called_once_with(1)
		update.assert_called_once_with(2, 1)

	async def test_multiple_files_keep_separate_file_ids_and_documents(self):
		files = [self.make_file('a.md', b'first'), self.make_file('b.md', b'second')]
		first = MagicMock()
		first.agenerate_questions = AsyncMock(return_value=2)
		second = MagicMock()
		second.agenerate_questions = AsyncMock(return_value=3)
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', side_effect=[11, 12]) as add, \
			 patch.object(file_handler._dbs_.file, 'set_file_is_uploading_state') as update, \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler, 'split_doc', side_effect=[['first doc'], ['second doc']]), \
			 patch.object(file_handler._llms_, 'Chain', side_effect=[first, second]) as chain:
			await file_handler.upload_file('en', 'short', 5, 'Note', files)
		self.assertEqual(add.call_args_list, [call(5, 'a.md'), call(5, 'b.md')])
		self.assertEqual([item.kwargs['file_id'] for item in chain.call_args_list], [11, 12])
		first.agenerate_questions.assert_awaited_once_with(['first doc'], 'Note', 'short')
		second.agenerate_questions.assert_awaited_once_with(['second doc'], 'Note', 'short')
		self.assertEqual(update.call_args_list, [call(11, 2), call(12, 3)])
		delete.assert_not_called()

	async def test_bad_utf8_deletes_only_failed_file_and_continues(self):
		files = [self.make_file('bad.md', b'\xff'), self.make_file('good.md', b'good')]
		chain = MagicMock()
		chain.agenerate_questions = AsyncMock(return_value=1)
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', side_effect=[1, 2]), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler._dbs_.file, 'set_file_is_uploading_state') as update, \
			 patch.object(file_handler, 'split_doc', return_value=['doc']), \
			 patch.object(file_handler._llms_, 'Chain', return_value=chain):
			with self.assertRaisesRegex(Exception, 'Successfully processed files were kept'):
				await file_handler.upload_file('en', 'short', 1, 'Note', files)

		delete.assert_called_once_with(1)
		update.assert_called_once_with(2, 1)

	async def test_generation_failure_deletes_partial_file(self):
		chain = MagicMock()
		chain.agenerate_questions = AsyncMock(side_effect=RuntimeError('model failed'))
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', return_value=3), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler._dbs_.file, 'set_file_is_uploading_state') as update, \
			 patch.object(file_handler, 'split_doc', return_value=['doc']), \
			 patch.object(file_handler._llms_, 'Chain', return_value=chain):
			with self.assertRaisesRegex(Exception, 'note.md'):
				await file_handler.upload_file('en', 'short', 1, 'Note', [self.make_file('note.md', b'x')])

		delete.assert_called_once_with(3)
		update.assert_not_called()

	async def test_provider_error_is_reported_and_partial_file_removed(self):
		chain = MagicMock()
		chain.agenerate_questions = AsyncMock(side_effect=ProviderError('OpenAI API returned HTTP 404'))
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', return_value=3), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler, 'split_doc', return_value=['doc']), \
			 patch.object(file_handler._llms_, 'Chain', return_value=chain):
			with self.assertRaisesRegex(Exception, 'OpenAI API returned HTTP 404'):
				await file_handler.upload_file('en', 'short', 1, 'Note', [self.make_file('note.md', b'x')])
		delete.assert_called_once_with(3)

	async def test_cancelled_upload_deletes_partial_file(self):
		uploaded = self.make_file('note.md', b'x')
		uploaded.read.side_effect = asyncio.CancelledError()
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', return_value=4), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete:
			with self.assertRaises(asyncio.CancelledError):
				await file_handler.upload_file('en', 'short', 1, 'Note', [uploaded])
		delete.assert_called_once_with(4)

	async def test_zero_questions_deletes_file(self):
		chain = MagicMock()
		chain.agenerate_questions = AsyncMock(return_value=0)
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', return_value=5), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler._dbs_.file, 'set_file_is_uploading_state') as update, \
			 patch.object(file_handler, 'split_doc', return_value=['doc']), \
			 patch.object(file_handler._llms_, 'Chain', return_value=chain):
			with self.assertRaises(Exception):
				await file_handler.upload_file('en', 'short', 1, 'Note', [self.make_file('note.md', b'x')])
		delete.assert_called_once_with(5)
		update.assert_not_called()


class ProfileImportTests(unittest.TestCase):
	def test_successful_import_refreshes_runtime_profile(self):
		file = SimpleNamespace(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
			file=SimpleNamespace(read=lambda: b'synthetic'))
		with patch('builtins.open', unittest.mock.mock_open()), \
			 patch.object(profile._dbs_.profile, 'import_data') as load, \
			 patch.object(profile._dbs_.profile, 'set_profile_to_env') as refresh:
			response = profile.import_data(file)
		self.assertEqual(json.loads(response.body)['code'], 0)
		load.assert_called_once()
		refresh.assert_called_once()

	def test_failed_import_does_not_refresh_runtime_profile(self):
		file = SimpleNamespace(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
			file=SimpleNamespace(read=lambda: b'synthetic'))
		with patch('builtins.open', unittest.mock.mock_open()), \
			 patch.object(profile._dbs_.profile, 'import_data', side_effect=ValueError('failed')), \
			 patch.object(profile._dbs_.profile, 'set_profile_to_env') as refresh:
			response = profile.import_data(file)
		self.assertEqual(json.loads(response.body)['code'], 1)
		refresh.assert_not_called()


class NoteValidationTests(unittest.IsolatedAsyncioTestCase):
	async def test_invalid_upload_does_not_create_note(self):
		cases = [None, [], [SimpleNamespace(filename='../note.md')],
				 [SimpleNamespace(filename='notes.txt')],
				 [SimpleNamespace(filename='same.md')] * 2,
				 [SimpleNamespace(filename=f'{i}.md') for i in range(4)]]
		with patch.object(note._dbs_.note, 'is_duplicate') as duplicate, \
			 patch.object(note._dbs_.note, 'get_inserted_note_id') as create:
			for files in cases:
				response = await note.add_note('en', 'Note', 'short', 'files', files, None)
				self.assertEqual(json.loads(response.body)['code'], 1)
		duplicate.assert_not_called()
		create.assert_not_called()

	async def test_pdf_and_uppercase_extensions_are_accepted(self):
		for filename in ('note.pdf', 'note.PDF', 'note.MD'):
			with self.subTest(filename=filename):
				self.assertIsNone(note._validate_files([SimpleNamespace(filename=filename)]))

	async def test_valid_upload_creates_note(self):
		files = [SimpleNamespace(filename='note.md')]
		with patch.object(note._dbs_.note, 'is_duplicate', return_value=False), \
			 patch.object(note._dbs_.note, 'get_inserted_note_id', return_value=9) as create, \
			 patch.object(note, 'upload_file', new_callable=AsyncMock, return_value=[]) as upload:
			response = await note.add_note('en', 'Note', 'short', 'files', files, None)
		self.assertEqual(json.loads(response.body)['code'], 0)
		create.assert_called_once_with('Note')
		upload.assert_awaited_once_with(language='en', questionType='short', noteId=9, noteName='Note', files=files)

	async def test_empty_existing_note_upload_returns_error(self):
		response = await note.add_file(1, 'Note', 'en', 'short', 'files', None, None)
		self.assertEqual(json.loads(response.body)['code'], 1)

	async def test_failed_new_note_upload_requests_conditional_cleanup(self):
		files = [SimpleNamespace(filename='note.md')]
		with patch.object(note._dbs_.note, 'is_duplicate', return_value=False), \
			 patch.object(note._dbs_.note, 'get_inserted_note_id', return_value=9), \
			 patch.object(note._dbs_.note, 'delete_note_if_empty') as cleanup, \
			 patch.object(note, 'upload_file', new_callable=AsyncMock, side_effect=ValueError('failed')):
			response = await note.add_note('en', 'Note', 'short', 'files', files, None)
		self.assertEqual(json.loads(response.body)['code'], 1)
		cleanup.assert_called_once_with(9)

	async def test_cancelled_new_note_upload_requests_conditional_cleanup(self):
		files = [SimpleNamespace(filename='note.md')]
		with patch.object(note._dbs_.note, 'is_duplicate', return_value=False), \
			 patch.object(note._dbs_.note, 'get_inserted_note_id', return_value=9), \
			 patch.object(note._dbs_.note, 'delete_note_if_empty') as cleanup, \
			 patch.object(note, 'upload_file', new_callable=AsyncMock, side_effect=asyncio.CancelledError):
			with self.assertRaises(asyncio.CancelledError):
				await note.add_note('en', 'Note', 'short', 'files', files, None)
		cleanup.assert_called_once_with(9)

	async def test_failed_existing_note_upload_does_not_clean_up_note(self):
		files = [SimpleNamespace(filename='note.md')]
		with patch.object(note._dbs_.file, 'is_duplicate', return_value=False), \
			 patch.object(note._dbs_.note, 'delete_note_if_empty') as cleanup, \
			 patch.object(note, 'upload_file', new_callable=AsyncMock, side_effect=ValueError('failed')):
			response = await note.add_file(9, 'Note', 'en', 'short', 'files', files, None)
		self.assertEqual(json.loads(response.body)['code'], 1)
		cleanup.assert_not_called()


class ChainCancellationTests(unittest.IsolatedAsyncioTestCase):
	async def test_failed_generation_cancels_other_document_tasks(self):
		chain = Chain()
		started = asyncio.Event()
		cancelled = asyncio.Event()

		async def generate(llm_chain, doc, title, doc_id, question_type, target_count):
			if doc.page_content == 'wait':
				started.set()
				try:
					await asyncio.Event().wait()
				finally:
					cancelled.set()
			else:
				await started.wait()
				raise RuntimeError('generation failed')

		docs = [Document(page_content='wait'), Document(page_content='fail')]
		with patch.object(chain, '_init_llm_chain', return_value=None), \
			 patch.object(chain, '_agenerate_questions', side_effect=generate), \
			 patch('llm_services.langchain_chain._dbs_.document.save_doc_to_db', side_effect=[1, 2]):
			with self.assertRaisesRegex(RuntimeError, 'generation failed'):
				await chain.agenerate_questions(docs, 'Note', 'short')
		self.assertTrue(cancelled.is_set())


if __name__ == '__main__':
	unittest.main()

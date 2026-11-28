import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from langchain.schema import Document

from db_services import document
from db_services.document_migration import migrate_document
from llm_services.langchain_chain import Chain


class DocumentMigrationTests(unittest.TestCase):
	@patch('db_services.document_migration.MySQLHandler')
	def test_adds_only_missing_columns(self, handler):
		db = handler.return_value
		db.execute_query.return_value = [{'COLUMN_NAME': 'id'}, {'COLUMN_NAME': 'source_type'}]
		migrate_document()
		self.assertEqual(db.update_table_data.call_count, 2)
		db.update_table_data.assert_any_call('ALTER TABLE t_document ADD COLUMN page_start INT NULL')
		db.update_table_data.assert_any_call('ALTER TABLE t_document ADD COLUMN page_end INT NULL')

	@patch('db_services.document_migration.MySQLHandler')
	def test_existing_columns_need_no_changes(self, handler):
		db = handler.return_value
		db.execute_query.return_value = [{'COLUMN_NAME': name} for name in ('id', 'source_type', 'page_start', 'page_end')]
		migrate_document()
		db.update_table_data.assert_not_called()

	@patch('db_services.document_migration.MySQLHandler')
	def test_missing_table_fails(self, handler):
		handler.return_value.execute_query.return_value = []
		with self.assertRaisesRegex(RuntimeError, 't_document'):
			migrate_document()


class DocumentStorageTests(unittest.TestCase):
	@patch('db_services.document.MySQLHandler')
	def test_legacy_and_pdf_metadata_are_saved(self, handler):
		for metadata, expected in [({}, (None, None, None)),
			({'source_type': 'pdf', 'page_start': 3, 'page_end': 3}, ('pdf', 3, 3))]:
			with self.subTest(metadata=metadata):
				document.save_doc_to_db(1, 2, 'file', 'content', **metadata)
				query, values = handler.return_value.insert_table_data.call_args.args
				self.assertIn('source_type, page_start, page_end', query)
				self.assertEqual(values[-3:], expected)


class DocumentChainTests(unittest.IsolatedAsyncioTestCase):
	async def test_pdf_metadata_reaches_document_storage(self):
		chain = Chain(note_id=1, file_id=2, filename='test.pdf')
		doc = Document(page_content='content', metadata={'source_type': 'pdf', 'page_start': 3, 'page_end': 3})
		with patch.object(chain, '_init_llm_chain', return_value=MagicMock()), \
			 patch.object(chain, '_agenerate_questions', new_callable=AsyncMock), \
			 patch('llm_services.langchain_chain._dbs_.document.save_doc_to_db', return_value=7) as save:
			await chain.agenerate_questions([doc], 'title', 'short')
		save.assert_called_once_with(1, 2, 'test.pdf', 'content', source_type='pdf', page_start=3, page_end=3)

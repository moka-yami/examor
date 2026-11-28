import os
import unittest
from unittest.mock import patch

from db_services.MySQLHandler import MySQLHandler
from db_services.document import get_document_by_id, save_doc_to_db
from db_services.migrations import run_migrations


@unittest.skipUnless(os.environ.get('EXAMOR_DOCUMENT_INTEGRATION') == '1', 'requires isolated document test MySQL')
class DocumentIntegrationTests(unittest.TestCase):
	def test_migration_and_document_metadata(self):
		original_init = MySQLHandler.__init__

		def use_test_database(handler):
			original_init(handler)
			handler.config['host'] = 'examor-document-test-db'
			handler.config['port'] = '3306'

		with patch.object(MySQLHandler, '__init__', use_test_database):
			db = MySQLHandler()
			run_migrations()
			run_migrations()
			versions = db.execute_query('SELECT version, name FROM examor_schema_migrations ORDER BY version')
			self.assertEqual([(row['version'], row['name']) for row in versions], [(1, 'profile_provider_fields'), (2, 'document_page_metadata'), (3, 'answer_history')])
			note_id = db.insert_table_data('INSERT INTO t_note (name) VALUES (%s)', ('Synthetic note',))
			file_id = db.insert_table_data('INSERT INTO t_file (note_id, file_name) VALUES (%s, %s)', (note_id, 'synthetic.pdf'))
			legacy_id = save_doc_to_db(note_id, file_id, 'old.md', 'legacy text')
			pdf_id = save_doc_to_db(note_id, file_id, 'synthetic.pdf', 'page three', 'pdf', 3, 3)
			legacy = get_document_by_id(legacy_id)
			pdf = get_document_by_id(pdf_id)
			self.assertEqual((legacy['source_type'], legacy['page_start'], legacy['page_end']), (None, None, None))
			self.assertEqual((pdf['source_type'], pdf['page_start'], pdf['page_end']), ('pdf', 3, 3))

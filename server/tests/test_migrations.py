import unittest
from unittest.mock import MagicMock, patch

from db_services import migrations


class MigrationRunnerTests(unittest.TestCase):
	def setUp(self):
		self.db = MagicMock()
		self.db.cursor.fetchone.side_effect = [{'acquired': 1}, {'count': 0}]
		self.db.cursor.fetchall.return_value = []
		self.migrate = MagicMock()
		self.db_patch = patch.object(migrations, 'MySQLHandler', return_value=self.db)
		self.migration_patch = patch.object(migrations, '_MIGRATIONS', ((1, 'profile', self.migrate),))
		self.db_patch.start()
		self.migration_patch.start()
		self.addCleanup(self.db_patch.stop)
		self.addCleanup(self.migration_patch.stop)

	def test_new_migration_is_recorded_after_success(self):
		migrations.run_migrations()
		self.migrate.assert_called_once_with()
		self.db.cursor.execute.assert_any_call(
			'INSERT INTO examor_schema_migrations (version, name) VALUES (%s, %s)',
			(1, 'profile'),
		)
		self.assertEqual(self.db.conn.commit.call_count, 2)
		self.db.cursor.execute.assert_any_call('SELECT RELEASE_LOCK(%s)', (migrations._LOCK_NAME,))
		self.db.disconnect_from_mysql.assert_called_once()

	def test_applied_migration_is_not_repeated(self):
		self.db.cursor.fetchone.side_effect = [{'acquired': 1}, {'count': 1}]
		self.db.cursor.fetchall.return_value = [{'version': 1, 'name': 'profile'}]
		migrations.run_migrations()
		self.migrate.assert_not_called()
		self.db.conn.commit.assert_not_called()

	def test_failure_does_not_record_version_and_releases_lock(self):
		self.migrate.side_effect = RuntimeError('migration failed')
		with self.assertRaisesRegex(RuntimeError, 'migration failed'):
			migrations.run_migrations()
		self.assertFalse(any('INSERT INTO examor_schema_migrations' in call.args[0]
							 for call in self.db.cursor.execute.call_args_list))
		self.db.cursor.execute.assert_any_call('SELECT RELEASE_LOCK(%s)', (migrations._LOCK_NAME,))
		self.db.disconnect_from_mysql.assert_called_once()

	def test_lock_failure_does_not_migrate(self):
		self.db.cursor.fetchone.side_effect = [{'acquired': 0}]
		with self.assertRaisesRegex(RuntimeError, 'migration lock'):
			migrations.run_migrations()
		self.migrate.assert_not_called()
		self.db.disconnect_from_mysql.assert_called_once()

	def test_unknown_migration_blocks_startup(self):
		self.db.cursor.fetchall.return_value = [{'version': 2, 'name': 'future'}]
		with self.assertRaisesRegex(RuntimeError, 'version: 2'):
			migrations.run_migrations()
		self.migrate.assert_not_called()
		self.db.disconnect_from_mysql.assert_called_once()

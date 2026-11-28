from db_services.MySQLHandler import MySQLHandler
from db_services.answer_history_migration import migrate_answer_history
from db_services.document_migration import migrate_document
from db_services.profile_migration import migrate_profile
from db_services.pdf_original_migration import migrate_pdf_original


_MIGRATIONS = (
	(1, 'profile_provider_fields', migrate_profile),
	(2, 'document_page_metadata', migrate_document),
	(3, 'answer_history', migrate_answer_history),
	(4, 'pdf_original', migrate_pdf_original),
)
_LOCK_NAME = 'examor_schema_migrations'


def run_migrations():
	db = MySQLHandler()
	locked = False
	try:
		db.connect_to_mysql()
		db.cursor.execute('SELECT GET_LOCK(%s, %s) AS acquired', (_LOCK_NAME, 30))
		result = db.cursor.fetchone()
		if not result or result['acquired'] != 1:
			raise RuntimeError('Could not acquire database migration lock')
		locked = True
		db.cursor.execute(
			'SELECT COUNT(*) AS count FROM information_schema.TABLES '
			'WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s',
			('examor_schema_migrations',),
		)
		if db.cursor.fetchone()['count'] == 0:
			db.cursor.execute(
				'CREATE TABLE examor_schema_migrations ('
				'version INT NOT NULL PRIMARY KEY, '
				'name VARCHAR(128) NOT NULL, '
				'applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)'
			)
			db.conn.commit()
		db.cursor.execute('SELECT version, name FROM examor_schema_migrations')
		applied = {row['version']: row['name'] for row in db.cursor.fetchall()}
		known = {version: name for version, name, _ in _MIGRATIONS}
		for version, name in applied.items():
			if version not in known or known[version] != name:
				raise RuntimeError(f'Unknown or mismatched database migration version: {version}')
		for version, name, migrate in _MIGRATIONS:
			if version in applied:
				continue
			migrate()
			db.cursor.execute(
				'INSERT INTO examor_schema_migrations (version, name) VALUES (%s, %s)',
				(version, name),
			)
			db.conn.commit()
	finally:
		try:
			if locked:
				db.cursor.execute('SELECT RELEASE_LOCK(%s)', (_LOCK_NAME,))
		finally:
			db.disconnect_from_mysql()

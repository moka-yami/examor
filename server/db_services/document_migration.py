from db_services.MySQLHandler import MySQLHandler


_COLUMNS = {
	'source_type': 'ADD COLUMN source_type VARCHAR(20) NULL',
	'page_start': 'ADD COLUMN page_start INT NULL',
	'page_end': 'ADD COLUMN page_end INT NULL',
}


def migrate_document():
	db = MySQLHandler()
	columns = db.execute_query(
		'SELECT COLUMN_NAME FROM information_schema.COLUMNS '
		'WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s',
		('t_document',),
	)
	existing = {column['COLUMN_NAME'] for column in columns}
	if not existing:
		raise RuntimeError('t_document table does not exist; initialize the database first')
	for name, statement in _COLUMNS.items():
		if name not in existing:
			db.update_table_data(f'ALTER TABLE t_document {statement}')

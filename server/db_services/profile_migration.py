from db_services.MySQLHandler import MySQLHandler


_COLUMNS = {
	'geminiKey': "ADD COLUMN geminiKey VARCHAR(512) DEFAULT ''",
	'geminiModel': "ADD COLUMN geminiModel VARCHAR(128) DEFAULT 'gemini-4-hydrogen'",
}

_WIDEN = {
	'openaiKey': 512,
	'anthropicKey': 512,
	'openaiModel': 128,
	'anthropicModel': 128,
}


def migrate_profile():
	db = MySQLHandler()
	columns = db.execute_query(
		'SELECT COLUMN_NAME, CHARACTER_MAXIMUM_LENGTH, IS_NULLABLE, COLUMN_DEFAULT '
		'FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s',
		('t_profile',),
	)
	existing = {column['COLUMN_NAME']: column for column in columns}
	if not existing:
		raise RuntimeError('t_profile table does not exist; initialize the database first')
	for name, statement in _COLUMNS.items():
		if name not in existing:
			db.update_table_data(f'ALTER TABLE t_profile {statement}')
	for name, length in _WIDEN.items():
		column = existing.get(name)
		if column and column['CHARACTER_MAXIMUM_LENGTH'] is not None and column['CHARACTER_MAXIMUM_LENGTH'] < length:
			nullable = 'NULL' if column['IS_NULLABLE'] == 'YES' else 'NOT NULL'
			db.update_table_data(
				f'ALTER TABLE t_profile MODIFY COLUMN {name} VARCHAR({length}) {nullable} DEFAULT %s',
				(column['COLUMN_DEFAULT'],),
			)

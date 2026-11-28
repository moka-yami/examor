from db_services.MySQLHandler import MySQLHandler


def migrate_pdf_original():
	db = MySQLHandler()
	columns = db.execute_query(
		'SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE FROM information_schema.COLUMNS '
		'WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s', ('t_pdf_original',),
	)
	if not columns:
		db.update_table_data('''
			CREATE TABLE t_pdf_original (
				file_id INT NOT NULL PRIMARY KEY,
				content LONGBLOB NOT NULL,
				CONSTRAINT t_pdf_original_file_fk FOREIGN KEY (file_id)
					REFERENCES t_file(id) ON DELETE CASCADE ON UPDATE CASCADE
			) ENGINE=InnoDB
		''')
		return
	actual = {column['COLUMN_NAME']: column for column in columns}
	if set(actual) != {'file_id', 'content'} or actual['file_id']['DATA_TYPE'] != 'int' or actual['content']['DATA_TYPE'] != 'longblob' or any(column['IS_NULLABLE'] != 'NO' for column in columns):
		raise RuntimeError('Existing t_pdf_original has an incompatible schema')
	keys = db.execute_query(
		'SELECT k.REFERENCED_TABLE_NAME, k.REFERENCED_COLUMN_NAME, r.DELETE_RULE '
		'FROM information_schema.KEY_COLUMN_USAGE k JOIN information_schema.REFERENTIAL_CONSTRAINTS r '
		'ON k.CONSTRAINT_SCHEMA = r.CONSTRAINT_SCHEMA AND k.CONSTRAINT_NAME = r.CONSTRAINT_NAME '
		'WHERE k.TABLE_SCHEMA = DATABASE() AND k.TABLE_NAME = %s AND k.COLUMN_NAME = %s',
		('t_pdf_original', 'file_id'),
	)
	if not any(key['REFERENCED_TABLE_NAME'] == 't_file' and key['REFERENCED_COLUMN_NAME'] == 'id' and key['DELETE_RULE'] == 'CASCADE' for key in keys):
		raise RuntimeError('Existing t_pdf_original has an incompatible foreign key')

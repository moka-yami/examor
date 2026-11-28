from db_services.MySQLHandler import MySQLHandler


_CREATE_HISTORY = '''
CREATE TABLE t_answer_history (
	id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
	question_id INT NOT NULL,
	answer TEXT NOT NULL,
	feedback TEXT NOT NULL,
	score TINYINT NOT NULL,
	answered_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
	CONSTRAINT t_answer_history_question_fk FOREIGN KEY (question_id)
		REFERENCES t_question(id) ON DELETE CASCADE ON UPDATE CASCADE,
	CONSTRAINT t_answer_history_score_check CHECK (score BETWEEN 0 AND 10),
	INDEX t_answer_history_question_time_idx (question_id, answered_at, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
'''


def migrate_answer_history():
	db = MySQLHandler()
	columns = db.execute_query(
		'SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE FROM information_schema.COLUMNS '
		'WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s', ('t_answer_history',),
	)
	if not columns:
		db.update_table_data(_CREATE_HISTORY)
		return
	expected = {'id': 'bigint', 'question_id': 'int', 'answer': 'text', 'feedback': 'text', 'score': 'tinyint', 'answered_at': 'datetime'}
	actual = {column['COLUMN_NAME']: column for column in columns}
	if set(actual) != set(expected) or any(actual[name]['DATA_TYPE'] != kind or actual[name]['IS_NULLABLE'] != 'NO' for name, kind in expected.items()):
		raise RuntimeError('Existing t_answer_history has an incompatible schema')
	foreign_keys = db.execute_query(
		'SELECT REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE '
		'WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s',
		('t_answer_history', 'question_id'),
	)
	if not any(key['REFERENCED_TABLE_NAME'] == 't_question' and key['REFERENCED_COLUMN_NAME'] == 'id' for key in foreign_keys):
		raise RuntimeError('Existing t_answer_history has an incompatible foreign key')

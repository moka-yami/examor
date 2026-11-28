from datetime import date

from db_services.MySQLHandler import MySQLHandler


def get_stats(note_id: int, today: date):
	query = """
		SELECT COUNT(q.id) AS total,
			   COUNT(CASE WHEN q.id IS NOT NULL AND q.push_date IS NULL THEN 1 END) AS unlearned,
			   COUNT(CASE WHEN q.push_date = %s THEN 1 END) AS today,
			   COUNT(CASE WHEN q.push_date < %s THEN 1 END) AS overdue
		FROM t_note n
		LEFT JOIN t_document d ON d.note_id = n.id
		LEFT JOIN t_question q ON q.document_id = d.id
		WHERE n.id = %s
		GROUP BY n.id
	"""
	return MySQLHandler().execute_query(query, (today, today, note_id), single=True)


def get_due_questions(note_id: int, today: date, limit: int):
	query = """
		SELECT q.id, q.content, q.question_type, q.push_date
		FROM t_question q
		JOIN t_document d ON d.id = q.document_id
		WHERE d.note_id = %s AND q.push_date <= %s
		ORDER BY q.push_date ASC, q.id ASC
		LIMIT %s
	"""
	return MySQLHandler().execute_query(query, (note_id, today, limit))

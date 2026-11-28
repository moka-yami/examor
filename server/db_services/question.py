import os
import datetime
from mysql.connector.constants import ClientFlag

from db_services.MySQLHandler import MySQLHandler


def get_question_by_id(id: int):
    query = """
            SELECT *
            FROM t_question
            WHERE id = %s
            """
    data = (id, )
    return MySQLHandler().execute_query(query, data, single=True)


def get_latest_answer(id: int):
    return MySQLHandler().execute_query(
        'SELECT answer, feedback FROM t_answer_history WHERE question_id = %s ORDER BY answered_at DESC, id DESC LIMIT 1',
        (id,), single=True,
    )


def get_answer_history(id: int, offset: int = 0, limit: int = 21):
    return MySQLHandler().execute_query(
        'SELECT id, answer, feedback, score, answered_at FROM t_answer_history '
        'WHERE question_id = %s ORDER BY answered_at DESC, id DESC LIMIT %s OFFSET %s',
        (id, limit, offset),
    )


def save_question_to_db(
    question_content: str,
    document_id: int,
    question_type: str,
    designated_role: str
):
    query = """
            INSERT INTO t_question (content, document_id, designated_role, question_type) 
            VALUES (%s, %s, %s, %s)
            """
    data = (
        question_content,
        document_id,
        designated_role,
        question_type,
    )
    MySQLHandler().insert_table_data(query, data)


async def update_question_state(
    id: int,
    answer: str,
    feedback: str,
    score: int,
    push_date: str
):
    if type(score) is not int or not 0 <= score <= 10:
        raise ValueError('Score must be an integer between 0 and 10')
    query = """
            UPDATE t_question
            SET last_answer = %s, progress = progress + %s, is_answered_today = %s, push_date = %s
            WHERE id = %s;
            """
    data = (f"{answer} ||| {feedback}", score, "1", push_date, id, )
    db = MySQLHandler()
    db.config['client_flags'] = [ClientFlag.FOUND_ROWS]
    try:
        db.connect_to_mysql()
        db.cursor.execute(query, data)
        if db.cursor.rowcount != 1:
            raise ValueError('Question no longer exists')
        db.cursor.execute(
            'INSERT INTO t_answer_history (question_id, answer, feedback, score) VALUES (%s, %s, %s, %s)',
            (id, answer, feedback, score),
        )
        db.conn.commit()
    except BaseException:
        db._rollback()
        raise
    finally:
        db.disconnect_from_mysql()


def get_random_question_info():
    query = """
            SELECT *
            FROM t_question
            WHERE is_answered_today != '1' AND is_pushed_today = '0'
            ORDER BY RAND()
            LIMIT 1;
            """
    return MySQLHandler().execute_query(query, single=True)


def get_expired_questions(note_id: int, question_amount: int):
    now_date = datetime.date.today().strftime('%Y-%m-%d')
    query = """
            SELECT q.*
            FROM t_question q
            JOIN t_document d ON q.document_id = d.id
            WHERE d.note_id = %s AND q.push_date < %s
            ORDER BY q.push_date DESC
            LIMIT %s;
            """
    data = (note_id, now_date, question_amount, )
    return MySQLHandler().execute_query(query, data)


def get_today_questions(note_id: int, gap_count: int):
    now_date = datetime.date.today().strftime('%Y-%m-%d')
    query = """
            SELECT q.*
            FROM t_question q
            JOIN t_document d ON q.document_id = d.id
            WHERE d.note_id = %s AND q.push_date = %s
            LIMIT %s;            
            """
    data = (note_id, now_date, gap_count, )
    return MySQLHandler().execute_query(query, data)


def get_supplement_questions(note_id: int, gap_count: int):
    query = """
            SELECT q.*
            FROM t_question q
            JOIN t_document d ON q.document_id = d.id
            WHERE d.note_id = %s AND q.push_date IS NULL AND q.is_pushed_today = '0'
            ORDER BY RAND()
            LIMIT %s;                
            """
    data = (note_id, gap_count, )
    questions = MySQLHandler().execute_query(query, data)

    if questions:
        question_ids = [question['id'] for question in questions]
        update_query = """
                        UPDATE t_question
                        SET is_pushed_today = '1'
                        WHERE id IN ({});
                        """.format(','.join(map(str, question_ids)))
        MySQLHandler().update_table_data(update_query)

    return questions

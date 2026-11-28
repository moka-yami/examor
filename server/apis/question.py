import db_services as _dbs_
import llm_services as _llms_

from utils import api_result, types


def examine_question(data: types.AnswerQuestion):
    question_info = _dbs_.question.get_question_by_id(data.id)
    document_info = _dbs_.document.get_document_by_id(
        question_info["document_id"])

    chain = _llms_.Chain(
        prompt_language=data.language,
        prompt_type="answer_examine",
        streaming=True
    )

    return chain.aexamine_answer(
        quesiton_id=data.id,
        context=document_info["document"],
        question=question_info["content"],
        role=question_info["designated_role"],
        question_type=question_info["question_type"],
        answer=data.answer
    )


def get_last_answer(id: int):
    question_info = _dbs_.question.get_question_by_id(id)
    if not question_info:
        return api_result.error('Question not found')
    return api_result.success(question_info["last_answer"])


def get_latest_record(id: int):
    question = _dbs_.question.get_question_by_id(id)
    if not question:
        return api_result.error('Question not found')
    record = _dbs_.question.get_latest_answer(id)
    if not record and question.get('last_answer'):
        answer, _, feedback = question['last_answer'].partition('|||')
        record = {'answer': answer.strip(), 'feedback': feedback.strip()}
    return api_result.success(record)


def get_answer_history(id: int, offset: int = 0):
    question = _dbs_.question.get_question_by_id(id)
    if not question:
        return api_result.error('Question not found')
    rows = _dbs_.question.get_answer_history(id, offset=offset, limit=21)
    has_more = len(rows) > 20
    records = rows[:20]
    if offset == 0 and not records and question.get('last_answer'):
        answer, _, feedback = question['last_answer'].partition('|||')
        records = [{'id': None, 'answer': answer.strip(), 'feedback': feedback.strip(),
                    'score': None, 'answered_at': None}]
    return api_result.success({'records': records, 'has_more': has_more})


def get_document(id: int):
    question_info = _dbs_.question.get_question_by_id(id)
    document_info = _dbs_.document.get_document_by_id(
        question_info["document_id"])
    return api_result.success(document_info["document"])


def get_document_source(id: int):
    question_info = _dbs_.question.get_question_by_id(id)
    if not question_info:
        return api_result.error('Question not found')
    document = _dbs_.document.get_document_by_id(question_info['document_id'])
    if not document:
        return api_result.error('Document not found')
    has_pdf = document.get('source_type') == 'pdf' and _dbs_.file.has_pdf_original(document['file_id'])
    return api_result.success({
        'text': document['document'],
        'source_type': document.get('source_type'),
        'page_start': document.get('page_start'),
        'page_end': document.get('page_end'),
        'has_pdf': bool(has_pdf),
    })


def get_source_pdf(id: int):
    question = _dbs_.question.get_question_by_id(id)
    if not question:
        return None
    document = _dbs_.document.get_document_by_id(question['document_id'])
    if not document or document.get('source_type') != 'pdf':
        return None
    return _dbs_.file.get_pdf_original(document['file_id'])


def get_random_question():
    question_info = _dbs_.question.get_random_question_info()

    if (question_info is None):
        return api_result.success("empty")

    document_info = _dbs_.document.get_document_by_id(
        question_info["document_id"])
    note_info = _dbs_.note.get_note_by_id(document_info["note_id"])

    return api_result.success({
        "id": question_info["id"],
        "content": question_info["content"],
        "designated_role": question_info["designated_role"],
        "question_type": question_info["question_type"],
        "progress": question_info["progress"],
        "note_name": note_info["name"]
    })

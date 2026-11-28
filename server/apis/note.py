import os
import db_services as _dbs_

from fastapi import File, Form, UploadFile

from utils import api_result, types, upload_file


# Get notes list
def get_notes():
    res = _dbs_.note.get_all_notes()
    return api_result.success(res)


# Get note info
def get_note(id: int):
    res = _dbs_.note.get_note_by_id(id)
    return api_result.success(res)


# Get file list by note id
def get_files_by_id(id: int):
    res = _dbs_.note.get_all_files_by_id(id)
    return api_result.success(res)


# Get question list by note id
def get_questions_by_note_id(note_id: int):
    LIMIT_QUESTIONS = int(os.environ["QUESTION_AMOUNT"])

    expired_questions = _dbs_.question.get_expired_questions(
        note_id, LIMIT_QUESTIONS)
    gap = 0 if LIMIT_QUESTIONS - \
        len(expired_questions) < 0 else LIMIT_QUESTIONS - len(expired_questions)

    today_questions = _dbs_.question.get_today_questions(note_id, gap)
    gap = 0 if gap - \
        len(today_questions) < 0 else gap - len(today_questions)

    supplement_questions = _dbs_.question.get_supplement_questions(
        note_id,
        gap
    )

    return api_result.success({
        "expired": expired_questions,
        "today":  today_questions,
        "supplement": supplement_questions
    })


# Add new note
async def add_note(
    language: str = Form(),
    noteName: str = Form(),
    questionType: str = Form(),
    uploadType: str = Form(),
    files: list[UploadFile] = File(default=None),
    notionId: str = Form(default=None),
    questionCounts: list[int] = None,
):
    if uploadType == 'files':
        error = _validate_files(files)
        if error:
            return api_result.error(error)
        error = _validate_counts(files, questionCounts)
        if error:
            return api_result.error(error)

    # Check for duplicate note names
    if (_dbs_.note.is_duplicate(noteName)):
        return api_result.error("The same note name cannot be created repeatedly")

    # Handle the 'files' upload type
    if uploadType == 'files':
        return await _handle_files_upload(
            language=language,
            noteName=noteName,
            noteId=_dbs_.note.get_inserted_note_id(noteName),
            questionType=questionType,
            files=files,
            questionCounts=questionCounts,
            cleanup_empty_note=True
        )

    # Handle the 'notion' upload type
    if uploadType == 'notion':
        return await _handle_notion_upload(notionId)

    return api_result.success("Note added successfully")


# Add new files to note
async def add_file(
    noteId: int = Form(),
    noteName: str = Form(),
    language: str = Form(),
    questionType: str = Form(),
    uploadType: str = Form(),
    files: list[UploadFile] = File(default=None),
    notionId: str = Form(default=None),
    questionCounts: list[int] = None,
):
    # Handle the 'files' upload type
    if uploadType == 'files':
        error = _validate_files(files)
        if error:
            return api_result.error(error)
        error = _validate_counts(files, questionCounts)
        if error:
            return api_result.error(error)

        # Check for duplicate file names in the same note
        for file in files:
            if (_dbs_.file.is_duplicate(noteId, file.filename)):
                return api_result.error(f"The same file {file.filename} cannot be uploaded under one note")

        return await _handle_files_upload(
            language=language,
            noteName=noteName,
            noteId=noteId,
            questionType=questionType,
            files=files,
            questionCounts=questionCounts,
        )

    # TODO notion databse
    if uploadType == 'notion':
        return await _handle_notion_upload(notionId)

    return api_result.success("Files added successfully")


# Delete note by note id
def delete_note(id: int):
    _dbs_.note.delete_note(id)
    return api_result.success("Note deleted successfully")


# Update note icon
def update_note_icon(data: types.Icon):
    _dbs_.note.update_icon(data)
    return api_result.success("Icon updated successfully")


def _validate_files(files):
    if not files:
        return "At least one file must be uploaded"

    if len(files) > 3:
        return "You cannot upload more than three files at once"

    names = []
    for file in files:
        name = file.filename
        if not name or len(name) > 100 or '/' in name or '\\' in name:
            return "Invalid file name"
        if not name.lower().endswith(('.md', '.pdf')):
            return "Only Markdown (.md) and PDF (.pdf) files are supported"
        names.append(name)

    if len(set(names)) != len(names):
        return "The same file cannot be uploaded more than once"

    return None


def _validate_counts(files, counts):
    if counts is not None and (len(counts) != len(files) or any(type(count) is not int or not 1 <= count <= 30 for count in counts)):
        return 'Each file must have a question count between 1 and 30'
    return None


async def _handle_files_upload(language, noteName, noteId, questionType, files, cleanup_empty_note=False, questionCounts=None):
    completed = False
    try:
        # Call the upload file function
        kwargs = dict(
            language=language,
            questionType=questionType,
            noteId=noteId,
            noteName=noteName,
            files=files,
        )
        if questionCounts is not None:
            kwargs['questionCounts'] = questionCounts
        results = await upload_file(**kwargs)
        completed = True
        return api_result.success({'files': results or []})
    except Exception as e:
        return api_result.error(str(e), {'files': getattr(e, 'results', [])})
    finally:
        if cleanup_empty_note and not completed:
            _dbs_.note.delete_note_if_empty(noteId)


async def _handle_notion_upload(notionId):
    # TODO: Handle the notion database case here
    if notionId:
        pass
    return api_result.success("Notion upload handled successfully")

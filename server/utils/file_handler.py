import asyncio
import logging
import threading

from fastapi import UploadFile

import db_services as _dbs_
import llm_services as _llms_

from loaders import split_doc
from loaders.pdf import PdfError, extract_pdf_pages, render_pdf_page, split_pdf_pages
from llm_services.providers import ProviderError, recognize_image

logger = logging.getLogger(__name__)
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
_ocr_slots = threading.BoundedSemaphore(2)


class UploadSizeError(ValueError):
    pass


class UploadFilesError(Exception):
    def __init__(self, message, results):
        super().__init__(message)
        self.results = results


def _split_pdf(content: bytes):
    return extract_pdf_pages(content, ocr=True)


async def _ocr_pdf_pages(pages, content):
    total_bytes = sum(len(page.page_content.encode('utf-8')) for page in pages)
    for page in pages:
        if not page.metadata.pop('ocr_required', False):
            continue
        image = await asyncio.to_thread(render_pdf_page, content, page.metadata['page'])
        try:
            text = await asyncio.wait_for(recognize_image(image), timeout=60)
        except asyncio.TimeoutError:
            raise PdfError('PDF OCR page timed out') from None
        if text == '[NO_TEXT]':
            continue
        total_bytes += len(text.encode('utf-8'))
        if total_bytes > 4 * 1024 * 1024:
            raise PdfError('PDF extracted text exceeds the limit')
        page.page_content = text
    docs = split_pdf_pages(pages)
    if not docs:
        raise PdfError('PDF has no readable text')
    return docs


async def _process_pdf(content):
    if not _ocr_slots.acquire(blocking=False):
        raise PdfError('PDF processing is busy; please retry later')
    try:
        pages = await asyncio.to_thread(_split_pdf, content)
        try:
            return await asyncio.wait_for(_ocr_pdf_pages(pages, content), timeout=7200)
        except asyncio.TimeoutError:
            raise PdfError('PDF OCR timed out') from None
    finally:
        _ocr_slots.release()


async def upload_file(
    language: str,
    questionType: str,
    noteId: int,
    noteName: str,
    files: list[UploadFile],
    questionCounts: list[int] = None,
):
    """
    Uploads multiple files and generates questions based on their content.

    :param language: The language for generating questions.
    :param noteId: The ID of the note to associate with the files.
    :param noteName: The name of the note.
    :param files: A list of UploadFile objects representing the files to upload.
    :return: None
    """
    error_files = []
    completed_files = 0
    results = []

    for index, file in enumerate(files):
        filename = file.filename
        file_id = _dbs_.file.add_file_to_db(noteId, filename)
        completed = False

        try:
            file_content = await file.read(MAX_UPLOAD_BYTES + 1)
            if len(file_content) > MAX_UPLOAD_BYTES:
                raise UploadSizeError("File exceeds the 20 MiB limit")
            if filename.lower().endswith('.pdf'):
                docs = await _process_pdf(file_content)
                _dbs_.file.save_pdf_original(file_id, file_content)
            else:
                docs = split_doc(filename, file_content.decode('utf-8'))
            langchain_service = _llms_.Chain(
                note_id=noteId,
                file_id=file_id,
                filename=filename,
                prompt_language=language,
                prompt_type="question_generate"
            )
            target = questionCounts[index] if questionCounts is not None else None
            if target is None:
                question_count = await langchain_service.agenerate_questions(docs, noteName, questionType)
            else:
                question_count = await langchain_service.agenerate_questions(docs, noteName, questionType, target_count=target)
            if question_count == 0 and target is None:
                raise ValueError("No questions were generated")
            _dbs_.file.set_file_is_uploading_state(file_id, question_count)
            completed = True
            completed_files += 1
            results.append({'filename': filename, 'requested': target, 'generated': question_count})
        except Exception as error:
            logger.exception("Error processing uploaded file: %s", filename)
            if isinstance(error, (ProviderError, UploadSizeError, PdfError)):
                error_files.append(f"{filename}: {error}")
            elif isinstance(error, UnicodeDecodeError):
                error_files.append(f"{filename}: File must be UTF-8 encoded")
            else:
                error_files.append(filename)
        finally:
            if not completed:
                _dbs_.file.delete_file(file_id)

    if error_files:
        error_messages = "\n".join([f"{f}" for f in error_files])
        partial_message = " Successfully processed files were kept." if completed_files else ""
        raise UploadFilesError(
            f"Error: \n{error_messages} could not be processed. Check the file format and server logs.{partial_message}", results)
    return results

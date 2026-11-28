import json
import subprocess
import sys
import threading
from pathlib import Path

from langchain.schema import Document

from .share import MAX_TOKEN, len_token


MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 200
MAX_DOCUMENT_BYTES = 65535
PDF_TIMEOUT_SECONDS = 20
MAX_CONCURRENT_PDF_EXTRACTIONS = 2
_pdf_slots = threading.BoundedSemaphore(MAX_CONCURRENT_PDF_EXTRACTIONS)
PDF_ERRORS = {
	'encrypted': 'Encrypted PDF files are not supported',
	'pages': 'PDF exceeds the 200-page limit',
	'text_limit': 'PDF extracted text exceeds the limit',
	'empty': 'PDF has no extractable text; OCR is not supported',
	'ocr_pages': 'PDF exceeds the 100-page OCR limit, including blank pages',
	'ocr_image': 'PDF page image exceeds the OCR size limit',
	'memory': 'PDF exceeds the extraction memory limit',
	'invalid': 'Invalid or damaged PDF file',
}


class PdfError(ValueError):
	pass


def _run_worker(content: bytes, mode: list[str]) -> dict:
	if len(content) > MAX_PDF_BYTES:
		raise PdfError('PDF exceeds the 20 MiB limit')
	if not content.startswith(b'%PDF-'):
		raise PdfError('Invalid PDF file')

	if not sys.platform.startswith('linux'):
		raise PdfError('PDF extraction requires a supported Linux environment')
	if not _pdf_slots.acquire(blocking=False):
		raise PdfError('PDF extraction is busy; please retry later')
	try:
		command = [sys.executable, str(Path(__file__).with_name('pdf_worker.py')), str(MAX_PDF_PAGES)]
		command.extend(mode)
		result = subprocess.run(
			command,
			input=content, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
			timeout=PDF_TIMEOUT_SECONDS, check=False,
		)
	except subprocess.TimeoutExpired:
		raise PdfError('PDF extraction timed out') from None
	except OSError:
		raise PdfError('PDF extraction could not start') from None
	finally:
		_pdf_slots.release()
	if result.returncode != 0:
		raise PdfError('PDF extraction failed or exceeded its resource limits')
	try:
		payload = json.loads(result.stdout)
	except (KeyError, TypeError, ValueError):
		raise PdfError('PDF extraction returned an invalid response') from None
	if not isinstance(payload, dict):
		raise PdfError('PDF extraction returned an invalid response')
	if 'error' in payload:
		raise PdfError(PDF_ERRORS.get(payload['error'], 'PDF extraction failed'))
	return payload


def extract_pdf_pages(content: bytes, ocr: bool = False) -> list[Document]:
	payload = _run_worker(content, ['ocr'] if ocr else [])
	try:
		return [Document(page_content=page.get('text', ''), metadata={
			'page': page['page'], 'source_type': 'pdf',
			'page_start': page['page'], 'page_end': page['page'],
			**({'ocr_required': True} if page.get('ocr') is True else {}),
		}) for page in payload['pages']]
	except (KeyError, TypeError, ValueError):
		raise PdfError('PDF extraction returned an invalid response') from None


def render_pdf_page(content: bytes, page: int) -> str:
	payload = _run_worker(content, ['render', str(page)])
	image = payload.get('image')
	if not isinstance(image, str) or not image:
		raise PdfError('PDF rendering returned an invalid response')
	return image


def split_pdf_pages(pages: list[Document]) -> list[Document]:
	chunks = []
	for page in pages:
		pending = [page.page_content]
		while pending:
			text = pending.pop()
			if not text:
				continue
			if len(text.encode('utf-8')) <= MAX_DOCUMENT_BYTES and len_token(text) <= MAX_TOKEN:
				chunks.append(Document(page_content=text, metadata=dict(page.metadata)))
				continue
			if len(text) <= 1:
				raise PdfError('PDF text cannot be split within document limits')
			midpoint = len(text) // 2
			pending.extend((text[midpoint:], text[:midpoint]))
	return chunks

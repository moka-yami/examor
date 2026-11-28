import io
import json
import base64
import resource
import sys


MAX_MEMORY_BYTES = 512 * 1024 * 1024
MAX_CPU_SECONDS = 15
MAX_TEXT_BYTES = 4 * 1024 * 1024
MAX_OCR_PAGES = 100
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_DIMENSION = 2000


def render_page(content, number, max_pages):
	import fitz
	with fitz.open(stream=content, filetype='pdf') as document:
		if document.is_encrypted:
			return {'error': 'encrypted'}
		if len(document) > max_pages or number < 1 or number > len(document):
			return {'error': 'invalid'}
		page = document[number - 1]
		width, height = page.rect.width, page.rect.height
		if width <= 0 or height <= 0:
			return {'error': 'invalid'}
		scale = min(2, MAX_IMAGE_DIMENSION / max(width, height))
		pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
		image = pixmap.tobytes('jpeg', jpg_quality=80)
		if len(image) > MAX_IMAGE_BYTES:
			return {'error': 'ocr_image'}
		return {'image': base64.b64encode(image).decode('ascii')}


def main():
	try:
		resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY_BYTES, MAX_MEMORY_BYTES))
		resource.setrlimit(resource.RLIMIT_CPU, (MAX_CPU_SECONDS, MAX_CPU_SECONDS))
		from pypdf import PdfReader

		max_pages = int(sys.argv[1])
		ocr = len(sys.argv) > 2 and sys.argv[2] == 'ocr'
		content = sys.stdin.buffer.read()
		if len(sys.argv) > 3 and sys.argv[2] == 'render':
			return render_page(content, int(sys.argv[3]), max_pages)
		reader = PdfReader(io.BytesIO(content), strict=True)
		if reader.is_encrypted:
			return {'error': 'encrypted'}
		if len(reader.pages) > max_pages:
			return {'error': 'pages'}
		pages = []
		total_bytes = 0
		empty_pages = []
		for number, page in enumerate(reader.pages, start=1):
			text = page.extract_text().strip()
			total_bytes += len(text.encode('utf-8'))
			if total_bytes > MAX_TEXT_BYTES:
				return {'error': 'text_limit'}
			if text:
				pages.append({'page': number, 'text': text})
			elif ocr:
				empty_pages.append(number)
				pages.append({'page': number, 'ocr': True})
		if len(empty_pages) > MAX_OCR_PAGES:
			return {'error': 'ocr_pages'}
		if not pages:
			return {'error': 'empty'}
		return {'pages': sorted(pages, key=lambda page: page['page'])}
	except MemoryError:
		return {'error': 'memory'}
	except Exception:
		return {'error': 'invalid'}


if __name__ == '__main__':
	sys.stdout.write(json.dumps(main(), ensure_ascii=True))

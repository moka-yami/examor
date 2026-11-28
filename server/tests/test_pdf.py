import unittest
import subprocess
import json
import os
import signal
import sys
import threading
import zlib
from io import BytesIO
from unittest.mock import patch, MagicMock

from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, EncodedStreamObject, NameObject, TextStringObject
from langchain.schema import Document

from loaders.pdf import MAX_PDF_BYTES, PdfError, extract_pdf_pages, split_pdf_pages


def make_pdf(texts, password=None, compressed=False):
	writer = PdfWriter()
	for text in texts:
		page = writer.add_blank_page(width=200, height=200)
		if text is not None:
			stream = DecodedStreamObject()
			stream.set_data(f'BT /F1 12 Tf 10 100 Td ({text}) Tj ET'.encode('ascii'))
			page[NameObject('/Contents')] = writer._add_object(stream.flate_encode() if compressed else stream)
			font = DictionaryObject({
				NameObject('/Type'): NameObject('/Font'),
				NameObject('/Subtype'): NameObject('/Type1'),
				NameObject('/BaseFont'): NameObject('/Helvetica'),
			})
			page[NameObject('/Resources')] = DictionaryObject({
				NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})
			})
	if password:
		writer.encrypt(password)
	output = BytesIO()
	writer.write(output)
	return output.getvalue()


def make_korean_pdf():
	writer = PdfWriter()
	page = writer.add_blank_page(width=200, height=200)
	cmap = DecodedStreamObject()
	cmap.set_data(b'/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n'
		b'/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n'
		b'/CMapName /TestUnicode def\n/CMapType 2 def\n'
		b'1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n'
		b'4 beginbfchar\n<0001> <D55C>\n<0002> <AE00>\n<0003> <BB38>\n<0004> <C11C>\nendbfchar\n'
		b'endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend')
	cid = DictionaryObject({
		NameObject('/Type'): NameObject('/Font'),
		NameObject('/Subtype'): NameObject('/CIDFontType2'),
		NameObject('/BaseFont'): NameObject('/SyntheticFont'),
		NameObject('/CIDSystemInfo'): DictionaryObject({
			NameObject('/Registry'): TextStringObject('Adobe'),
			NameObject('/Ordering'): TextStringObject('Identity'),
		}),
	})
	font = DictionaryObject({
		NameObject('/Type'): NameObject('/Font'),
		NameObject('/Subtype'): NameObject('/Type0'),
		NameObject('/BaseFont'): NameObject('/SyntheticFont'),
		NameObject('/Encoding'): NameObject('/Identity-H'),
		NameObject('/DescendantFonts'): ArrayObject([writer._add_object(cid)]),
		NameObject('/ToUnicode'): writer._add_object(cmap),
	})
	page[NameObject('/Resources')] = DictionaryObject({
		NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})
	})
	stream = DecodedStreamObject()
	stream.set_data(b'BT /F1 12 Tf 10 100 Td <0001000200030004> Tj ET')
	page[NameObject('/Contents')] = writer._add_object(stream.flate_encode())
	output = BytesIO()
	writer.write(output)
	return output.getvalue()


def make_expanding_pdf():
	compressor = zlib.compressobj()
	parts = [compressor.compress(b'BT /F1 12 Tf (')]
	for _ in range(160):
		parts.append(compressor.compress(b'x' * (1024 * 1024)))
	parts.extend((compressor.compress(b') Tj ET'), compressor.flush()))
	writer = PdfWriter()
	page = writer.add_blank_page(width=200, height=200)
	stream = EncodedStreamObject()
	stream[NameObject('/Filter')] = NameObject('/FlateDecode')
	stream._data = b''.join(parts)
	page[NameObject('/Contents')] = writer._add_object(stream)
	output = BytesIO()
	writer.write(output)
	return output.getvalue()


class PdfTests(unittest.TestCase):
	@unittest.skipUnless(sys.platform.startswith('linux'), 'requires Linux PDF worker')
	def test_korean_tounicode_pdf_text_and_page(self):
		pages = extract_pdf_pages(make_korean_pdf())
		self.assertEqual([(page.page_content, page.metadata['page_start'], page.metadata['page_end']) for page in pages],
			[('한글문서', 1, 1)])

	def test_text_and_original_page_numbers_are_preserved(self):
		pages = extract_pdf_pages(make_pdf(['first page', None, 'third page']))
		self.assertEqual([page.page_content for page in pages], ['first page', 'third page'])
		self.assertEqual([page.metadata['page'] for page in pages], [1, 3])
		self.assertEqual([(page.metadata['source_type'], page.metadata['page_start'], page.metadata['page_end']) for page in pages],
			[('pdf', 1, 1), ('pdf', 3, 3)])

	def test_compressed_page_text_is_extracted(self):
		pages = extract_pdf_pages(make_pdf(['compressed page'], compressed=True))
		self.assertEqual([(page.page_content, page.metadata['page']) for page in pages], [('compressed page', 1)])

	@unittest.skipUnless(sys.platform.startswith('linux'), 'requires Linux resource limits')
	def test_compressed_page_obeys_text_limit(self):
		code = (
			'import importlib.util,json; '
			's=importlib.util.spec_from_file_location("worker", "loaders/pdf_worker.py"); '
			'w=importlib.util.module_from_spec(s); s.loader.exec_module(w); '
			'w.MAX_TEXT_BYTES=3; print(json.dumps(w.main()))'
		)
		result = subprocess.run([sys.executable, '-c', code, '200'], input=make_pdf(['long text'], compressed=True),
			stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10, check=True)
		self.assertEqual(json.loads(result.stdout), {'error': 'text_limit'})

	@unittest.skipUnless(sys.platform.startswith('linux') and os.getenv('EXAMOR_PDF_RESOURCE_TESTS') == '1',
		'requires an isolated resource-limited Linux container')
	def test_compressed_page_exceeds_worker_memory_limit(self):
		code = (
			'import importlib.util,json; '
			's=importlib.util.spec_from_file_location("worker", "loaders/pdf_worker.py"); '
			'w=importlib.util.module_from_spec(s); s.loader.exec_module(w); '
			'w.MAX_MEMORY_BYTES=96*1024*1024; print(json.dumps(w.main()))'
		)
		result = subprocess.run([sys.executable, '-c', code, '200'], input=make_expanding_pdf(),
			stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15, check=True)
		self.assertEqual(json.loads(result.stdout), {'error': 'memory'})

	def test_invalid_and_damaged_files_are_rejected(self):
		for content in (b'not a PDF', b'%PDF-1.7\ntruncated'):
			with self.subTest(content=content), self.assertRaises(PdfError):
				extract_pdf_pages(content)

	def test_encrypted_pdf_is_rejected(self):
		with self.assertRaisesRegex(PdfError, 'Encrypted'):
			extract_pdf_pages(make_pdf(['secret'], password='password'))

	def test_empty_pdf_explains_ocr_is_unsupported(self):
		with self.assertRaisesRegex(PdfError, 'OCR'):
			extract_pdf_pages(make_pdf([None]))

	def test_page_limit_is_checked_before_extracting(self):
		with patch('loaders.pdf.MAX_PDF_PAGES', 1):
			with self.assertRaisesRegex(PdfError, '200-page'):
				extract_pdf_pages(make_pdf([None, None]))

	def test_size_limit(self):
		with self.assertRaisesRegex(PdfError, '20 MiB'):
			extract_pdf_pages(b'%PDF-' + b'x' * MAX_PDF_BYTES)

	def test_unsupported_platform_fails_closed(self):
		with patch('loaders.pdf.sys.platform', 'win32'):
			with self.assertRaisesRegex(PdfError, 'Linux'):
				extract_pdf_pages(b'%PDF-test')

	def test_timeout_and_worker_failures_do_not_expose_details(self):
		with patch('loaders.pdf.sys.platform', 'linux'), \
			 patch('loaders.pdf.subprocess.run', side_effect=subprocess.TimeoutExpired('secret', 1)):
			with self.assertRaisesRegex(PdfError, 'timed out') as error:
				extract_pdf_pages(b'%PDF-test')
			self.assertNotIn('secret', str(error.exception))
		with patch('loaders.pdf.sys.platform', 'linux'), \
			 patch('loaders.pdf.subprocess.run', return_value=MagicMock(returncode=1, stdout=b'secret')):
			with self.assertRaises(PdfError) as error:
				extract_pdf_pages(b'%PDF-test')
			self.assertNotIn('secret', str(error.exception))

	def test_worker_text_limit_is_reported(self):
		with patch('loaders.pdf.sys.platform', 'linux'), \
			 patch('loaders.pdf.subprocess.run', return_value=MagicMock(returncode=0, stdout=b'{"error":"text_limit"}')):
			with self.assertRaisesRegex(PdfError, 'text exceeds'):
				extract_pdf_pages(b'%PDF-test')

	@unittest.skipUnless(sys.platform.startswith('linux'), 'requires Linux resource limits')
	def test_worker_applies_os_limits_and_text_limit(self):
		code = (
			'import importlib.util,json,resource; '
			's=importlib.util.spec_from_file_location("worker", "loaders/pdf_worker.py"); '
			'w=importlib.util.module_from_spec(s); s.loader.exec_module(w); '
			'w.MAX_TEXT_BYTES=3; result=w.main(); '
			'print(json.dumps({"result":result,"as":resource.getrlimit(resource.RLIMIT_AS),'
			'"cpu":resource.getrlimit(resource.RLIMIT_CPU)}))'
		)
		result = subprocess.run([sys.executable, '-c', code, '200'], input=make_pdf(['long text']),
			stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10, check=True)
		payload = json.loads(result.stdout)
		self.assertEqual(payload['result'], {'error': 'text_limit'})
		self.assertEqual(payload['as'], [512 * 1024 * 1024] * 2)
		self.assertEqual(payload['cpu'], [15, 15])

	@unittest.skipUnless(sys.platform.startswith('linux'), 'requires Linux resource limits')
	def test_limit_setup_failure_does_not_start_parser(self):
		code = (
			'import importlib.util,json; from unittest.mock import patch; import pypdf; '
			's=importlib.util.spec_from_file_location("worker", "loaders/pdf_worker.py"); '
			'w=importlib.util.module_from_spec(s); s.loader.exec_module(w); '
			'exec("with patch.object(w.resource, \'setrlimit\', side_effect=OSError()), "'
			'"patch.object(pypdf, \'PdfReader\') as reader:\\n result=w.main()\\n "'
			'"print(json.dumps([result, reader.called]))")'
		)
		result = subprocess.run([sys.executable, '-c', code, '200'], input=b'%PDF-test',
			stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10, check=True)
		self.assertEqual(json.loads(result.stdout), [{'error': 'invalid'}, False])

	@unittest.skipUnless(sys.platform.startswith('linux') and os.getenv('EXAMOR_PDF_RESOURCE_TESTS') == '1',
		'requires an isolated resource-limited Linux container')
	def test_worker_memory_exhaustion_is_caught(self):
		code = (
			'import importlib.util,json,sys,types; '
			's=importlib.util.spec_from_file_location("worker", "loaders/pdf_worker.py"); '
			'w=importlib.util.module_from_spec(s); s.loader.exec_module(w); '
			'w.MAX_MEMORY_BYTES=96*1024*1024; '
			'fake=types.ModuleType("pypdf"); '
			'fake.PdfReader=lambda *a, **k: bytearray(256*1024*1024); '
			'sys.modules["pypdf"]=fake; print(json.dumps(w.main()))'
		)
		result = subprocess.run([sys.executable, '-c', code, '200'], input=b'%PDF-test',
			stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10, check=True)
		self.assertEqual(json.loads(result.stdout), {'error': 'memory'})

	@unittest.skipUnless(sys.platform.startswith('linux') and os.getenv('EXAMOR_PDF_RESOURCE_TESTS') == '1',
		'requires an isolated resource-limited Linux container')
	def test_worker_cpu_exhaustion_terminates_child(self):
		code = (
			'import importlib.util,sys,types; '
			's=importlib.util.spec_from_file_location("worker", "loaders/pdf_worker.py"); '
			'w=importlib.util.module_from_spec(s); s.loader.exec_module(w); '
			'w.MAX_CPU_SECONDS=1; fake=types.ModuleType("pypdf"); '
			'exec("def busy(*args, **kwargs):\\n while True: pass"); '
			'fake.PdfReader=busy; sys.modules["pypdf"]=fake; w.main()'
		)
		result = subprocess.run([sys.executable, '-c', code, '200'], input=b'%PDF-test',
			stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
		self.assertEqual(result.returncode, -signal.SIGKILL)
		self.assertEqual(result.stdout, b'')

	@unittest.skipUnless(sys.platform.startswith('linux'), 'requires Linux process isolation')
	def test_real_child_is_terminated_on_timeout(self):
		real_run = subprocess.run
		real_popen = subprocess.Popen
		children = []
		def capture_child(*args, **kwargs):
			child = real_popen(*args, **kwargs)
			children.append(child)
			return child
		def run_slow_worker(args, **kwargs):
			return real_run([sys.executable, '-c', 'import time; time.sleep(10)'], **kwargs)
		with patch('loaders.pdf.PDF_TIMEOUT_SECONDS', 0.3), \
			 patch('loaders.pdf.subprocess.run', side_effect=run_slow_worker), \
			 patch('subprocess.Popen', side_effect=capture_child):
			with self.assertRaisesRegex(PdfError, 'timed out'):
				extract_pdf_pages(b'%PDF-test')
			self.assertEqual(len(children), 1)
			self.assertIsNotNone(children[0].poll())

	def test_concurrent_extractions_are_bounded_and_slots_released(self):
		started = threading.Barrier(3)
		release = threading.Event()
		errors = []
		def wait_for_release(*args, **kwargs):
			started.wait(timeout=5)
			if not release.wait(timeout=5):
				raise RuntimeError('test timed out')
			return MagicMock(returncode=0, stdout=b'{"pages": []}')
		def extract():
			try:
				extract_pdf_pages(b'%PDF-test')
			except Exception as error:
				errors.append(error)
		with patch('loaders.pdf.sys.platform', 'linux'), \
			 patch('loaders.pdf.subprocess.run', side_effect=wait_for_release):
			threads = [threading.Thread(target=extract) for _ in range(2)]
			for thread in threads:
				thread.start()
			try:
				started.wait(timeout=5)
				with self.assertRaisesRegex(PdfError, 'busy'):
					extract_pdf_pages(b'%PDF-test')
			finally:
				release.set()
				for thread in threads:
					thread.join(timeout=6)
		self.assertFalse(any(thread.is_alive() for thread in threads))
		self.assertEqual(errors, [])
		with patch('loaders.pdf.sys.platform', 'linux'), \
			 patch('loaders.pdf.subprocess.run', side_effect=[OSError(), MagicMock(returncode=0, stdout=b'{"pages": []}')]):
			with self.assertRaisesRegex(PdfError, 'could not start'):
				extract_pdf_pages(b'%PDF-test')
			self.assertEqual(extract_pdf_pages(b'%PDF-test'), [])

	def test_chunks_preserve_short_and_long_pages(self):
		pages = [
			Document(page_content='짧은 페이지', metadata={'source_type': 'pdf', 'page_start': 1, 'page_end': 1}),
			Document(page_content='한글 내용 abc\n' * 100, metadata={'source_type': 'pdf', 'page_start': 3, 'page_end': 3}),
		]
		with patch('loaders.pdf.MAX_TOKEN', 20), patch('loaders.pdf.MAX_DOCUMENT_BYTES', 40), \
			 patch('loaders.pdf.len_token', side_effect=len):
			chunks = split_pdf_pages(pages)
		self.assertEqual(chunks[0].page_content, pages[0].page_content)
		self.assertEqual(''.join(chunk.page_content for chunk in chunks[1:]), pages[1].page_content)
		self.assertTrue(all(len(chunk.page_content) <= 20 and len(chunk.page_content.encode('utf-8')) <= 40 for chunk in chunks))
		self.assertTrue(all(chunk.metadata == pages[1].metadata for chunk in chunks[1:]))
		self.assertIsNot(chunks[1].metadata, pages[1].metadata)

	def test_indivisible_text_over_limit_is_rejected(self):
		with patch('loaders.pdf.MAX_DOCUMENT_BYTES', 1), patch('loaders.pdf.len_token', return_value=1):
			with self.assertRaisesRegex(PdfError, 'cannot be split'):
				split_pdf_pages([Document(page_content='한', metadata={'page_start': 1})])

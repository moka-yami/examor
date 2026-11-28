import base64
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from loaders.pdf import PdfError, extract_pdf_pages, render_pdf_page
from llm_services import providers
from utils import file_handler
from test_pdf import make_pdf
from test_providers import ENV, sse


@unittest.skipUnless(sys.platform.startswith('linux'), 'requires Linux PDF worker')
class OcrPdfTests(unittest.IsolatedAsyncioTestCase):
	async def test_image_pdf_is_rendered(self):
		import fitz
		document = fitz.open()
		page = document.new_page(width=200, height=200)
		pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 10, 10), False)
		pixmap.clear_with(0)
		page.insert_image(fitz.Rect(10, 10, 190, 190), stream=pixmap.tobytes('png'))
		content = document.tobytes()
		document.close()
		pages = extract_pdf_pages(content, ocr=True)
		self.assertTrue(pages[0].metadata['ocr_required'])
		self.assertTrue(base64.b64decode(render_pdf_page(content, 1)).startswith(b'\xff\xd8'))

	async def test_mixed_pdf_preserves_pages_and_removes_images(self):
		content = make_pdf(['first', None, 'third'])
		pages = extract_pdf_pages(content, ocr=True)
		self.assertEqual([page.metadata['page'] for page in pages], [1, 2, 3])
		self.assertTrue(pages[1].metadata['ocr_required'])
		with patch.object(file_handler, 'recognize_image', new_callable=AsyncMock, return_value='한글 English') as recognize, \
			 patch('loaders.pdf.len_token', side_effect=len):
			docs = await file_handler._ocr_pdf_pages(pages, content)
		self.assertEqual([doc.page_content for doc in docs], ['first', '한글 English', 'third'])
		self.assertEqual([doc.metadata['page_start'] for doc in docs], [1, 2, 3])
		self.assertTrue(all('ocr_required' not in doc.metadata for doc in docs))
		recognize.assert_awaited_once()

	async def test_blank_and_ocr_page_limit(self):
		content = make_pdf([None])
		pages = extract_pdf_pages(content, ocr=True)
		with patch.object(file_handler, 'recognize_image', new_callable=AsyncMock, return_value='[NO_TEXT]'):
			with self.assertRaisesRegex(PdfError, 'no readable text'):
				await file_handler._ocr_pdf_pages(pages, content)
		with self.assertRaisesRegex(PdfError, '100-page OCR limit'):
			extract_pdf_pages(make_pdf([None] * 101), ocr=True)

	async def test_one_hundred_pages_rendered_and_processed_one_at_a_time(self):
		content = make_pdf([None] * 100)
		pages = extract_pdf_pages(content, ocr=True)
		self.assertEqual(len(pages), 100)
		self.assertTrue(all(page.metadata.get('ocr_required') for page in pages))
		with patch.object(file_handler, 'recognize_image', new_callable=AsyncMock, return_value='text') as recognize, \
			 patch('loaders.pdf.len_token', side_effect=len):
			docs = await file_handler._ocr_pdf_pages(pages, content)
		self.assertEqual([doc.metadata['page_start'] for doc in docs], list(range(1, 101)))
		self.assertEqual(recognize.await_count, 100)

	async def test_provider_failure_propagates(self):
		content = make_pdf([None])
		pages = extract_pdf_pages(content, ocr=True)
		with patch.object(file_handler, 'recognize_image', new_callable=AsyncMock, side_effect=providers.ProviderError('failed')):
			with self.assertRaises(providers.ProviderError):
				await file_handler._ocr_pdf_pages(pages, content)

	async def test_upload_provider_failure_cleans_up(self):
		file = SimpleNamespace(filename='scan.pdf', read=AsyncMock(return_value=make_pdf([None])))
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', return_value=7), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler._llms_, 'Chain') as chain, \
			 patch.object(file_handler, 'recognize_image', new_callable=AsyncMock, side_effect=providers.ProviderError('OCR failed')):
			with self.assertRaisesRegex(Exception, 'OCR failed'):
				await file_handler.upload_file('ko', 'short', 1, 'Note', [file])
		delete.assert_called_once_with(7)
		chain.assert_not_called()

	async def test_upload_mixed_pdf_passes_ocr_to_generation(self):
		file = SimpleNamespace(filename='scan.pdf', read=AsyncMock(return_value=make_pdf(['text', None])))
		chain = MagicMock()
		chain.agenerate_questions = AsyncMock(return_value=1)
		with patch.object(file_handler._dbs_.file, 'add_file_to_db', return_value=7), \
			 patch.object(file_handler._dbs_.file, 'delete_file') as delete, \
			 patch.object(file_handler._dbs_.file, 'set_file_is_uploading_state') as update, \
			 patch.object(file_handler._dbs_.file, 'save_pdf_original') as save_pdf, \
			 patch.object(file_handler._llms_, 'Chain', return_value=chain), \
			 patch.object(file_handler, 'recognize_image', new_callable=AsyncMock, return_value='한글 English'), \
			 patch('loaders.pdf.len_token', side_effect=len):
			await file_handler.upload_file('ko', 'short', 1, 'Note', [file])
		docs = chain.agenerate_questions.await_args.args[0]
		self.assertEqual([(doc.page_content, doc.metadata['page_start']) for doc in docs], [('text', 1), ('한글 English', 2)])
		update.assert_called_once_with(7, 1)
		save_pdf.assert_called_once_with(7, await file.read())
		delete.assert_not_called()


class OcrProviderTests(unittest.IsolatedAsyncioTestCase):
	async def test_each_provider_receives_image_with_configured_key(self):
		cases = [
			('OpenAI', [{'type': 'response.output_text.delta', 'delta': '한글'}, {'type': 'response.completed'}]),
			('Anthropic', [{'type': 'content_block_delta', 'delta': {'type': 'text_delta', 'text': '한글'}}, {'type': 'message_stop'}]),
			('Gemini', [{'event_type': 'step.delta', 'delta': {'type': 'text', 'text': '한글'}}, {'event_type': 'interaction.completed', 'interaction': {'status': 'completed'}}]),
		]
		for provider, events in cases:
			with self.subTest(provider=provider):
				captured = []
				def handler(request):
					captured.append(request)
					return httpx.Response(200, content=sse(*events).encode(), request=request)
				client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
				with patch.dict(os.environ, {**ENV, 'CURRENT_MODEL': provider}, clear=True), \
					 patch.object(providers.httpx, 'AsyncClient', return_value=client):
					self.assertEqual(await providers.recognize_image('YWJj'), '한글')
				payload = json.loads(captured[0].content)
				if provider == 'OpenAI':
					self.assertEqual(payload['input'][0]['content'][1]['image_url'], 'data:image/jpeg;base64,YWJj')
					self.assertEqual(captured[0].headers['authorization'], 'Bearer secret-openai')
					self.assertFalse(payload['store'])
				elif provider == 'Anthropic':
					self.assertEqual(payload['messages'][0]['content'][1]['source']['data'], 'YWJj')
					self.assertEqual(captured[0].headers['x-api-key'], 'secret-anthropic')
				else:
					self.assertEqual(payload['input'][1], {'type': 'image', 'data': 'YWJj', 'mime_type': 'image/jpeg'})
					self.assertEqual(captured[0].headers['x-goog-api-key'], 'secret-gemini')
					self.assertFalse(payload['store'])

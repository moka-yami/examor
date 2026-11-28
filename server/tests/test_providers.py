import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from db_services.profile_migration import migrate_profile
from llm_services import providers
from llm_services.langchain_chain import Chain, _extract_score
from main import app


ENV = {
	'CURRENT_MODEL': 'OpenAI',
	'OPENAI_BASE': 'https://api.openai.com',
	'OPENAI_API_KEY': 'secret-openai',
	'OPENAI_MODEL': 'example-openai',
	'ANTHROPIC_KEY': 'secret-anthropic',
	'ANTHROPIC_MODEL': 'example-claude',
	'GEMINI_API_KEY': 'secret-gemini',
	'GEMINI_MODEL': 'example-gemini',
}


def sse(*events):
	return ''.join('data: ' + json.dumps(event, ensure_ascii=False) + '\n\n' for event in events)


class ScoreTests(unittest.TestCase):
	def test_valid_labelled_integer_scores(self):
		for text, expected in [('**Score**: 0\n**Detect**: 2 points', 0), ('Score: 10/10', 10), ('**得分**：8\n**检测**：说明', 8)]:
			with self.subTest(text=text):
				self.assertEqual(_extract_score(text), expected)

	def test_ambiguous_or_invalid_scores_are_rejected(self):
		for text in ['No score', '8 out of 10', 'Score: -1', 'Score: 11', 'Score: 8.5', 'Score: 8/100', 'Score:\n8', 'Score: 2\nScore: 3', 'Score: 2\nScore: wrong']:
			with self.subTest(text=text), self.assertRaises(ValueError):
				_extract_score(text)


class ProviderTests(unittest.IsolatedAsyncioTestCase):
	async def request(self, provider, events, status=200):
		captured = []
		def handler(request):
			captured.append(request)
			return httpx.Response(status, content=sse(*events).encode(), request=request)
		client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
		with patch.dict(os.environ, {**ENV, 'CURRENT_MODEL': provider}, clear=True), \
			 patch.object(providers.httpx, 'AsyncClient', return_value=client):
			result = await providers.generate_text('질문')
		return result, captured[0]

	async def test_openai_responses(self):
		text, request = await self.request('OpenAI', [
			{'type': 'response.output_text.delta', 'delta': '안녕'},
			{'type': 'response.completed'},
		])
		self.assertEqual(text, '안녕')
		self.assertEqual(request.url.path, '/v1/responses')
		self.assertEqual(request.headers['authorization'], 'Bearer secret-openai')
		self.assertEqual(json.loads(request.content)['input'], '질문')
		self.assertFalse(json.loads(request.content)['store'])

	async def test_anthropic_messages(self):
		text, request = await self.request('Anthropic', [
			{'type': 'content_block_delta', 'delta': {'type': 'text_delta', 'text': '안녕'}},
			{'type': 'message_stop'},
		])
		self.assertEqual(text, '안녕')
		self.assertEqual(request.url.path, '/v1/messages')
		self.assertEqual(request.headers['anthropic-version'], '2023-06-01')
		self.assertEqual(json.loads(request.content)['messages'][0]['content'], '질문')

	async def test_gemini_interactions(self):
		text, request = await self.request('Gemini', [
			{'event_type': 'step.delta', 'delta': {'type': 'text', 'text': '안녕'}},
			{'event_type': 'interaction.completed', 'interaction': {'status': 'completed'}},
		])
		self.assertEqual(text, '안녕')
		self.assertEqual(request.url.path, '/v1beta/interactions')
		self.assertEqual(request.url.params['alt'], 'sse')
		self.assertEqual(request.headers['x-goog-api-key'], 'secret-gemini')
		self.assertFalse(json.loads(request.content)['store'])

	async def test_failed_or_truncated_stream_is_not_success(self):
		for events in [
			[{'type': 'response.output_text.delta', 'delta': 'partial'}],
			[{'type': 'response.failed'}],
			[{'type': 'response.incomplete'}],
		]:
			with self.subTest(events=events), self.assertRaises(providers.ProviderError):
				await self.request('OpenAI', events)

	async def test_http_error_does_not_expose_secrets(self):
		with self.assertRaises(providers.ProviderError) as error:
			await self.request('OpenAI', [], status=401)
		self.assertIn('401', str(error.exception))
		self.assertIn('API key, organization, and API base URL', str(error.exception))
		self.assertNotIn('secret', str(error.exception))

	async def test_non_openai_401_does_not_use_openai_guidance(self):
		with self.assertRaises(providers.ProviderError) as error:
			await self.request('Anthropic', [], status=401)
		self.assertIn('Anthropic API returned HTTP 401', str(error.exception))
		self.assertNotIn('OpenAI', str(error.exception))

	async def test_stream_quota_errors_report_billing_without_provider_message(self):
		for event in [
			{'type': 'error', 'error': {'code': 'credit_balance_exhausted', 'message': 'secret'}},
			{'type': 'response.failed', 'response': {'error': {'code': 'insufficient_quota', 'message': 'secret'}}},
		]:
			with self.subTest(event=event), self.assertRaises(providers.ProviderError) as error:
				await self.request('OpenAI', [event])
			self.assertIn('billing', str(error.exception))
			self.assertNotIn('secret', str(error.exception))

	async def test_unknown_stream_error_does_not_expose_provider_message(self):
		with self.assertRaises(providers.ProviderError) as error:
			await self.request('OpenAI', [{'type': 'error', 'error': {'code': 'unknown', 'message': 'secret'}}])
		self.assertIn('OpenAI', str(error.exception))
		self.assertNotIn('secret', str(error.exception))

	async def test_provider_completed_event_must_not_hide_failure(self):
		for provider, events in [
			('OpenAI', [{'type': 'response.output_text.delta', 'delta': 'partial'},
				{'type': 'response.completed', 'response': {'status': 'failed'}}]),
			('Gemini', [{'event_type': 'step.delta', 'delta': {'type': 'text', 'text': 'partial'}},
				{'event_type': 'interaction.completed', 'interaction': {'status': 'incomplete'}}]),
		]:
			with self.subTest(provider=provider), self.assertRaises(providers.ProviderError):
				await self.request(provider, events)

	async def test_openai_proxy_uses_supported_httpx_argument(self):
		client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(
			200, content=sse({'type': 'response.output_text.delta', 'delta': 'OK'},
				{'type': 'response.completed'}), request=request)))
		with patch.dict(os.environ, {**ENV, 'OPENAI_API_PROXY': 'http://localhost:8888'}, clear=True), \
			 patch.object(providers.httpx, 'AsyncClient', return_value=client) as factory:
			self.assertEqual(await providers.generate_text('hello'), 'OK')
		factory.assert_called_once_with(timeout=60, proxy='http://localhost:8888')

	async def test_failed_evaluation_does_not_store_answer(self):
		async def broken(*args, **kwargs):
			yield 'partial'
			raise providers.ProviderError('failed')
		chain = Chain(prompt_language='en', prompt_type='answer_examine')
		with patch.dict(os.environ, ENV, clear=True), \
			 patch('llm_services.langchain_chain.providers.stream_text', broken), \
			 patch('llm_services.langchain_chain._dbs_.question.update_question_state', new_callable=AsyncMock) as update:
			with self.assertRaises(providers.ProviderError):
				_ = [token async for token in chain.aexamine_answer(1, 'context', 'question', 'answer', 'examiner', 'short')]
			update.assert_not_awaited()

	async def test_invalid_score_does_not_store_answer(self):
		async def feedback(*args, **kwargs):
			yield 'Score: 11\nDetect: invalid'
		chain = Chain(prompt_language='en', prompt_type='answer_examine')
		with patch.dict(os.environ, ENV, clear=True), \
			 patch('llm_services.langchain_chain.providers.stream_text', feedback), \
			 patch('llm_services.langchain_chain._dbs_.question.update_question_state', new_callable=AsyncMock) as update:
			with self.assertRaises(ValueError):
				_ = [token async for token in chain.aexamine_answer(1, 'context', 'question', 'answer', 'examiner', 'short')]
			update.assert_not_awaited()

	async def test_event_stream_confirms_only_after_success(self):
		async def stream(fail=False):
			yield '**Score**: 8'
			if fail:
				raise RuntimeError('secret database details')
		for fail in (False, True):
			with self.subTest(fail=fail), patch('main._apis_.question.examine_question', return_value=stream(fail)):
				async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
					response = await client.post('/question/examine/events', json={'id': 1, 'language': 'en', 'answer': 'test'})
				self.assertEqual([json.loads(line)['type'] for line in response.text.splitlines()], ['text', 'error' if fail else 'complete'])
				self.assertNotIn('secret', response.text)


class MigrationTests(unittest.TestCase):
	@patch('db_services.profile_migration.MySQLHandler')
	def test_existing_columns_are_added_and_narrow_columns_widened(self, handler):
		db = handler.return_value
		db.execute_query.return_value = [
			{'COLUMN_NAME': 'openaiKey', 'CHARACTER_MAXIMUM_LENGTH': 100, 'IS_NULLABLE': 'YES', 'COLUMN_DEFAULT': ''},
			{'COLUMN_NAME': 'anthropicModel', 'CHARACTER_MAXIMUM_LENGTH': 128, 'IS_NULLABLE': 'YES', 'COLUMN_DEFAULT': 'old'},
		]
		migrate_profile()
		calls = db.update_table_data.call_args_list
		self.assertEqual(len(calls), 3)
		self.assertIn('ADD COLUMN geminiKey', calls[0].args[0])
		self.assertIn('ADD COLUMN geminiModel', calls[1].args[0])
		self.assertIn('MODIFY COLUMN openaiKey VARCHAR(512)', calls[2].args[0])

	@patch('db_services.profile_migration.MySQLHandler')
	def test_missing_table_fails_loudly(self, handler):
		handler.return_value.execute_query.return_value = []
		with self.assertRaisesRegex(RuntimeError, 't_profile'):
			migrate_profile()

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from langchain.schema import Document

from apis import note, question
from llm_services.langchain_chain import Chain


class QuestionCountTests(unittest.IsolatedAsyncioTestCase):
	async def test_generation_is_capped_and_distributed(self):
		docs = [Document(page_content=f'page {i}') for i in range(4)]
		model = AsyncMock()
		model.apredict.return_value = '\n'.join(f'- This is question number {i}?' for i in range(10))
		chain = Chain()
		with patch.object(chain, '_init_llm_chain', return_value=model), \
			 patch('llm_services.langchain_chain._dbs_.document.save_doc_to_db', side_effect=range(1, 5)), \
			 patch('llm_services.langchain_chain._dbs_.question.save_question_to_db') as save:
			count = await chain.agenerate_questions(docs, 'Title', 'short', target_count=3)
		self.assertEqual(count, 3)
		self.assertEqual(save.call_count, 3)
		self.assertEqual(model.apredict.await_count, 3)
		self.assertTrue(all('up to 1' in call.kwargs['title'] for call in model.apredict.await_args_list))

	async def test_shortfall_and_invalid_target(self):
		chain = Chain()
		model = AsyncMock()
		model.apredict.return_value = '- Only one valid question here?'
		with patch.object(chain, '_init_llm_chain', return_value=model), \
			 patch('llm_services.langchain_chain._dbs_.document.save_doc_to_db', return_value=1), \
			 patch('llm_services.langchain_chain._dbs_.question.save_question_to_db'):
			self.assertEqual(await chain.agenerate_questions([Document(page_content='a')], 'Title', 'short', 5), 1)
			with self.assertRaises(ValueError):
				await chain.agenerate_questions([Document(page_content='a')], 'Title', 'short', 31)

	def test_count_contract(self):
		self.assertIsNone(note._validate_counts([1, 2], [2, 30]))
		for counts in ([1], [0, 1], [1, 31], [True, 1]):
			self.assertIsNotNone(note._validate_counts([1, 2], counts))


class RecordAndSourceTests(unittest.TestCase):
	def test_history_pagination_and_legacy_fallback(self):
		rows = [{'id': i, 'answer': str(i), 'feedback': '', 'score': 0, 'answered_at': None} for i in range(21)]
		with patch('apis.question._dbs_.question.get_question_by_id', return_value={'last_answer': 'legacy ||| feedback'}), \
			 patch('apis.question._dbs_.question.get_answer_history', return_value=rows) as get_history:
			data = json.loads(question.get_answer_history(1).body)['data']
			self.assertEqual(len(data['records']), 20)
			self.assertTrue(data['has_more'])
			get_history.assert_called_once_with(1, offset=0, limit=21)
			get_history.return_value = []
			legacy = json.loads(question.get_answer_history(1).body)['data']['records'][0]
			self.assertEqual((legacy['answer'], legacy['feedback'], legacy['score']), ('legacy', 'feedback', None))
			self.assertEqual(json.loads(question.get_answer_history(1, 20).body)['data']['records'], [])

	def test_missing_question_does_not_query_history(self):
		with patch('apis.question._dbs_.question.get_question_by_id', return_value=None), \
			 patch('apis.question._dbs_.question.get_answer_history') as get_history:
			self.assertEqual(json.loads(question.get_answer_history(999).body)['code'], 1)
			get_history.assert_not_called()

	def test_latest_structured_and_legacy_record(self):
		with patch('apis.question._dbs_.question.get_question_by_id', return_value={'last_answer': 'legacy ||| feedback'}), \
			 patch('apis.question._dbs_.question.get_latest_answer', return_value={'answer': 'a|||b', 'feedback': 'saved'}) as latest:
			self.assertEqual(json.loads(question.get_latest_record(1).body)['data'], {'answer': 'a|||b', 'feedback': 'saved'})
			latest.return_value = None
			self.assertEqual(json.loads(question.get_latest_record(1).body)['data'], {'answer': 'legacy', 'feedback': 'feedback'})

	def test_source_has_page_and_pdf_flag(self):
		document = {'document': 'page text', 'file_id': 9, 'source_type': 'pdf', 'page_start': 15, 'page_end': 16}
		with patch('apis.question._dbs_.question.get_question_by_id', return_value={'document_id': 3}), \
			 patch('apis.question._dbs_.document.get_document_by_id', return_value=document), \
			 patch('apis.question._dbs_.file.has_pdf_original', return_value=True):
			result = json.loads(question.get_document_source(1).body)['data']
		self.assertEqual((result['page_start'], result['page_end'], result['has_pdf']), (15, 16, True))

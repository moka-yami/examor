import os
import unittest
from unittest.mock import AsyncMock, patch

from llm_services.langchain_chain import Chain, _extract_score, _is_legal_question_structure, _spite_questions
from prompts import choose_prompt


class KoreanPromptTests(unittest.TestCase):
	def test_quality_instructions_for_all_languages_and_types(self):
		criteria = {'ko-KR': ('작성자', '인사말', '아무것도 출력하지'), 'en': ('author', 'greetings', 'output nothing'), 'zh-CN': ('作者', '问候', '不输出任何内容')}
		for language, phrases in criteria.items():
			for role in ('examiner', 'teacher', 'interviewer'):
				with patch.dict(os.environ, {'CURRENT_ROLE': role}):
					for question_type in ('short', 'choice', 'blank'):
						with self.subTest(language=language, role=role, question_type=question_type):
							prompt = choose_prompt(role, question_type, language, 'question_generate').format(title='topic', context='material')
							for phrase in phrases:
								self.assertIn(phrase, prompt)

	def test_question_prompts_and_parser_formats(self):
		for role in ('examiner', 'teacher', 'interviewer'):
			with patch.dict(os.environ, {'CURRENT_ROLE': role}):
				for question_type in ('short', 'choice', 'blank'):
					with self.subTest(role=role, question_type=question_type):
						prompt = choose_prompt(role, question_type, 'ko-KR', 'question_generate').format(title='제목', context='자료')
						self.assertIn('한국어', prompt)
						self.assertIn('제목', prompt)
		for question_type, text in [
			('short', '- 이 내용의 핵심 개념을 설명해 주세요.'),
			('choice', '- 올바른 답을 고르세요:\n    A. 하나\n    B. 둘\n    C. 셋\n    D. 넷'),
			('blank', '- 이 문장의 핵심 용어는 _____입니다.'),
		]:
			with self.subTest(question_type=question_type):
				self.assertTrue(all(_is_legal_question_structure(q, question_type) for q in _spite_questions(text, question_type)))

	def test_answer_prompts_and_score_validation(self):
		for role in ('examiner', 'teacher', 'interviewer'):
			for question_type in ('short', 'choice', 'blank'):
				with self.subTest(role=role, question_type=question_type):
					prompt = choose_prompt(role, question_type, 'ko-KR', 'answer_examine').format(context='자료', question='문제', answer='답안')
					self.assertIn('**점수**:', prompt)
		self.assertEqual(_extract_score('**점수**: 8\n**평가**: 좋습니다'), 8)
		for text in ('점수: 11', '점수: 8.5', '점수: 8\nScore: 9'):
			with self.subTest(text=text), self.assertRaises(ValueError):
				_extract_score(text)


class KoreanEvaluationTests(unittest.IsolatedAsyncioTestCase):
	async def test_korean_feedback_is_saved_with_score(self):
		async def feedback(prompt, **kwargs):
			self.assertIn('한국어', prompt)
			yield '**점수**: 8\n**평가**: 좋습니다'

		chain = Chain(prompt_language='ko-KR', prompt_type='answer_examine')
		with patch.dict(os.environ, {'CURRENT_MODEL': 'OpenAI'}), \
			 patch('llm_services.langchain_chain.providers.stream_text', feedback), \
			 patch('llm_services.langchain_chain._dbs_.question.update_question_state', new_callable=AsyncMock) as update:
			result = [token async for token in chain.aexamine_answer(1, '자료', '문제', '답안', 'teacher', 'short')]
		self.assertEqual(result, ['**점수**: 8\n**평가**: 좋습니다'])
		self.assertEqual(update.await_args.kwargs['score'], 8)

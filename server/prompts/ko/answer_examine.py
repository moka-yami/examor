from langchain.prompts import PromptTemplate


ROLES = {
	'examiner': '엄격한 시험관으로서 자료와 질문에 근거해 답안을 평가하세요.',
	'teacher': '친절한 교사로서 자료와 질문에 근거해 답안을 평가하세요.',
	'interviewer': '경험 많은 면접관으로서 자료와 질문에 근거해 답안을 평가하세요.',
}


def get_examine_prompt_ko(role, question_type):
	scoring = '객관식 답안의 점수는 0 또는 10으로 주세요.' if question_type == 'choice' else '점수는 0부터 10까지의 정수로 주세요.'
	return PromptTemplate(
		template=ROLES.get(role, ROLES['examiner']) + '''
### 자료 ###
{context}
### 질문 ###
{question}
### 답안 ###
{answer}
''' + scoring + '''
한국어로 답하고 반드시 다음 형식을 지키세요. 점수 항목에는 정수만 작성하세요.
**점수**: x
**평가**:
답안에 대한 평가와 수정 사항
**정답**:
적절한 답안
''',
		input_variables=['context', 'question', 'answer'],
	)

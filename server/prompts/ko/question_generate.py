import os
from langchain.prompts import PromptTemplate


ROLES = {
	'examiner': '엄격한 시험관으로서 제공된 자료에 근거하여 문제를 만드세요. 자료와 무관한 문제는 만들지 마세요.',
	'teacher': '친절한 교사로서 제공된 자료를 바탕으로 문제를 만드세요. 모르는 내용을 지어내지 마세요.',
	'interviewer': '경험 많은 면접관으로서 제공된 자료를 바탕으로 응용 문제를 만드세요. 모르는 내용을 지어내지 마세요.',
}

QUESTION_TYPES = {
	'short': '한국어 단답형 문제를 만드세요. 중복 없이 각 문제를 한 줄씩 번호 없는 목록(-)으로 작성하세요.',
	'choice': '한국어 객관식 문제를 만드세요. 각 문제는 정답 하나와 보기 네 개를 가지며 문제 사이에 빈 줄을 넣으세요. 다음 형식을 반드시 지키세요:\n- 질문:\n    A. 보기\n    B. 보기\n    C. 보기\n    D. 보기',
	'blank': '한국어 빈칸 문제를 만드세요. 각 문제를 한 줄씩 번호 없는 목록(-)으로 작성하고 빈칸은 밑줄 다섯 개(_____)로 표시하세요. 정답은 쓰지 마세요.',
}

QUALITY = '''
시험 출제 기준:
- 자료에서 실제 학습 목표에 해당하는 핵심 개념, 원리, 인과관계, 비교, 절차와 적용을 우선 평가하세요.
- 작성자·발표자 이름, 연락처, 저작권, 페이지 번호, 제목 표기, 목차, 인사말, 감사 인사와 장식 문구는 학습 주제의 핵심이 아닌 한 묻지 마세요. 예를 들어 "작성자의 이름은?"이나 "마지막 인사말은?"을 출제하지 마세요.
- 각 문제는 자료만으로 답을 판단할 수 있고 서로 다른 유의미한 지식을 평가해야 합니다. 모호한 지시어, 자료에 없는 사실, 사소한 문장 암기를 피하세요.
- 자료가 부족하거나 인사말만 있으면 문제 수를 채우기 위해 억지로 만들지 마세요. 충분한 근거가 있는 문제만 작성하고 적합한 문제가 없으면 아무것도 출력하지 마세요.
- 정답, 해설, 제목, 서문, 마무리 말은 출력하지 말고 지정된 문제 형식만 출력하세요.
'''


def get_question_generate_ko(question_type):
	role = ROLES.get(os.environ.get('CURRENT_ROLE'), ROLES['examiner'])
	instructions = QUESTION_TYPES.get(question_type, QUESTION_TYPES['short'])
	return PromptTemplate(
		template=role + QUALITY + '\n### 제목 ###\n{title}\n### 자료 ###\n{context}\n' + instructions,
		input_variables=['title', 'context'],
	)

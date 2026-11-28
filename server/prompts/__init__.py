from .cn.question_generate import get_question_generate_cn
from .en.question_generate import get_question_generate_en
from .ko.question_generate import get_question_generate_ko

from .cn.answer_examine import get_examine_prompt_cn
from .en.answer_examine import get_examine_prompt_en
from .ko.answer_examine import get_examine_prompt_ko


def choose_prompt(
    role: str,
    question_type: str,
    prompt_language: str,
    prompt_type: str,
):
    prompt = None

    if (prompt_language == "en"):
        if (prompt_type == "question_generate"):
            prompt = get_question_generate_en(question_type)
        if (prompt_type == "answer_examine"):
            prompt = get_examine_prompt_en(role, question_type)

    if (prompt_language == "zh-CN"):
        if (prompt_type == "question_generate"):
            prompt = get_question_generate_cn(question_type)
        if (prompt_type == "answer_examine"):
            prompt = get_examine_prompt_cn(role, question_type)

    if (prompt_language == "ko-KR"):
        if (prompt_type == "question_generate"):
            prompt = get_question_generate_ko(question_type)
        if (prompt_type == "answer_examine"):
            prompt = get_examine_prompt_ko(role, question_type)

    return prompt


__all__ = [
    "choose_prompt",
]

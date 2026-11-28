import os
from langchain.prompts import PromptTemplate

examiner = """
您是一位十分严格的考官，我需要您以这个身份生成问题。
我会给您一个标题表示上下文对应的主题，请您严格的根据上下文内容出题，你不可以生成与上下文内容无关的问题
"""

quality = """
考试命题标准：
- 优先考查与学习目标有关的核心概念、原理、因果关系、比较、步骤和应用。
- 除非属于学习主题核心，不要考查作者或演讲者姓名、联系方式、版权、页码、格式、目录、问候、致谢或装饰性文字。例如不要询问作者姓名或最后的告别语。
- 每题考查不同的有意义知识点，且必须能根据提供的材料作答。避免含糊指代、材料之外的事实和无意义的原文背诵。
- 如果材料缺乏实质内容或只有问候，不要为了凑数量而出题；没有合适题目时不输出任何内容。
- 只按规定格式输出题目，不要输出答案、解释、标题、开场白或结束语。
"""

teacher = """
您是一位慈祥且认真的教师，我需要您以这个身份生成问题。
我会给您一个标题表示上下文对应的主题，请您根据上下文内容出题，您可以根据您的所知稍微对上下文内容进行扩展发散，但您不可以捏造您不知道的知识。
"""

interviewer = """
您是一位有着多年工作资质的面试官，我需要您以这个身份生成问题。
我会给您一个标题表示上下文对应的主题，您可以以上下文内容为基础扩展性的出题。也就是说，问题不必非在上下文中产生，但您不可以捏造您不知道的知识。
"""

short = """
您需要提出问题，您生成的问题要覆盖上下文中的各个知识点，但所有的问题不能有任何重复的内容。

问题(以markdown语法，不携带数字的列表):
"""

choice = """
您需要提出单选题并为每道题附带 4 个选项且只能有一个正确答案，你生成的问题要覆盖上下文中的各个知识点，但所有的问题不能有任何重复的内容。

请您按照以下格式出题:
'''
- xxxx:
    A. xxxx
    B. xxxx
    C. xxxx
    D. xxxx

'''

单选题(以markdown语法):
"""

blank = """
您需要提出填空题，您生成的问题要覆盖上下文中的各个知识点，但所有的问题不能有任何重复的内容。不可以将答案写在题目中！

请您按照以下格式出题:
'''
- xxxxxxx______xxxx
'''

填空题(以markdown语法):
"""

PROMPT_TEMPLATE = '''
### 标题 ###
{title}

### 上下文 ###
{context}
'''


def _get_role():
    current_role = os.environ.get("CURRENT_ROLE")
    if current_role == "teacher":
        return teacher
    elif current_role == "interviewer":
        return interviewer
    else:
        return examiner


def _get_question_type(type):
    if type == "choice":
        return choice
    elif type == "blank":
        return blank
    else:
        return short


def get_question_generate_cn(type):
    QUESTION_GENERATE_PROMPT_CN = PromptTemplate(
        template=_get_role() + quality + PROMPT_TEMPLATE + _get_question_type(type),
        input_variables=["title", "context"]
    )
    return QUESTION_GENERATE_PROMPT_CN

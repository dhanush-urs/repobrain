import sys
sys.path.append('.')
from app.llm.providers import get_chat_provider
provider = get_chat_provider()
sys_prompt = "You are a code analyst for a software repository. Output ONLY a JSON object."
user_prompt = "Question: what does this repo do\n\nCode Context: none"
print("RESPONSE:", repr(provider.answer(sys_prompt, user_prompt)))

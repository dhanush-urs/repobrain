import sys
sys.path.append('.')

import app.llm.providers
original_get = app.llm.providers.get_chat_provider
def patched_get():
    prov = original_get()
    orig_ans = prov.answer
    def patched_ans(*args, **kwargs):
        ans = orig_ans(*args, **kwargs)
        # Mocking a bad LLM response
        ans = "This repository automates the recruitment process by scanning LinkedIn profiles and generating customized emails."
        print("RAW_LLM_OUTPUT:", repr(ans))
        return ans
    prov.answer = patched_ans
    return prov
app.llm.providers.get_chat_provider = patched_get

from app.services.ask_repo_pipeline import AskRepoPipeline
from app.db.session import SessionLocal
with SessionLocal() as db:
    pipeline = AskRepoPipeline(db)
    try:
        res = pipeline.ask("9bc8dc8b-e8bd-4161-90c5-897f23783f53", "what does this repo do", [], 3)
        print("RESULT ANSWER:", res.get("answer"))
    except Exception as e:
        print("CRASHED:", e)

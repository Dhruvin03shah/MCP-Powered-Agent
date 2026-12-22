"""Shared offline model response for the test suite."""
import json
from types import SimpleNamespace as Obj


def reply(answer="", tool=None):
    calls = None
    if tool:
        name, args = tool
        data = dict(id="sample", type="function", function=dict(name=name, arguments=json.dumps(args)))
        calls = [Obj(id="sample", function=Obj(**data["function"]), model_dump=lambda **kw: data)]
    msg = Obj(content=answer, tool_calls=calls)
    return Obj(choices=[Obj(finish_reason="tool_calls" if calls else "stop", message=msg)],
               model="test", usage=Obj(prompt_tokens=10, completion_tokens=5, total_tokens=15))

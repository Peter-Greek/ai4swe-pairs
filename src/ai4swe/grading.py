"""Host-side JSON oracle comparison. Expected answers are never mounted in WASI.

Only function names and input data enter the guest. The returned JSON is untrusted;
exit status, completion markers and candidate-reported success never confer credit.
"""
from __future__ import annotations

import json

from .sandbox import execute_guest
from .schema import canonical


def call_script(entrypoint, cases):
    if not entrypoint.isidentifier():
        raise ValueError("entrypoint must be an identifier")
    inputs = [{"id": c["id"], "args": c["args"]} for c in cases]
    header = f"INPUT_DATA={json.dumps(inputs, ensure_ascii=True)!r}\nENTRYPOINT={entrypoint!r}\n"
    return header + '''import importlib.util,json
spec=importlib.util.spec_from_file_location('candidate','/input/solution.py')
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
inputs=json.loads(INPUT_DATA)
results=[]
for case in inputs:
    args=case['args']
    before=json.dumps(args,sort_keys=True)
    try:
        value=getattr(m,ENTRYPOINT)(*args)
        result={'id':case['id'],'value':value,'exception':None}
    except Exception as exc:
        result={'id':case['id'],'value':None,'exception':type(exc).__name__}
    result['mutated']=json.dumps(args,sort_keys=True)!=before
    results.append(result)
print(json.dumps({'results':results},allow_nan=False,separators=(',',':')))
'''


def check_cases(workspace, entrypoint, cases, timeout=10, public=False):
    response = execute_guest(workspace, call_script(entrypoint, cases), timeout)
    native = {k: v for k, v in response.items() if k not in {"stdout", "stderr"}}
    result = {**native, "passed": False, "cases": len(cases), "passed_cases": 0}
    if response.get("returncode") != 0 or response.get("trap") or response.get("output_limited"):
        result["error"] = "bounded guest execution failed"
        return result
    try:
        def reject_constant(value):
            raise ValueError("non-finite JSON value")
        data = json.loads(response.get("stdout", ""), parse_constant=reject_constant)
        if set(data) != {"results"} or not isinstance(data["results"], list) or len(data["results"]) != len(cases):
            raise ValueError("invalid RPC envelope")
        failures = []
        for case, actual in zip(cases, data["results"], strict=True):
            target = {"id": case["id"], "value": case.get("expected"),
                      "exception": case.get("exception"), "mutated": False}
            passed = canonical(actual) == canonical(target)
            result["passed_cases"] += int(passed)
            if not passed:
                failures.append({"id": case["id"], **({"expected": target, "actual": actual} if public else {})})
        result["passed"] = not failures
        result["failures"] = failures
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        result["error"] = f"invalid guest JSON: {type(exc).__name__}"
    return result

import json

with open("scripts/qa/phase2_repair_results.jsonl") as f:
    passes = 0
    fails = 0
    cats = {}
    for line in f:
        d = json.loads(line)
        status = d.get("status")
        cat = d.get("category")
        if cat not in cats: cats[cat] = {"pass": 0, "fail": 0}
        
        if status == "PASS": 
            passes += 1
            cats[cat]["pass"] += 1
        else: 
            fails += 1
            cats[cat]["fail"] += 1

print(f"\nTotal PASS: {passes}, FAIL: {fails} (Total: {passes+fails})")
for c, stats in cats.items():
    print(f"  {c}: {stats['pass']} PASS, {stats['fail']} FAIL")

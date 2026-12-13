"""Manual model comparison (not a unit test): python _cmp_models.py <model> <source> <moment_id>"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from editor import variants as V
model, src, mid = sys.argv[1:4]
i = Path(r"m:\Hackstage\storage\ingest") / src
m = next(x for x in json.loads((i / "moments.json").read_text(encoding="utf-8")) if x["moment_id"] == mid)
t = json.loads((i / "transcript.json").read_text(encoding="utf-8"))
c = json.loads((i / f"chat_slice_{mid}.json").read_text(encoding="utf-8"))
meta = json.loads((i / "meta.json").read_text(encoding="utf-8"))
p = V.build_prompt(m, t, c, meta)
for k in range(2):
    t0 = time.time()
    try:
        r = V.call_ollama(p, model, "http://localhost:11434", timeout=900)
    except Exception as e:
        r = repr(e)
    print(f"[{model} {mid} run{k} {time.time()-t0:.0f}s]", json.dumps(r, ensure_ascii=False), flush=True)

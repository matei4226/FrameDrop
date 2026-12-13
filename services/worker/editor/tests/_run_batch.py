"""Manual batch driver: sequential renders with timings. python _run_batch.py src1:src1_m002 ..."""
import json, os, subprocess, sys, time
from pathlib import Path
py = sys.executable
root = Path(r"m:\Hackstage")
ing, out = root / "storage/ingest", root / "storage/clips"
for item in sys.argv[1:]:
    s, m = item.split(":")
    t0 = time.time()
    logf = root / "storage/clips" / s / f"{m}.run_{int(time.time())}.log"
    logf.parent.mkdir(parents=True, exist_ok=True)
    cmd = [py, "-m", "editor", "--moment", str(ing/s/"moments.json"), "--moment-id", m,
           "--transcript", str(ing/s/"transcript.json"), "--chat", str(ing/s/f"chat_slice_{m}.json"),
           "--video", str(ing/s/"video.mp4"), "--meta", str(ing/s/"meta.json"),
           "--ground-truth", str(root/"docs/contracts/ground_truth.json"), "--out", str(out/s/m)]
    with open(logf, "w", encoding="utf-8") as f:
        r = subprocess.run(cmd, cwd=str(root/"services/worker"), stdout=f, stderr=subprocess.STDOUT,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    print(f"{m} exit={r.returncode} {time.time()-t0:.0f}s", flush=True)

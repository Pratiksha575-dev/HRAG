"""ONLINE step 2/2: download the Hugging Face dataset file (~402 MB) to data/raw/.

    python data\\download_documents.py

Resumable (HTTP Range) and size-checked. The file is untrusted data: it is only ever stream-read as gzip+JSON
lines by data/loaders/worldbank.py, never executed or unpacked."""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

URL = ("https://huggingface.co/datasets/lukesjordan/worldbank-project-documents/resolve/main/"
       "wb_project_documents.jsonl.gz")
EXPECTED = 402405732          # bytes, from the dataset server's download_size
OUT = Path(__file__).resolve().parent / "raw" / "wb_project_documents.jsonl.gz"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    have = OUT.stat().st_size if OUT.exists() else 0
    if have == EXPECTED:
        print("already complete:", OUT)
        return
    if have > EXPECTED:
        OUT.unlink()
        have = 0
    req = urllib.request.Request(URL, headers={"User-Agent": "hrag-dataset-loader",
                                               **({"Range": f"bytes={have}-"} if have else {})})
    with urllib.request.urlopen(req, timeout=120) as r, OUT.open("ab" if have else "wb") as f:
        if have and r.status != 206:           # server ignored the Range header: start over
            f.close()
            OUT.unlink()
            return main()
        done, last = have, -1
        while chunk := r.read(1024 * 1024):
            f.write(chunk)
            done += len(chunk)
            pct = done * 100 // EXPECTED
            if pct != last and pct % 5 == 0:
                print(f"  {pct}%  ({done/1e6:.0f} MB)", flush=True)
                last = pct
    size = OUT.stat().st_size
    if size != EXPECTED:
        sys.exit(f"size mismatch: {size} != {EXPECTED} (re-run to resume)")
    print("done ->", OUT)


if __name__ == "__main__":
    main()

"""End-to-end smoke test against a running API (used by CI on the real Docker image).

Uploads a 50-page PDF and ~1 MB of text, waits for background indexing, checks that search
finds them, and (with --container) checks the container's peak memory against a budget.

    python scripts/smoke_test.py --url http://127.0.0.1:8000 --container api --max-peak-mb 450
"""

import argparse
import io
import subprocess
import sys
import time

import httpx
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

SESSION = {"X-Session-ID": "smoke-test-session-01"}
PARAGRAPH = (
    "Employees may work remotely up to three days per week after their probation period. "
    "Remote work requires the company VPN for every connection to internal systems. "
    "Lost or stolen laptops must be reported to the IT service desk within 24 hours. "
)


def fifty_page_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    line = (PARAGRAPH * 2)[:80]
    for page in range(50):
        y = 800
        for _ in range(40):  # ~3,200 characters: a typical report page
            c.drawString(40, y, f"{page + 1}. {line}")
            y -= 19
        c.showPage()
    c.save()
    return buf.getvalue()


def wait_until_up(client: httpx.Client, seconds: int) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            if client.get("/api/health").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)
    sys.exit(f"API did not become healthy within {seconds} s")


def index(client: httpx.Client, name: str, data: bytes, timeout: int) -> dict:
    t0 = time.time()
    r = client.post("/api/documents", files={"file": (name, data)}, headers=SESSION)
    if r.status_code not in (201, 202):
        sys.exit(f"upload of {name} failed: {r.status_code} {r.text[:300]}")
    doc_id = r.json()["id"]
    while time.time() - t0 < timeout:
        docs = client.get("/api/documents", headers=SESSION).json()["documents"]
        doc = next(d for d in docs if d["id"] == doc_id)
        if doc["status"] == "ready":
            print(f"  {name}: {doc['chunk_count']} passages ready in {time.time() - t0:.0f} s")
            return doc
        if doc["status"] == "failed":
            sys.exit(f"indexing {name} failed: {doc['error']}")
        time.sleep(3)
    sys.exit(f"indexing {name} took longer than {timeout} s")


def peak_memory_mb(container: str) -> float:
    for path in ("/sys/fs/cgroup/memory.peak", "/sys/fs/cgroup/memory/memory.max_usage_in_bytes"):
        out = subprocess.run(
            ["docker", "exec", container, "cat", path], capture_output=True, text=True
        )
        if out.returncode == 0 and out.stdout.strip().isdigit():
            return int(out.stdout) / 2**20
    sys.exit("could not read the container's peak memory")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--container", help="docker container name, for the memory check")
    ap.add_argument("--max-peak-mb", type=float, default=450)
    ap.add_argument("--timeout", type=int, default=900, help="seconds per document")
    args = ap.parse_args()

    with httpx.Client(base_url=args.url, timeout=120) as client:
        wait_until_up(client, 180)
        print("Indexing:")
        index(client, "handbook-50-pages.pdf", fifty_page_pdf(), args.timeout)
        # ~1 MB of text where every passage is different, so none come from the cache
        text = "\n\n".join(
            f"Section {i}. {PARAGRAPH * 3} Reference {i * 7919}." for i in range(1300)
        )
        index(client, "notes-1mb.txt", text.encode(), args.timeout)

        hits = client.post(
            "/api/search",
            json={"query": "How many days can employees work remotely?"},
            headers=SESSION,
        ).json()["hits"]
        if not hits:
            sys.exit("search returned nothing")
        print(f"Search: {len(hits)} hits, top score {hits[0]['score']:.3f}")

    if args.container:
        peak = peak_memory_mb(args.container)
        state = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.OOMKilled}} {{.RestartCount}}", args.container],
            capture_output=True,
            text=True,
        ).stdout.split()
        print(
            f"Peak memory: {peak:.0f} MB (budget {args.max_peak_mb:.0f} MB); OOM killed: {state[0]}"
        )
        if state and state[0] == "true":
            sys.exit("container was killed for running out of memory")
        if peak > args.max_peak_mb:
            sys.exit(f"peak memory {peak:.0f} MB is over the {args.max_peak_mb:.0f} MB budget")
    print("Smoke test passed")


if __name__ == "__main__":
    main()

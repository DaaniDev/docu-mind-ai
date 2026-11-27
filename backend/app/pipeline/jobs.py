"""Background indexing: a single worker embeds one document at a time.

One at a time keeps peak memory and CPU bounded on small hosts, and means an upload never
depends on a proxy's request timeout. Progress lives in memory; the job persists status.
"""

import logging
import queue
import threading
from collections.abc import Callable

logger = logging.getLogger(__name__)

Progress = Callable[[float], None]
Cancelled = Callable[[], bool]
Job = Callable[[Progress, Cancelled], None]


class IndexingJobs:
    def __init__(self) -> None:
        self._queue: queue.Queue[tuple[str, Job, Callable[[Exception], None]]] = queue.Queue()
        self._progress: dict[str, float] = {}
        self._cancelled: set[str] = set()
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._order: list[str] = []  # queued and running job ids, oldest first

    def submit(self, job_id: str, run: Job, on_error: Callable[[Exception], None]) -> None:
        with self._lock:
            self._progress[job_id] = 0.0
            self._cancelled.discard(job_id)
            self._order.append(job_id)
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._loop, name="indexing-worker", daemon=True
                )
                self._worker.start()
        self._queue.put((job_id, run, on_error))

    def _loop(self) -> None:
        while True:
            job_id, run, on_error = self._queue.get()
            try:
                if not self.is_cancelled(job_id):
                    run(
                        lambda p, jid=job_id: self._set(jid, p),
                        lambda jid=job_id: self.is_cancelled(jid),
                    )
            except Exception as exc:
                logger.exception("Indexing job %s failed", job_id)
                try:
                    on_error(exc)
                except Exception:
                    logger.exception("Could not record failure for job %s", job_id)
            finally:
                with self._lock:
                    self._progress.pop(job_id, None)
                    self._cancelled.discard(job_id)
                    if job_id in self._order:
                        self._order.remove(job_id)
                self._queue.task_done()

    def _set(self, job_id: str, value: float) -> None:
        with self._lock:
            if job_id in self._progress:
                self._progress[job_id] = max(0.0, min(1.0, value))

    def progress(self, job_id: str) -> float | None:
        """0..1 while queued or running; None when there is no such job."""
        with self._lock:
            return self._progress.get(job_id)

    def ahead(self, job_id: str) -> int:
        """How many jobs (from any session) will run before this one; 0 once it is running."""
        with self._lock:
            if job_id not in self._order:
                return 0
            before = self._order[: self._order.index(job_id)]
            return sum(1 for j in before if j not in self._cancelled)

    def cancel(self, job_id: str) -> None:
        with self._lock:
            if job_id in self._progress:
                self._cancelled.add(job_id)

    def is_cancelled(self, job_id: str) -> bool:
        with self._lock:
            return job_id in self._cancelled

    def wait(self) -> None:
        """Block until every submitted job has finished (used by tests)."""
        self._queue.join()

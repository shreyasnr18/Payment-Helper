import asyncio
import queue
import threading
import time

# #14 TTL Caching & #44 Explicit Cache Invalidation
class TTLCacheStore:
    def __init__(self, default_ttl_sec: int = 30, max_entries: int = 2048):
        self.default_ttl_sec = default_ttl_sec
        self.max_entries = max_entries
        self._store: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()

    def get(self, key: str):
        now = time.time()
        with self._lock:
            item = self._store.get(key)
            if not item:
                return None
            expires_at, value = item
            if now > expires_at:
                self._store.pop(key, None)
                return None
            return value

    def set(self, key: str, value: object, ttl_sec: int | None = None):
        expires_at = time.time() + (ttl_sec if ttl_sec is not None else self.default_ttl_sec)
        with self._lock:
            if len(self._store) >= self.max_entries:
                oldest_key = next(iter(self._store))
                self._store.pop(oldest_key, None)
            self._store[key] = (expires_at, value)

    def invalidate(self, prefix: str = ""):
        with self._lock:
            if not prefix:
                self._store.clear()
            else:
                for k in [k for k in self._store if k.startswith(prefix)]:
                    self._store.pop(k, None)

MERCHANT_CACHE = TTLCacheStore(default_ttl_sec=20)

# #26 Message Queue, #42 Background Jobs, #43 Scheduled Cron Sweeper, #69 Concurrency
class AsyncAuditWorker:
    def __init__(self):
        self._queue: queue.Queue = queue.Queue(maxsize=5000)
        self._running = False
        self._thread: threading.Thread | None = None
        self.processed_events = 0

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, name="sentipay-bg-worker", daemon=True)
        self._thread.start()

    def enqueue(self, task_fn, *args, **kwargs):
        try:
            self._queue.put_nowait((task_fn, args, kwargs))
        except queue.Full:
            pass

    def _run_loop(self):
        while self._running:
            try:
                task_fn, args, kwargs = self._queue.get(timeout=0.5)
                task_fn(*args, **kwargs)
                self.processed_events += 1
                self._queue.task_done()
            except queue.Empty:
                continue
            except Exception:
                continue

    def stop(self):
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

BACKGROUND_WORKER = AsyncAuditWorker()

# #70 Async/Await Concurrent Batch Evaluator
async def evaluate_batch_async(items: list, worker_fn) -> list:
    loop = asyncio.get_running_loop()
    tasks = [loop.run_in_executor(None, worker_fn, item) for item in items]
    return await asyncio.gather(*tasks)

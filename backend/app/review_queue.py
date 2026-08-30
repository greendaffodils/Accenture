"""Human review queue for ESCALATE decisions."""
from __future__ import annotations

from threading import Lock
from typing import Optional

from .schemas import ReviewItem

class ReviewQueue:
    def __init__(self) -> None:
        self._items: list[ReviewItem] = []
        self._lock = Lock()

    def enqueue(self, item: ReviewItem) -> None:
        with self._lock:
            self._items.append(item)

    def all_items(self) -> list[ReviewItem]:
        with self._lock:
            return list(self._items)

    def pending(self) -> list[ReviewItem]:
        with self._lock:
            return [i for i in self._items]

    def get(self, request_id: str) -> Optional[ReviewItem]:
        with self._lock:
            for i in self._items:
                if i.request_id == request_id:
                    return i
        return None

    def remove(self, request_id: str) -> bool:
        with self._lock:
            for idx, i in enumerate(self._items):
                if i.request_id == request_id:
                    self._items.pop(idx)
                    return True
        return False


review_queue = ReviewQueue()

"""In-memory pub/sub event broker for WebSocket broadcasting."""

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class Subscriber:
    """A WebSocket subscriber identified by queue."""
    queue: asyncio.Queue
    topics: set[str] = field(default_factory=set)


class EventBroker:
    """In-memory pub/sub broker for real-time event broadcasting.

    Topics are strings like "workspace:{id}" or "project:{id}".
    When a state change occurs, the service layer publishes to a topic,
    and all connected WebSocket clients subscribed to that topic receive the event.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, list[asyncio.Queue]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def subscribe(self, topic: str, queue: asyncio.Queue) -> None:
        """Subscribe a queue to a topic."""
        async with self._lock:
            self._subscribers[topic].append(queue)
        logger.info("Subscribed to topic: %s (total: %d)", topic, len(self._subscribers[topic]))

    async def unsubscribe(self, topic: str, queue: asyncio.Queue) -> None:
        """Unsubscribe a queue from a topic."""
        async with self._lock:
            if topic in self._subscribers:
                try:
                    self._subscribers[topic].remove(queue)
                except ValueError:
                    pass
                if not self._subscribers[topic]:
                    del self._subscribers[topic]
        logger.info("Unsubscribed from topic: %s", topic)

    async def publish(self, topic: str, event: dict[str, Any]) -> None:
        """Publish an event to all subscribers of a topic."""
        async with self._lock:
            queues = list(self._subscribers.get(topic, []))

        if not queues:
            return

        for q in queues:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                logger.warning("Dropping event for slow subscriber on topic: %s", topic)

    async def publish_multi(self, topics: list[str], event: dict[str, Any]) -> None:
        """Publish an event to multiple topics."""
        for topic in topics:
            await self.publish(topic, event)


# Singleton broker instance
broker = EventBroker()

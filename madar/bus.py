"""قناة الرسائل بين الـ agents (على نمط KQML).
كل agent يسجّل نفسه باسمه، وأي رسالة تتوجّه لاسم المستقبِل."""
from __future__ import annotations

from typing import Callable

from .database import Database
from .config import CONFIG
from .models import Message

Handler = Callable[[Message], dict | None]


class MessageBus:
    def __init__(self, db: Database | None = None):
        self.db = db
        self.handlers: dict[str, Handler] = {}
        self.history: list[Message] = []

    def register(self, name: str, handler: Handler) -> None:
        self.handlers[name] = handler

    def send(self, msg: Message) -> dict | None:
        """يوصّل الرسالة للمستقبِل ويرجّع رده (إن وُجد). يُسجَّل كل شيء."""
        self._record(msg)
        handler = self.handlers.get(msg.receiver)
        if handler is None:
            raise KeyError(f"No agent registered with name '{msg.receiver}'")
        reply = handler(msg)
        if reply is not None:
            self._record(Message("reply", msg.receiver, msg.sender, reply, msg.ontology))
        return reply

    def ask_all(self, sender: str, receivers: list[str], content: dict) -> dict[str, dict | None]:
        """ask-all: نفس السؤال لأكتر من agent، ويرجّع ردّ كل واحد."""
        return {r: self.send(Message("ask-all", sender, r, content)) for r in receivers}

    def _record(self, msg: Message) -> None:
        self.history.append(msg)
        del self.history[:-CONFIG.message_history_limit]
        if self.db is not None:
            self.db.log_message(msg.timestamp, msg.performative, msg.sender, msg.receiver, msg.content)

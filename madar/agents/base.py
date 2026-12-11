"""الـ Agent الأب: كل agent في المشروع يرث منه.
بيحدد: الاسم، النوع، PEAS، وخصائص البيئة (ODESDA)، وطريقة التواصل عبر الـ bus."""
from __future__ import annotations

from ..bus import MessageBus
from ..database import Database
from ..models import Message


class BaseAgent:
    name: str = "base"
    agent_type: str = "simple reflex"          # نوع الـ agent (من المحاضرة)
    peas: dict = {                              # Performance, Environment, Actuators, Sensors
        "performance": "", "environment": "", "actuators": "", "sensors": "",
    }
    odesda: dict = {                            # خصائص البيئة
        "observable": "", "deterministic": "", "episodic": "",
        "static": "", "discrete": "", "agents": "",
    }

    def __init__(self, bus: MessageBus, db: Database):
        self.bus = bus
        self.db = db
        self.bus.register(self.name, self.handle)

    # ---- التواصل ----
    def handle(self, msg: Message) -> dict | None:
        """بيستقبل رسالة ويرد عليها. كل agent بيعيد تعريفها."""
        raise NotImplementedError(f"{self.name} does not handle '{msg.performative}'")

    def ask(self, receiver: str, content: dict, performative: str = "ask-one") -> dict | None:
        return self.bus.send(Message(performative, self.name, receiver, content))

    def tell(self, receiver: str, content: dict) -> dict | None:
        return self.bus.send(Message("tell", self.name, receiver, content))

    # ---- وصف الـ agent (للتوثيق وللواجهة) ----
    def describe(self) -> dict:
        return {"name": self.name, "type": self.agent_type, "peas": self.peas, "odesda": self.odesda}
import json
from pathlib import Path

from madar.agents.base import BaseAgent
from madar.bus import MessageBus
from madar.database import Database
from madar.models import Message, Source


class EchoAgent(BaseAgent):
    name = "echo"

    def handle(self, msg):
        return {"echo": msg.content}


def test_agents_talk_through_bus():
    db = Database(":memory:")
    bus = MessageBus(db)
    echo = EchoAgent(bus, db)
    reply = bus.send(Message("ask-one", "tester", "echo", {"x": 1}))
    assert reply == {"echo": {"x": 1}}
    assert echo.describe()["name"] == "echo"


def test_sources_file_is_valid():
    path = Path(__file__).resolve().parent.parent / "data" / "sources.json"
    sources = [Source(**s) for s in json.loads(path.read_text(encoding="utf-8"))]
    assert len(sources) == 10
    assert len({s.agency for s in sources}) < len(sources)  # فيه مصادر تتبع نفس الوكالة
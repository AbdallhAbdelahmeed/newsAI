"""يولّد docs/PEAS_ODESDA.md من تعريفات الـ agents في الكود نفسه (describe()).
التوثيق ما بيتكتبش باليد، فمستحيل يختلف عن الكود.   الاستخدام:  python make_docs.py"""
from pathlib import Path

from madar.agents.coordinator import build_system
from madar.agents.evaluation import EvaluationAgent
from madar.database import Database

ODESDA_LABELS = {"observable": "Observable", "deterministic": "Deterministic", "episodic": "Episodic",
                 "static": "Static", "discrete": "Discrete", "agents": "Agents"}


def cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def main() -> None:
    system = build_system(Database(":memory:"))
    agents = [system[k] for k in ("coordinator", "selector", "collector", "nlp", "verification")]
    agents.append(EvaluationAgent(system["bus"], system["db"]))
    ordered = [a.describe() for a in agents]

    lines = ["# Agents: PEAS و ODESDA", "",
             "> ملف مولَّد تلقائيًا من الكود بالأمر `python make_docs.py`. لا تعدّله يدويًا.", "",
             "## ملخص", "", "| # | Agent | النوع (Agent Type) |", "|---|---|---|"]
    for i, d in enumerate(ordered, 1):
        lines.append(f"| {i} | `{d['name']}` | {cell(d['type'])} |")
    for d in ordered:
        lines += ["", f"## {d['name']}  ({d['type']})", "", "**PEAS**", "", "| العنصر | الوصف |", "|---|---|"]
        for k in ("performance", "environment", "actuators", "sensors"):
            lines.append(f"| {k.capitalize()} | {cell(d['peas'].get(k, ''))} |")
        lines += ["", "**خصائص البيئة (ODESDA)**", "", "| الخاصية | الحالة |", "|---|---|"]
        for k, label in ODESDA_LABELS.items():
            lines.append(f"| {label} | {cell(d['odesda'].get(k, ''))} |")
    out = Path(__file__).parent / "docs" / "PEAS_ODESDA.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"اتكتب {out} ({len(ordered)} agents)")


if __name__ == "__main__":
    main()

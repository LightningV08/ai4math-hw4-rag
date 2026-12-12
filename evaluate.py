"""Парное сравнение поисковой выдачи реального MCP-сервера."""

import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter

from mcp import Client, StdioServerParameters

from search import MODES, ROOT, load_json

LIMIT = 3
GROUPS = {"main": "questions.json", "control": "control.json"}
LABELS = {"bm25": "BM25", "sheet": "Тот же листок", "linked": "По ссылке"}


def questions():
    cards = {card["id"]: card for card in load_json("cards.json")}
    result = {}
    for group, filename in GROUPS.items():
        for q in load_json(filename):
            ids = set(q["required"])
            if q["id"] in result or not ids or not ids <= cards.keys() or len(ids) != len(q["required"]):
                raise ValueError(f"Ошибка разметки {q['id']}")
            linked = any(dest in ids for i in ids for dest, _ in cards[i]["links"])
            if group == "control" and (len(ids) != 2 or linked):
                raise ValueError(f"Для контроля нужна пара без прямой ссылки: {q['id']}")
            result[q["id"]] = dict(q, group=group, direct=linked)
    return result


async def run(dataset):
    server = StdioServerParameters(command=sys.executable, args=["-X", "utf8", str(ROOT / "server.py")])
    async with Client(server) as client:
        for q in dataset.values():
            for mode in MODES:
                # Разметка остаётся в клиенте. У сервера только вопрос и параметры поиска.
                params = {"query": q["query"], "mode": mode, "limit": LIMIT}
                start = perf_counter()
                result = await client.call_tool("search_hints", params)
                elapsed = (perf_counter() - start) * 1000
                if result.is_error or result.structured_content is None:
                    raise RuntimeError(f"MCP: {result}")
                hits = result.structured_content["hits"]
                ids = {card["id"] for card in hits}
                if len(hits) != LIMIT or len(ids) != LIMIT:
                    raise ValueError(f"В тесте нужны три разные карточки: {q['id']}, {mode}")
                required = set(q["required"])
                yield {
                    "question": q["id"], "group": q["group"], "mode": mode, "hits": hits,
                    "complete": required <= ids, "recall": len(ids & required) / len(required),
                    "mcp_ms": round(elapsed, 3),
                }


def summarize(rows, group):
    by_mode = {mode: {r["question"]: r for r in rows if r["group"] == group and r["mode"] == mode}
               for mode in MODES}
    baseline = {i for i, row in by_mode["bm25"].items() if row["complete"]}
    summary = {}
    for mode, items in by_mode.items():
        full = {i for i, row in items.items() if row["complete"]}
        summary[mode] = {
            "n": len(items), "complete": len(full),
            "macro_recall": sum(r["recall"] for r in items.values()) / len(items),
            "gained": sorted(full - baseline), "lost": sorted(baseline - full),
        }
    return summary


def show_demo(question, rows):
    print(question["query"], "\nЭталон:", ", ".join(question["required"]))
    for r in rows:
        print(f"\n{LABELS[r['mode']]}  |  {'полный набор' if r['complete'] else 'неполный набор'}")
        for i, card in enumerate(r["hits"], 1):
            via = f" ({card['via']['relation']})" if card["via"] else ""
            mark = "+" if card["id"] in question["required"] else " "
            print(f" {mark} {i}. {card['id']}  {card['title']}{via}")
    print("\nЗнак + отмечает карточку из эталона.")


def without_time(report):
    return {**report, "rows": [{k: v for k, v in row.items() if k != "mcp_ms"}
                               for row in report["rows"]]}


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, help="Сохранить новый прогон в отдельный файл")
    parser.add_argument("--demo", help="Показать один вопрос, например C2")
    args = parser.parse_args()
    dataset = questions()
    if args.demo:
        if args.demo not in dataset or args.out:
            parser.error("Для демонстрации нужен существующий ID без --out")
        q = dataset[args.demo]
        show_demo(q, [r async for r in run({args.demo: q})])
        return
    rows = [r async for r in run(dataset)]
    report = {
        "limit": LIMIT,
        "inputs_sha256": {f: sha256((ROOT / "data" / f).read_bytes()).hexdigest()
                          for f in ("cards.json", *GROUPS.values())},
        "summary": {group: summarize(rows, group) for group in GROUPS},
        "rows": rows,
    }
    for group, title in [("main", "Основные вопросы"), ("control", "Пары без прямой ссылки")]:
        print(f"\n{title}       Полное покрытие    Средняя полнота")
        for mode, s in report["summary"][group].items():
            print(f"{LABELS[mode]:24} {s['complete']:2}/{s['n']:<2}             {s['macro_recall']:.1%}")
        linked = report["summary"][group]["linked"]
        print("Ссылка дала полный набор:", ", ".join(linked["gained"]) or "нет")
        print("Ссылка нарушила полное покрытие:", ", ".join(linked["lost"]) or "нет")
        for q in dataset.values():
            if q["group"] != group:
                continue
            found = {r["mode"]: {c["id"] for c in r["hits"]}
                     for r in rows if r["question"] == q["id"]}
            lost = (set(q["required"]) & found["bm25"]) - found["linked"]
            if lost:
                print(f"{q['id']}: ссылка вытеснила {', '.join(sorted(lost))}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(report, out, ensure_ascii=False, indent=2)
            out.write("\n")
        return
    saved = json.loads((ROOT / "runs/retrieval.json").read_text(encoding="utf-8"))
    if without_time(saved) != without_time(report):
        raise ValueError("Результат отличается от сохранённой серии. Для новой серии укажите --out.")
    print(f"\nВсе {len(rows)} ответов MCP совпали с сохранённой серией без учёта времени.")


if __name__ == "__main__":
    asyncio.run(main())

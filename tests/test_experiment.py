"""Проверки корпуса, парных прогонов и привязки оценок к ответам."""

import json
from hashlib import sha256
from unittest import TestCase

from evaluate import questions
from grade import check
from search import ROOT, CardIndex, load_json


class Experiment(TestCase):
    def setUp(self):
        self.index = CardIndex(load_json("cards.json"))
        self.files = {name: json.loads((ROOT / "runs" / f"{name}.json").read_text(encoding="utf-8"))
                      for name in ("retrieval", "generation", "grades")}

    def test_sets(self):
        qs = questions()
        self.assertEqual(len(self.index.cards), 36)
        self.assertEqual(len(qs), 32)
        self.assertEqual(sum(q["group"] == "control" for q in qs.values()), 8)
        self.assertEqual(sum(q["direct"] for q in qs.values()), 19)
        self.assertEqual(sum(len(q["required"]) == 2 for q in qs.values()), 28)
        self.assertEqual(sum(bool(q.get("generate")) for q in qs.values()), 8)

    def test_boundaries(self):
        self.assertEqual(self.index.retrieve("zzzxxyyy", "linked"), [])
        for text, mode, limit in [(" ", "linked", 3), ("пары", "x", 3),
                                  ("пары", "sheet", 0), ("пары", "bm25", 37)]:
            with self.assertRaises(ValueError):
                self.index.retrieve(text, mode, limit)
        q = questions()["C2"]["query"]
        self.assertEqual(self.index.retrieve(q, "linked", 1), self.index.retrieve(q, "bm25", 1))

    def test_displacement(self):
        for q in questions().values():
            before = [c["id"] for c in self.index.retrieve(q["query"], "bm25")]
            after = [c["id"] for c in self.index.retrieve(q["query"], "linked")]
            self.assertEqual(len(set(after)), 3)
            self.assertEqual(before[0], after[0])
            self.assertTrue(set(before[:2]) <= set(after))
            dropped = (set(before) & set(q["required"])) - set(after)
            self.assertEqual(dropped, {"P-lex"} if q["id"] == "X8" else set())

    def test_grades(self):
        counts = check(**self.files)
        self.assertEqual([counts[m]["supported"] for m in ("bm25", "linked")], [2, 3])
        self.assertEqual([counts[m]["math_correct"] for m in ("bm25", "linked")], [2, 5])

    def test_repeat(self):
        repeat = json.loads((ROOT / "runs/repeat.json").read_text(encoding="utf-8"))
        for kind, field, key in [("retrieval", "mcp_ms", "retrieval_ms"),
                                 ("generation", "seconds", "generation_s")]:
            rows = [r for r in self.files[kind]["rows"] if r.get("group", "main") == "main"
                    and r["mode"] in ("bm25", "linked")]
            self.assertEqual(len(rows), 48 if kind == "retrieval" else 16)
            for r, record in zip(rows, repeat[key], strict=True):
                self.assertEqual((r["question"], r["mode"]), (record["question"], record["mode"]))
                content = {k: v for k, v in r.items() if k not in (field, "group")}
                encoded = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                self.assertEqual(sha256(encoded.encode()).hexdigest(), record["sha256"])
                self.assertEqual(r[field], record["repeat" if kind == "retrieval" else "first"])

    def test_stale_answers(self):
        rows = self.files["generation"]["rows"]
        rows[7]["answer"] += " Ошибка"
        with self.assertRaisesRegex(ValueError, "Ответ изменился"):
            check(**self.files)

    def test_incomplete_or_duplicate_series(self):
        rows = self.files["generation"]["rows"]
        rows.append(rows[7])
        with self.assertRaisesRegex(ValueError, "Дублирующая"):
            check(**self.files)
        rows.pop()
        rows.pop()
        with self.assertRaisesRegex(ValueError, "Наборы"):
            check(**self.files)

    def test_changed_input(self):
        self.files["generation"]["rows"][0]["prompt"] += "!"
        with self.assertRaisesRegex(ValueError, "Другой запрос"):
            check(**self.files)

"""Сверить оценки с точными входами и выходами генератора."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from generate import GEN_MODES, MODEL_FLAGS, MODEL_SHA256, citations, inputs_for
from search import ROOT


def indexed(rows):
    items = {}
    for row in rows:
        key = row["question"], row["mode"]
        if key in items:
            raise ValueError(f"Дублирующая строка: {key}")
        items[key] = row
    return items


def check(generation, grades, retrieval):
    inputs = inputs_for(retrieval)
    answers = indexed(generation["rows"])
    marks = indexed(grades)
    if inputs.keys() != answers.keys() or inputs.keys() != marks.keys():
        raise ValueError("Наборы запросов, ответов и оценок различаются")
    if generation["model_sha256"] != MODEL_SHA256 or generation["flags"] != MODEL_FLAGS:
        raise ValueError("Изменились веса или параметры генерации")
    expected = {k: retrieval["inputs_sha256"][k] for k in ("cards.json", "questions.json")}
    if generation["retrieval_inputs_sha256"] != expected:
        raise ValueError("Другая версия корпуса или вопросов")
    totals = {m: {"n": 0, "math_correct": 0, "supported": 0} for m in GEN_MODES}
    for key, source in inputs.items():
        row, mark = answers[key], marks[key]
        if any(row[k] != value for k, value in source.items()):
            raise ValueError(f"Другой запрос или набор карточек: {key}")
        digest = sha256(row["answer"].encode("utf-8")).hexdigest()
        if digest != mark["answer_sha256"]:
            raise ValueError(f"Ответ изменился, требуется новая оценка: {key}")
        refs = citations(row["answer"])
        if refs != row["citations"]:
            raise ValueError(f"Ссылки расходятся с текстом: {key}")
        if (type(mark["math_correct"]) is not bool or type(mark["supported"]) is not bool
                or not mark["reason"].strip()):
            raise ValueError(f"Некорректная оценка: {key}")
        if mark["supported"] and (
            not mark["math_correct"] or not refs or not set(refs) <= set(row["card_ids"])
        ):
            raise ValueError(f"Оценка без подтверждающих ссылок: {key}")
        bucket = totals[row["mode"]]
        bucket["n"] += 1
        bucket["math_correct"] += mark["math_correct"]
        bucket["supported"] += mark["supported"]
    return totals


def main():
    parser = argparse.ArgumentParser()
    for name in ("generation", "grades", "retrieval"):
        parser.add_argument("--" + name, type=Path, default=ROOT / "runs" / f"{name}.json")
    args = parser.parse_args()
    totals = check(**{name: json.loads(path.read_text(encoding="utf-8"))
                      for name, path in vars(args).items()})
    for mode, s in totals.items():
        print(f"{mode}: верная идея {s['math_correct']}/{s['n']}, "
              f"верно и обосновано ссылками {s['supported']}/{s['n']}")


if __name__ == "__main__":
    main()

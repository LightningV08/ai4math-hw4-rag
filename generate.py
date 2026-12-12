"""Сгенерировать парные подсказки из сохранённой выдачи MCP."""

import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

from search import ROOT, CardIndex, load_json


MODEL_SHA256 = "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"
GEN_MODES = ("bm25", "linked")
MODEL_FLAGS = ["-c", "2048", "-ngl", "99", "-n", "180", "--temp", "0", "--seed", "42",
               "-no-cnv", "--no-display-prompt", "--simple-io"]
INSTRUCTION = (
    "Дай короткую математическую подсказку на русском в 1–3 предложениях. "
    "Опирайся на выданные карточки. Укажи идентификаторы источников в квадратных скобках, "
    "например [A-1]. Если из карточек нельзя вывести ответ, явно скажи, чего не хватает. "
    "При нехватке материалов можно отдельно указать идею без ссылки, если ты в ней уверен."
)


def prompt_for(question, hits):
    cards = "\n".join(f"[{hit['id']}] {hit['title']}. {hit['text']}" for hit in hits)
    return (
        f"<|im_start|>system\n{INSTRUCTION}<|im_end|>\n"
        f"<|im_start|>user\nКарточки:\n{cards}\n\nВопрос: {question}<|im_end|>\n"
        "<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )


def inputs_for(retrieval):
    """Восстановить 16 входов по сохранённой выдаче и сверить с локальным поиском."""
    for name in ("cards.json", "questions.json"):
        if sha256((ROOT / "data" / name).read_bytes()).hexdigest() != retrieval["inputs_sha256"][name]:
            raise ValueError(f"Другая версия {name}")
    index = CardIndex(load_json("cards.json"))
    questions = {q["id"]: q for q in load_json("questions.json") if q.get("generate")}
    inputs = {}
    for row in retrieval["rows"]:
        qid, mode = row["question"], row["mode"]
        if qid not in questions or mode not in GEN_MODES:
            continue
        query = questions[qid]["query"]
        if (qid, mode) in inputs or row["hits"] != index.retrieve(query, mode, 3):
            raise ValueError(f"Повтор или расхождение выдачи: {qid}, {mode}")
        inputs[qid, mode] = {
            "question": qid, "mode": mode, "card_ids": [c["id"] for c in row["hits"]],
            "prompt": prompt_for(query, row["hits"]),
        }
    if set(inputs) != {(q, m) for q in questions for m in GEN_MODES}:
        raise ValueError("Нет полной пары режимов для каждого выбранного вопроса")
    return inputs


def citations(answer):
    return re.findall(r"\[([A-Z]+-[a-z]+)\]", answer)


def generate(executable, weights, prompt_path, prompt):
    # Те же окончания строк, что у исходных запросов на Windows.
    prompt_path.write_text(prompt, encoding="utf-8", newline="\r\n")
    start = perf_counter()
    result = subprocess.run(
        [str(executable), "-m", str(weights), *MODEL_FLAGS, "-f", str(prompt_path)],
        capture_output=True, encoding="utf-8", errors="replace", timeout=120, check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr[-2000:])
    answer = result.stdout.strip()
    if not answer or "\ufffd" in answer:
        raise RuntimeError("Пустой или повреждённый ответ")
    return answer, round(perf_counter() - start, 3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--llama", required=True, type=Path)
    parser.add_argument("--weights", required=True, type=Path)
    parser.add_argument("--retrieval", type=Path, default=ROOT / "runs" / "retrieval.json")
    parser.add_argument("--out", type=Path, default=ROOT / "runs" / "reproduced-generation.json")
    args = parser.parse_args()
    partial = args.out.with_suffix(".partial.json")
    if args.out.exists() or partial.exists():
        parser.error("Нужен новый выходной файл. Сохранённая серия не перезаписывается.")
    executable, weights = args.llama.resolve(strict=True), args.weights.resolve(strict=True)
    with weights.open("rb") as file:
        if file_digest(file, "sha256").hexdigest() != MODEL_SHA256:
            parser.error("Нужен проверенный файл Qwen3.5-4B-Q4_K_M.gguf")
    retrieval = json.loads(args.retrieval.read_text(encoding="utf-8"))
    inputs = inputs_for(retrieval)
    version = subprocess.run([str(executable), "--version"], capture_output=True,
                             text=True, encoding="utf-8", timeout=30, check=True)
    report = {
        "model": "unsloth/Qwen3.5-4B-GGUF (Q4_K_M)",
        "model_sha256": MODEL_SHA256,
        "llama_version": (version.stdout + version.stderr).strip(),
        "flags": MODEL_FLAGS,
        "retrieval_inputs_sha256": {k: retrieval["inputs_sha256"][k]
                                    for k in ("cards.json", "questions.json")},
        "rows": [],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="octc-rag-") as directory:
        prompt_path = Path(directory) / "prompt.txt"
        for row in inputs.values():
            answer, seconds = generate(executable, weights, prompt_path, row["prompt"])
            report["rows"].append({
                **row, "answer": answer, "seconds": seconds, "citations": citations(answer),
            })
            partial.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
            print(f"{row['question']} {row['mode']}: {seconds:.2f} s", flush=True)
    partial.rename(args.out)


if __name__ == "__main__":
    main()

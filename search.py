"""Лексический поиск по карточкам и добавление одной связанной карточки."""

from collections import Counter
import json
from math import log
from pathlib import Path
import re
from typing import Literal, get_args


ROOT = Path(__file__).resolve().parent
Mode = Literal["bm25", "sheet", "linked"]
MODES = get_args(Mode)


def load_json(name):
    return json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))


def terms(text):
    return re.findall(r"[^\W_]+", text.casefold().replace("ё", "е"))


class CardIndex:
    def __init__(self, cards):
        self.cards = {card["id"]: card for card in cards}
        if not self.cards or len(self.cards) != len(cards):
            raise ValueError("Карточки должны иметь уникальные ID")
        for card in cards:
            if len(card["links"]) > 1:
                raise ValueError(f"Допустима одна исходящая связь: {card['id']}")
            for target, relation in card["links"]:
                if target not in self.cards or target == card["id"] or not relation:
                    raise ValueError(f"Недопустимая ссылка в {card['id']}: {target}")
        self.counts = {
            card["id"]: Counter(terms(f"{card['title']} {card['text']}"))
            for card in cards
        }
        self.lengths = {card: sum(count.values()) for card, count in self.counts.items()}
        self.avg_length = sum(self.lengths.values()) / len(cards)
        document_frequency = Counter(term for counts in self.counts.values() for term in counts)
        self.idf = {
            term: log(1 + (len(cards) - count + 0.5) / (count + 0.5))
            for term, count in document_frequency.items()
        }

    def rank(self, query):
        query_terms = sorted(set(terms(query)) & self.idf.keys())
        scores = {}
        k1, b = 1.2, 0.75
        for card_id, count in self.counts.items():
            normalizer = k1 * (1 - b + b * self.lengths[card_id] / self.avg_length)
            scores[card_id] = sum(
                self.idf[term] * (count[term] * (k1 + 1)) / (count[term] + normalizer)
                for term in query_terms if count[term]
            )
        return sorted(scores, key=lambda card_id: (-scores[card_id], card_id)), scores

    def retrieve(self, query: str, mode: Mode, limit: int = 3):
        if (not terms(query) or mode not in MODES or type(limit) is not int
                or not 1 <= limit <= len(self.cards)):
            raise ValueError("Нужны непустой запрос, корректный режим и число карточек")
        ranked, scores = self.rank(query)
        anchor = ranked[0]
        if not scores[anchor]:
            return []
        # Отличается только выбор второго места. Остальные места заполняет BM25.
        first = self.cards[anchor]
        neighbor, relation = None, None
        if limit > 1 and mode == "linked" and first["links"]:
            neighbor, relation = first["links"][0]
        if limit > 1 and mode == "sheet":
            neighbor = next((i for i in ranked[1:] if self.cards[i]["sheet"] == first["sheet"]), None)
            relation = "тот же листок"

        ids = [anchor]
        if neighbor:
            ids.append(neighbor)
        ids.extend(i for i in ranked[1:] if scores[i] > 0 and i != neighbor)
        return [
            {
                "id": card_id,
                "sheet": self.cards[card_id]["sheet"],
                "title": self.cards[card_id]["title"],
                "text": self.cards[card_id]["text"],
                "bm25": round(scores[card_id], 8),
                "via": {"from": anchor, "relation": relation} if card_id == neighbor else None,
            }
            for card_id in ids[:limit]
        ]

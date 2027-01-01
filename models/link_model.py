from dataclasses import dataclass, field

from uuid import uuid4


def parse_tags(raw: str | list[str]) -> list[str]:
    parts = raw.split(",") if isinstance(raw, str) else raw
    unique = {}
    for part in parts:
        tag = str(part).strip().lstrip("#").strip()
        if tag:
            unique.setdefault(tag.casefold(), tag)
    return list(unique.values())


def get_status_code(weight: int) -> str:
    return "hard" if weight >= 7 else "easy" if weight <= 2 else "mid"


@dataclass
class SituationPhraseLink:
    situation: str
    phrase: str
    weight: int = 5
    practiced_count: int = 0
    tags: list[str] = field(default_factory=list)
    is_ai: bool = False
    is_reference: bool = False
    kind: str = "link"

    id: str = field(default_factory=lambda: uuid4().hex)

    @property
    def is_draft(self):
        return self.kind != "quote" and not (self.situation.strip() and self.phrase.strip())

    @property
    def group_key(self):
        return self.kind, self.situation.strip().casefold() if self.situation else self.id

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "situation": self.situation,
            "phrase": self.phrase,
            "weight": self.weight,
            "practiced_count": self.practiced_count,
            "tags": self.tags,
            "is_ai": self.is_ai,
            "is_reference": self.is_reference,
            "kind": self.kind,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SituationPhraseLink":
        if not isinstance(data, dict) or any(not isinstance(data.get(k, ""), str) for k in ("situation", "phrase", "id")):
            raise ValueError("Некорректная запись")
        raw_tags = data.get("tags")
        if isinstance(raw_tags, list):
            tags = [str(t).strip().lstrip("#").strip() for t in raw_tags if str(t).strip()]
        else:
            old_tag = str(data.get("tag", "")).strip().lstrip("#").strip()
            tags = [old_tag] if old_tag else []

        sit = str(data.get("situation", "")).strip()
        phr = str(data.get("phrase", "")).strip()
        raw_kind = str(data.get("kind", "")).strip()
        if raw_kind not in ("link", "qa", "quote"):
            raw_kind = "quote" if not sit else "link"

        if not (sit or phr):
            raise ValueError("Пустая запись")
        if raw_kind == "quote" and sit:
            raw_kind = "link"
        return cls(
            id=data.get("id") or uuid4().hex,
            situation=sit,
            phrase=phr,
            weight=max(1, min(10, int(data.get("weight", 5)))),
            practiced_count=max(0, int(data.get("practiced_count", 0))),
            tags=parse_tags(tags),
            is_ai=bool(data.get("is_ai", False)),
            is_reference=bool(data.get("is_reference", False)),
            kind=raw_kind,
        )

    def __eq__(self, other):
        if not isinstance(other, SituationPhraseLink):
            return False
        return (
            self.kind == other.kind
            and self.situation == other.situation
            and self.phrase == other.phrase
        )

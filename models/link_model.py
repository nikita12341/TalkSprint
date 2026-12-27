from dataclasses import dataclass, field

@dataclass
class SituationPhraseLink:
    situation: str
    phrase: str
    weight: int = 5
    practiced_count: int = 0
    tags: list[str] = field(default_factory=list)
    is_ai: bool = False
    is_reference: bool = False

    def to_dict(self) -> dict:
        return {
            "situation": self.situation,
            "phrase": self.phrase,
            "weight": self.weight,
            "practiced_count": self.practiced_count,
            "tags": self.tags,
            "is_ai": self.is_ai,
            "is_reference": self.is_reference,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SituationPhraseLink":
        raw_tags = data.get("tags")
        if isinstance(raw_tags, list):
            tags = [str(t).strip().lstrip("#").strip() for t in raw_tags if str(t).strip()]
        else:
            old_tag = str(data.get("tag", "")).strip().lstrip("#").strip()
            tags = [old_tag] if old_tag else []

        return cls(
            situation=data.get("situation", ""),
            phrase=data.get("phrase", ""),
            weight=data.get("weight", 5),
            practiced_count=data.get("practiced_count", 0),
            tags=tags,
            is_ai=bool(data.get("is_ai", False)),
            is_reference=bool(data.get("is_reference", False)),
        )

    def __eq__(self, other):
        if not isinstance(other, SituationPhraseLink):
            return False
        return self.situation == other.situation and self.phrase == other.phrase

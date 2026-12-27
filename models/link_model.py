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
    kind: str = "link"

    def to_dict(self) -> dict:
        return {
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

        return cls(
            situation=sit,
            phrase=phr,
            weight=data.get("weight", 5),
            practiced_count=data.get("practiced_count", 0),
            tags=tags,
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

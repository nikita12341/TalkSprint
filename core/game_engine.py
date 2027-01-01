import random
from Storage.repository import LinkRepository
from models.link_model import get_status_code


class GameEngine:
    def __init__(self, repository: LinkRepository):
        self.repo = repository
        self.direction = "sit_to_phr"
        self.round_items = []
        self.mode = "sit_to_phr"     # "sit_to_phr" или "phr_to_sit"
        self.input_mode = "voice"    # "voice" (вслух) или "text" (печатать)
        self.selected_tag = "all"    # "all" или конкретный тег
        self.status_filter = "all"   # "all", "hard", "mid", "easy", "new"
        self.kind_filter = "all"     # "all", "link", "qa", "quote"
        self.current_prompt = ""
        self.last_prompt = ""
        self.score = 0
        self.round_duration = 15     # 10, 15, custom или 0 (без таймера)

    def set_mode(self, mode: str):
        self.direction = mode
        self.mode = mode
        self.round_items = []
        self.current_prompt = ""

    def set_input_mode(self, input_mode: str):
        self.input_mode = input_mode

    def set_duration(self, seconds: int):
        self.round_duration = seconds

    def set_tag(self, tag: str):
        self.selected_tag = tag
        self.current_prompt = ""
        self.last_prompt = ""

    def set_status_filter(self, status_filter: str):
        self.status_filter = status_filter
        self.current_prompt = ""
        self.last_prompt = ""

    def set_kind_filter(self, kind_filter: str):
        self.kind_filter = kind_filter
        self.current_prompt = ""
        self.last_prompt = ""

    def _get_filtered_links(self):
        links = [x for x in self.repo.get_all() if not x.is_draft]

        # В режиме «Ситуация -> Фраза» исключаем чистые цитаты, у которых нет ситуации
        if self.mode == "sit_to_phr":
            links = [item for item in links if getattr(item, "kind", "link") != "quote" and item.situation.strip()]

        if self.kind_filter != "all":
            links = [item for item in links if getattr(item, "kind", "link") == self.kind_filter]

        if self.selected_tag != "all":
            links = [item for item in links if self.selected_tag.casefold() in {t.casefold() for t in item.tags}]

        if self.status_filter == "new":
            links = [item for item in links if item.practiced_count == 0]
        elif self.status_filter in ("hard", "mid", "easy"):
            links = [item for item in links if get_status_code(item.weight) == self.status_filter]

        return links

    def next_round(self) -> str | None:
        self.round_items = []
        self.mode = self.direction
        links = self._get_filtered_links()
        if self.direction == "both":
            forward = [x for x in links if x.kind != "quote"]
            self.mode = random.choice(["sit_to_phr", "phr_to_sit"]) if forward else "phr_to_sit"
            if self.mode == "sit_to_phr":
                links = forward

        groups = {}
        for item in links:
            prompt = item.situation if self.mode == "sit_to_phr" else item.phrase
            groups.setdefault((item.kind, prompt), []).append(item)
        if not groups:
            self.current_prompt = ""
            return None
        pool = [key for key in groups if key[1] != self.last_prompt] or list(groups)
        weights = [max(x.weight for x in groups[key]) for key in pool]
        chosen = random.choices(pool, weights=weights, k=1)[0]
        self.round_items = groups[chosen]
        self.current_prompt = self.last_prompt = chosen[1]
        return self.current_prompt

    def get_current_kind(self) -> str:
        """Возвращает тип текущей карточки: 'qa', 'quote' или 'link'."""
        return self.round_items[0].kind if self.round_items else "link"

    def get_matching_variants(self) -> list[str]:
        links = self.round_items
        if self.mode == "sit_to_phr":
            return [
                f"⭐ {item.phrase}" if item.is_reference else item.phrase
                for item in links
            ]

        variants: list[str] = []
        for item in links:
            if getattr(item, "kind", "link") == "quote" or not item.situation.strip():
                variants.append("📜 Цитата без привязки к ситуации (предложи свой контекст)")
            else:
                variants.append(f"⭐ {item.situation}" if item.is_reference else item.situation)
        return variants

    def get_categorized_variants(self) -> tuple[list[str], list[str]]:
        """Возвращает кортеж: (эталонные_варианты, собственные_варианты)."""
        links = self.round_items
        references: list[str] = []
        customs: list[str] = []

        for item in links:
            k = getattr(item, "kind", "link")
            if self.mode == "sit_to_phr":
                if item.is_reference:
                    references.append(item.phrase)
                else:
                    customs.append(item.phrase)
            else:
                if k == "quote" or not item.situation.strip():
                    continue
                if item.is_reference:
                    references.append(item.situation)
                else:
                    customs.append(item.situation)

        return references, customs

    def get_current_tags(self) -> list[str]:
        tags: set[str] = set()
        for item in self.round_items:
            tags.update(item.tags)
        return sorted(tags, key=lambda t: t.lower())

    def calculate_points(self, time_left: int, timed_out: bool) -> int:
        if self.round_duration == 0:
            points = 10
        elif timed_out:
            points = 10
        else:
            points = 10 + max(0, time_left)
        self.score += points
        return points

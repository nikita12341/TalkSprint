import random
from Storage.repository import LinkRepository
from UI import theme

class GameEngine:
    def __init__(self, repository: LinkRepository):
        self.repo = repository
        self.mode = "sit_to_phr"     # "sit_to_phr" или "phr_to_sit"
        self.input_mode = "voice"    # "voice" (вслух) или "text" (печатать)
        self.selected_tag = "all"    # "all" или конкретный тег
        self.status_filter = "all"   # "all", "hard", "mid", "easy", "new"
        self.current_prompt = ""
        self.last_prompt = ""
        self.score = 0
        self.round_duration = 15     # 10, 15, 25 или 0 (без таймера)

    def set_mode(self, mode: str):
        self.mode = mode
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

    def _get_filtered_links(self):
        links = self.repo.get_all()
        if self.selected_tag != "all":
            links = [item for item in links if self.selected_tag in item.tags]

        if self.status_filter == "new":
            links = [item for item in links if item.practiced_count == 0]
        elif self.status_filter in ("hard", "mid", "easy"):
            links = [item for item in links if theme.get_status_code(item.weight) == self.status_filter]

        return links

    def next_round(self) -> str | None:
        links = self._get_filtered_links()
        if not links:
            return None

        weights_map: dict[str, int] = {}
        for item in links:
            key = item.situation if self.mode == "sit_to_phr" else item.phrase
            weights_map[key] = max(weights_map.get(key, 1), item.weight)

        pool = list(weights_map.keys())
        weights = list(weights_map.values())

        if len(pool) > 1 and self.last_prompt in pool:
            idx = pool.index(self.last_prompt)
            pool.pop(idx)
            weights.pop(idx)

        self.current_prompt = random.choices(pool, weights=weights, k=1)[0]
        self.last_prompt = self.current_prompt
        return self.current_prompt

    def get_matching_variants(self) -> list[str]:
        links = self.repo.get_all()
        if self.mode == "sit_to_phr":
            return [
                f"⭐ {item.phrase}" if item.is_reference else item.phrase
                for item in links
                if item.situation == self.current_prompt
            ]
        return [
            f"⭐ {item.situation}" if item.is_reference else item.situation
            for item in links
            if item.phrase == self.current_prompt
        ]

    def get_categorized_variants(self) -> tuple[list[str], list[str]]:
        """Возвращает кортеж: (эталонные_варианты, собственные_варианты)."""
        links = self.repo.get_all()
        references: list[str] = []
        customs: list[str] = []

        for item in links:
            if self.mode == "sit_to_phr" and item.situation == self.current_prompt:
                if item.is_reference:
                    references.append(item.phrase)
                else:
                    customs.append(item.phrase)
            elif self.mode == "phr_to_sit" and item.phrase == self.current_prompt:
                if item.is_reference:
                    references.append(item.situation)
                else:
                    customs.append(item.situation)

        return references, customs

    def get_current_tags(self) -> list[str]:
        tags: set[str] = set()
        for item in self.repo.get_all():
            if (self.mode == "sit_to_phr" and item.situation == self.current_prompt) or \
               (self.mode == "phr_to_sit" and item.phrase == self.current_prompt):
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

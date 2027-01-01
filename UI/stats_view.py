import flet as ft
from Storage.repository import LinkRepository
from models.link_model import SituationPhraseLink
from UI import theme
from UI.status_help_dialog import build_status_help_dialog
from UI.stats_cards import build_situation_stat_card


class StatsView(ft.Column):
    PAGE_SIZE = 50

    def __init__(self, page: ft.Page, repo: LinkRepository):
        super().__init__(visible=False, spacing=12, scroll=ft.ScrollMode.AUTO, expand=True)
        self._page = page
        self.repo = repo

        self.search_query = ""
        self.kind_filter = "all"     # "all", "link", "qa", "quote"
        self.status_filter = "all"   # "all", "hard", "mid", "easy"
        self.sort_desc = False
        self.display_limit = self.PAGE_SIZE

        # Показатели активности (Streak, Сегодня, Рекорд)
        self.streak_text = ft.Text("0 дн.", size=18, weight=ft.FontWeight.BOLD, color=theme.ACCENT_AMBER)
        self.today_text = ft.Text("0", size=18, weight=ft.FontWeight.BOLD, color=theme.ACCENT_CYAN)
        self.best_score_text = ft.Text("0", size=18, weight=ft.FontWeight.BOLD, color=theme.ACCENT_GREEN)

        self.percent_text = ft.Text("0%", size=32, weight=ft.FontWeight.BOLD, color=theme.ACCENT_GREEN)
        self.subtitle_text = ft.Text("Освоено 0 из 0 карточек", size=14, color=ft.Colors.GREY_400)
        self.progress_bar = ft.ProgressBar(value=0, color=theme.ACCENT_GREEN, bgcolor=ft.Colors.GREY_800, height=10, border_radius=5)
        self.total_practices_text = ft.Text("Всего прохождений: 0", size=15, weight=ft.FontWeight.W_500, color=theme.ACCENT_AMBER)
        self.kinds_breakdown_text = ft.Text("📍 Связок: 0  •  ❓ Вопросов: 0  •  📜 Цитат: 0", size=12, color=ft.Colors.GREY_400)

        self.hard_count_text = ft.Text("0", size=18, weight=ft.FontWeight.BOLD, color=theme.ACCENT_RED)
        self.mid_count_text = ft.Text("0", size=18, weight=ft.FontWeight.BOLD, color=theme.ACCENT_AMBER)
        self.easy_count_text = ft.Text("0", size=18, weight=ft.FontWeight.BOLD, color=theme.ACCENT_GREEN)

        self.help_dialog = build_status_help_dialog(on_close=self._close_help)

        self.search_input = ft.TextField(
            hint_text="Найти в статистике...",
            prefix_icon=ft.Icons.SEARCH,
            on_change=self._on_search_change,
            expand=True,
            dense=True,
            suffix=ft.IconButton(icon=ft.Icons.CLEAR, icon_size=16, on_click=self._clear_search),
        )
        self.sort_btn = ft.IconButton(icon=ft.Icons.ARROW_UPWARD, tooltip="Сортировка по прохождениям", on_click=self._toggle_sort)

        self.kind_filter_tabs = ft.SegmentedButton(
            selected={"all"},
            allow_multiple_selection=False,
            on_change=self._on_kind_filter_change,
            expand=True,
            segments=[
                ft.Segment(value="all", label=ft.Text("Все", size=11)),
                ft.Segment(value="link", label=ft.Text("📍 Связки", size=11)),
                ft.Segment(value="qa", label=ft.Text("❓ Вопросы", size=11)),
                ft.Segment(value="quote", label=ft.Text("📜 Цитаты", size=11)),
            ],
        )

        self.filter_tabs = ft.SegmentedButton(
            selected={"all"},
            allow_multiple_selection=False,
            on_change=self._on_filter_change,
            expand=True,
            segments=[
                ft.Segment(value="all", label=ft.Text("Все", size=11)),
                ft.Segment(value="hard", label=ft.Text("🔥 Фокус", size=11)),
                ft.Segment(value="mid", label=ft.Text("🟡 Работа", size=11)),
                ft.Segment(value="easy", label=ft.Text("✅ Готово", size=11)),
            ],
        )

        self.detailed_list = ft.Column(spacing=10)

        activity_card = ft.Container(
            padding=14,
            bgcolor=theme.CARD_BG,
            border_radius=12,
            content=ft.Row([
                ft.Column(
                    [ft.Text("🔥 Серия", size=12, color=ft.Colors.GREY_400), self.streak_text],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    expand=True,
                ),
                ft.Column(
                    [ft.Text("📅 Сегодня", size=12, color=ft.Colors.GREY_400), self.today_text],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    expand=True,
                ),
                ft.Column(
                    [ft.Text("🏆 Рекорд", size=12, color=ft.Colors.GREY_400), self.best_score_text],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    expand=True,
                ),
            ]),
        )

        overview_card = ft.Container(
            padding=16,
            bgcolor=theme.CARD_BG,
            border_radius=12,
            content=ft.Column([
                ft.Row([
                    ft.Column([
                        ft.Row([
                            ft.Text("Уровень автоматизма", size=15, weight=ft.FontWeight.BOLD),
                            ft.IconButton(icon=ft.Icons.HELP_OUTLINE, icon_size=18, icon_color=theme.ACCENT_BLUE, on_click=self._open_help),
                        ], spacing=2),
                        self.subtitle_text,
                    ], spacing=2),
                    self.percent_text,
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                self.progress_bar,
                ft.Divider(height=8),
                self.total_practices_text,
                self.kinds_breakdown_text,
            ], spacing=8),
        )

        summary_card = ft.Container(
            padding=14,
            bgcolor=theme.CARD_BG,
            border_radius=12,
            content=ft.Row([
                ft.Column([ft.Text("🔥 В фокусе", size=12, color=ft.Colors.GREY_400), self.hard_count_text], horizontal_alignment=ft.CrossAxisAlignment.CENTER, expand=True),
                ft.Column([ft.Text("🟡 В процессе", size=12, color=ft.Colors.GREY_400), self.mid_count_text], horizontal_alignment=ft.CrossAxisAlignment.CENTER, expand=True),
                ft.Column([ft.Text("✅ Освоено", size=12, color=ft.Colors.GREY_400), self.easy_count_text], horizontal_alignment=ft.CrossAxisAlignment.CENTER, expand=True),
            ]),
        )

        self.controls = [
            activity_card,
            overview_card,
            summary_card,
            ft.Text("📋 Журнал прохождений:", size=15, weight=ft.FontWeight.BOLD),
            ft.Row([self.search_input, self.sort_btn], spacing=6),
            ft.Row([self.kind_filter_tabs]),
            ft.Row([self.filter_tabs]),
            self.detailed_list,
        ]

    def _open_help(self, e):
        self._page.show_dialog(self.help_dialog)

    def _close_help(self, e):
        self._page.pop_dialog()

    async def _on_search_change(self, e):
        self.search_query = e.control.value.strip().lower()
        await self.render(reset_limit=True)

    async def _clear_search(self, e):
        self.search_input.value = ""
        self.search_query = ""
        await self.render(reset_limit=True)

    async def _on_kind_filter_change(self, e):
        self.kind_filter = list(e.control.selected)[0]
        await self.render(reset_limit=True)

    async def _on_filter_change(self, e):
        self.status_filter = list(e.control.selected)[0]
        await self.render(reset_limit=True)

    async def _toggle_sort(self, e):
        self.sort_desc = not self.sort_desc
        self.sort_btn.icon = ft.Icons.ARROW_DOWNWARD if self.sort_desc else ft.Icons.ARROW_UPWARD
        await self.render(reset_limit=True)

    async def _load_more(self, e):
        self.display_limit += self.PAGE_SIZE
        await self.render(reset_limit=False)

    async def render(self, reset_limit: bool = True):
        if reset_limit:
            self.display_limit = self.PAGE_SIZE

        act = await self.repo.get_activity_stats()
        self.streak_text.value = f"{act['streak']} дн."
        self.today_text.value = f"{act['today_count']} шт."
        self.best_score_text.value = str(act["best_score"])

        all_links = [x for x in self.repo.get_all() if not x.is_draft]
        total = len(all_links)

        if total == 0:
            self.percent_text.value = "0%"
            self.subtitle_text.value = "База пока пуста"
            self.progress_bar.value = 0
            self.total_practices_text.value = "Всего прохождений: 0"
            self.kinds_breakdown_text.value = "📍 Связок: 0  •  ❓ Вопросов: 0  •  📜 Цитат: 0"
            self.hard_count_text.value = self.mid_count_text.value = self.easy_count_text.value = "0"
            self.detailed_list.controls.clear()
            self._page.update()
            return

        hard_cnt = 0
        easy_cnt = 0
        total_runs = 0
        link_cnt = 0
        qa_cnt = 0
        quote_cnt = 0
        filtered: list[SituationPhraseLink] = []

        for item in all_links:
            k = getattr(item, "kind", "link")
            if k == "qa":
                qa_cnt += 1
            elif k == "quote":
                quote_cnt += 1
            else:
                link_cnt += 1

            code = theme.get_status_code(item.weight)
            if code == "hard":
                hard_cnt += 1
            elif code == "easy":
                easy_cnt += 1
            total_runs += item.practiced_count

            if self.kind_filter != "all" and k != self.kind_filter:
                continue
            if self.status_filter != "all" and code != self.status_filter:
                continue
            if self.search_query:
                q = self.search_query
                in_sit = q in item.situation.lower()
                in_phr = q in item.phrase.lower()
                in_tag = any(q in t.lower() for t in item.tags)
                in_ai = q in ("ии", "ai") and item.is_ai
                in_ref = q in ("эталон", "эталоны") and item.is_reference
                in_qa = q in ("вопрос", "вопросы") and k == "qa"
                in_quote = q in ("цитата", "цитаты") and k == "quote"
                if not (in_sit or in_phr or in_tag or in_ai or in_ref or in_qa or in_quote):
                    continue
            filtered.append(item)

        mid_cnt = total - hard_cnt - easy_cnt

        ratio = easy_cnt / total
        self.percent_text.value = f"{int(ratio * 100)}%"
        self.subtitle_text.value = f"Освоено {easy_cnt} из {total} карточек"
        self.progress_bar.value = ratio
        self.total_practices_text.value = f"⚡ Всего прохождений: {total_runs}"
        self.kinds_breakdown_text.value = f"📍 Связок: {link_cnt}  •  ❓ Вопросов: {qa_cnt}  •  📜 Цитат: {quote_cnt}"

        self.hard_count_text.value = str(hard_cnt)
        self.mid_count_text.value = str(mid_cnt)
        self.easy_count_text.value = str(easy_cnt)

        self.detailed_list.controls.clear()
        if not filtered:
            self.detailed_list.controls.append(
                ft.Container(padding=20, alignment=ft.Alignment.CENTER, content=ft.Text("Ничего не найдено.", color=ft.Colors.GREY_400))
            )
            self._page.update()
            return

        # Сначала группируем все отфильтрованные карточки целиком, чтобы группы не разрывались
        grouped: dict[str, list[SituationPhraseLink]] = {}
        for item in filtered:
            k = getattr(item, "kind", "link")
            if k == "quote":
                group_title = "📜 Цитаты (без ситуации)"
            elif k == "qa":
                group_title = f"❓ {item.situation}"
            else:
                group_title = item.situation
            grouped.setdefault(group_title, []).append(item)

        sorted_groups = sorted(
            grouped.items(),
            key=lambda p: sum(x.practiced_count for x in p[1]),
            reverse=self.sort_desc,
        )

        shown_cards = 0
        for sit_title, items in sorted_groups:
            if shown_cards >= self.display_limit:
                break
            self.detailed_list.controls.append(build_situation_stat_card(sit_title, items, self.sort_desc))
            shown_cards += len(items)

        remaining = len(filtered) - shown_cards
        if remaining > 0:
            self.detailed_list.controls.append(
                ft.OutlinedButton(
                    content=f"Показать ещё {min(self.PAGE_SIZE, remaining)} (осталось {remaining})",
                    on_click=self._load_more,
                    expand=True,
                )
            )

        self._page.update()

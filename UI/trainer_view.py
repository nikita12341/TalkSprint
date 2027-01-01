import asyncio
from uuid import uuid4
from UI.review_dialog import review_dialog, save_dialog, show_request
import flet as ft

from core.ai_service import GeminiService
from core.game_engine import GameEngine
from Storage.repository import LinkRepository
from UI import theme
from UI.tag_picker_dialog import build_tag_picker_dialog


class TrainerView(ft.Column):
    def __init__(
        self,
        page: ft.Page,
        engine: GameEngine,
        repo: LinkRepository,
        ai_service: GeminiService,
        on_db_updated=None,
    ):
        super().__init__(visible=True, spacing=10, expand=True, scroll=ft.ScrollMode.AUTO)
        self._page = page
        self.engine = engine
        self.repo = repo
        self.ai = ai_service
        self.on_db_updated = on_db_updated

        # Состояние раунда (совместимо с main.py)
        self.running = False
        self.timer_task: asyncio.Task | None = None
        self.round_duration = 15
        self.remaining_seconds = 0

        # Режимы тренировки: "base" | "sparring" | "association"
        self.practice_mode = "base"
        self.use_random_technique = False
        self.generation = 0
        self.current_technique: dict[str, str] | None = None
        self.sparring_prompt: str = ""
        self.sparring_tag = ""
        self.sparring_dialogue: list[tuple[str, str]] = []
        self.association_pair: tuple[str, str] | None = None
        self.used_association_words: list[str] = []

        self._build_ui()

    # -------------------------------------------------------------------------
    # Методы жизненного цикла, вызываемые из main.py
    # -------------------------------------------------------------------------
    async def load_timer_setting(self):
        self.round_duration = await self.repo.get_round_duration()
        self.engine.set_duration(self.round_duration)
        self._update_mode_summary()

    def refresh_tags(self):
        available = set(self.repo.get_all_tags())
        if self.engine.selected_tag not in ("all", "") and self.engine.selected_tag not in available:
            self.engine.set_tag("all")
        self.stat_total.data.value = f"🃏 {len(self.repo.get_all())}"
        self._update_mode_summary()

    async def refresh_activity_badge(self):
        stats = await self.repo.get_activity_stats()
        self.stat_streak.data.value = f"🔥 {stats.get('streak', 0)} дн."
        self.stat_today.data.value = f"📅 {stats.get('today_count', 0)}"
        self.stat_score.data.value = f"⚡ {self.engine.score}"
        self.stat_total.data.value = f"🃏 {len(self.repo.get_all())}"
        self._update_mode_summary()

    def _cancel_timer(self):
        if self.timer_task and not self.timer_task.done():
            self.timer_task.cancel()
        self.timer_task = None

    def _idle_primary_label(self) -> str:
        if self.practice_mode == "sparring":
            return "🎲 Новый подкол"
        if self.practice_mode == "association":
            return "⚡ Новая пара слов"
        return "▶ Новый раунд"

    def _reset_round_ui(self):
        self.generation += 1
        self._cancel_timer()
        self.running = False
        self.sparring_dialogue.clear()
        self.timer_progress.visible = False
        self.timer_label.value = ""
        self.timer_label.visible = False
        self.badge_row.visible = False
        self.stop_btn.visible = False
        self.retry_start_btn.visible = False
        self.badge_row.controls.clear()
        self.technique_banner.visible = False
        self.answer_input.visible = False
        self.answer_input.value = ""
        self.review_container.visible = False
        self.review_container.controls.clear()
        self.prompt_title.value = "Готов к тренировке?"
        self.prompt_text.value = "Нажми кнопку ниже, чтобы начать раунд, или настрой режим через 🎛."
        self.primary_btn.disabled = False
        self.primary_btn.content = ft.Text(self._idle_primary_label(), weight=ft.FontWeight.BOLD)
        self.skip_btn.visible = False
        self.skip_btn.disabled = False

    async def start_round(self, continue_dialogue=False):
        if self.primary_btn.disabled or self.running:
            return
        self.generation += 1
        self.timer_label.visible = self.badge_row.visible = False
        if self.practice_mode == "sparring":
            await self._start_sparring_round(continue_dialogue=continue_dialogue)
        elif self.practice_mode == "association":
            await self._start_association_round()
        else:
            await self._start_base_round()

    # -------------------------------------------------------------------------
    # Построение чистого UI
    # -------------------------------------------------------------------------
    def _mini_stat(self, icon: str, text: str) -> ft.Container:
        lbl = ft.Text(f"{icon} {text}", size=11, weight=ft.FontWeight.W_600)
        box = ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            border_radius=10,
            bgcolor=theme.CARD_BG,
            content=lbl,
        )
        box.data = lbl
        return box

    def _make_badge(self, text: str, bg=None, fg=None) -> ft.Container:
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            border_radius=8,
            bgcolor=bg or ft.Colors.SURFACE_CONTAINER_HIGHEST,
            content=ft.Text(
                text,
                size=11,
                weight=ft.FontWeight.W_600,
                color=fg or theme.ACCENT_CYAN,
            ),
        )

    def _build_ui(self):
        # 1. Верхняя компактная строка статистики + кнопка параметров
        self.stat_streak = self._mini_stat("🔥", "0 дн.")
        self.stat_today = self._mini_stat("📅", "0")
        self.stat_score = self._mini_stat("⚡", "0")
        self.stat_total = self._mini_stat("🃏", "0")

        self.settings_btn = ft.IconButton(
            icon=ft.Icons.TUNE_ROUNDED,
            tooltip="Параметры раунда (режим, тип, тег, таймер)",
            on_click=self._open_round_settings,
            style=ft.ButtonStyle(
                bgcolor=theme.CARD_BG,
                shape=ft.RoundedRectangleBorder(radius=12),
            ),
        )

        header_row = ft.Row([
            ft.Row([self.stat_streak, self.stat_today, self.stat_score, self.stat_total],
                   expand=True, wrap=True, spacing=5, run_spacing=4),
            self.settings_btn,
        ], spacing=6)

        self.mode_summary_text = ft.Text(
            "База • Все типы • 15 сек",
            size=12,
            color=ft.Colors.GREY_400,
        )

        # 2. Центральная карточка-сцена
        self.timer_progress = ft.ProgressBar(
            value=1.0,
            height=4,
            color=theme.ACCENT_CYAN,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            visible=False,
        )

        self.badge_row = ft.Row(controls=[], wrap=True, spacing=6, run_spacing=4, visible=False)
        self.timer_label = ft.Text("", visible=False, size=13, weight=ft.FontWeight.BOLD, color=theme.ACCENT_CYAN)

        self.stop_btn = ft.IconButton(
            icon=ft.Icons.STOP_CIRCLE_OUTLINED,
            icon_color=theme.ACCENT_RED,
            icon_size=20,
            tooltip="Остановить тренировку",
            visible=False,
            on_click=self._on_stop_click,
        )

        self.card_top_bar = ft.Row(
            controls=[
                self.timer_label,
                ft.Container(expand=True),
                self.stop_btn,
            ],
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        self.prompt_title = ft.Text(
            "Готов к тренировке?",
            size=12,
            color=ft.Colors.GREY_400,
            weight=ft.FontWeight.W_500,
        )

        self.prompt_text = ft.Text(
            "Нажми кнопку ниже, чтобы начать раунд, или настрой режим через 🎛.",
            size=18,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.WHITE,
            selectable=True,
        )

        self.retry_start_btn = ft.FilledTonalButton(
            content="🔄 Повторить запрос",
            visible=False,
            on_click=lambda _: self._page.run_task(self.start_round, bool(self.sparring_dialogue)),
        )

        self.tech_title_lbl = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color=theme.ACCENT_AMBER)
        self.tech_hint_lbl = ft.Text("", size=12, color=ft.Colors.GREY_300)
        self.technique_banner = ft.Container(
            visible=False,
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            border_radius=10,
            bgcolor=ft.Colors.with_opacity(0.15, theme.ACCENT_AMBER),
            border=ft.Border.all(1, ft.Colors.with_opacity(0.5, theme.ACCENT_AMBER)),
            content=ft.Column(spacing=2, controls=[self.tech_title_lbl, self.tech_hint_lbl]),
        )

        self.answer_input = ft.TextField(
            label="Твой ответ / шутка",
            hint_text="Надиктуй через 🎤 на клавиатуре или напиши текст...",
            multiline=True,
            min_lines=2,
            max_lines=4,
            border=ft.OutlineInputBorder(border_radius=12),
            visible=False,
            on_submit=self._on_submit_input,
        )

        self.stage_card = ft.Container(
            padding=16,
            border_radius=16,
            bgcolor=theme.CARD_BG,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            content=ft.Column(
                spacing=10,
                controls=[
                    self.timer_progress,
                    self.card_top_bar,
                    self.badge_row,
                    self.prompt_title,
                    self.prompt_text,
                    self.retry_start_btn,
                    self.technique_banner,
                    self.answer_input,
                ],
            ),
        )

        # 3. Панель действий: «Готово» + «Пропустить»
        self.primary_btn = ft.FilledButton(
            content=ft.Text("▶ Новый раунд", weight=ft.FontWeight.BOLD),
            height=46,
            expand=True,
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=12)),
            on_click=self._on_primary_click,
        )

        self.skip_btn = ft.OutlinedButton(
            content=ft.Text("⏭ Пропустить"),
            height=46,
            visible=False,
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=12)),
            on_click=self._on_skip_click,
        )

        actions_row = ft.Row(controls=[self.primary_btn, self.skip_btn], spacing=10)

        # 4. Контейнер разбора
        self.review_container = ft.Column(spacing=10, visible=False)

        self.controls = [
            header_row,
            self.mode_summary_text,
            self.stage_card,
            self.review_container,
            actions_row,
            ft.TextButton("Последний запрос к ИИ", icon=ft.Icons.HISTORY, on_click=lambda _: show_request(self._page, self.ai.last_request)),
        ]

    def _show_snack(self, message: str):
        snack = ft.SnackBar(content=ft.Text(message), duration=2200, show_close_icon=True)
        self._page.show_dialog(snack)

    def _update_mode_summary(self):
        mode_map = {
            "base": "База",
            "sparring": "🎲 ИИ-спарринг",
            "association": "⚡ Ассоциации",
        }
        kind_map = {
            "all": "Все типы",
            "link": "Связки",
            "qa": "Вопросы",
            "quote": "Цитаты",
        }
        status_map = {
            "all": "",
            "hard": "🔥 Фокус",
            "mid": "🟡 Работа",
            "easy": "✅ Готово",
            "new": "🆕 Новые",
        }

        parts = [mode_map.get(self.practice_mode, "База")]
        if self.practice_mode == "base":
            parts.append(kind_map.get(self.engine.kind_filter, "Все типы"))
            parts.append({"both": "В оба направления", "sit_to_phr": "Прямое", "phr_to_sit": "Обратное"}[self.engine.direction])
            if self.engine.status_filter != "all":
                parts.append(status_map.get(self.engine.status_filter, ""))
        if self.engine.selected_tag and self.engine.selected_tag != "all":
            parts.append(f"#{self.engine.selected_tag}")
        if self.use_random_technique:
            parts.append("🎯 Приём")
        parts.append("Без таймера" if self.round_duration == 0 else f"{self.round_duration} сек")
        self.mode_summary_text.value = " • ".join(p for p in parts if p)

        if not self.running:
            self.primary_btn.content = ft.Text(self._idle_primary_label(), weight=ft.FontWeight.BOLD)

    # -------------------------------------------------------------------------
    # Диалог параметров раунда (с поиском по тегам как во вкладке База)
    # -------------------------------------------------------------------------
    def _open_round_settings(self, e):
        all_tags = self.repo.get_all_tags()
        default_tag = self.engine.selected_tag if self.engine.selected_tag in all_tags else "all"

        state = {
            "mode": self.practice_mode,
            "kind": self.engine.kind_filter,
            "dir": self.engine.direction,
            "status": self.engine.status_filter,
            "tag": default_tag,
            "tech": self.use_random_technique,
            "timer": str(self.round_duration),
        }
        modes = [
            ("base", "Моя база", ft.Icons.STYLE_OUTLINED, theme.ACCENT_CYAN),
            ("sparring", "Спарринг", ft.Icons.FORUM_OUTLINED, theme.ACCENT_AMBER),
            ("association", "Ассоциации", ft.Icons.LIGHTBULB_OUTLINE, ft.Colors.PURPLE_200),
        ]
        mode_row = ft.Row(spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)

        def choose_mode(key):
            state["mode"] = key
            describe(True)

        for key, title, icon, color in modes:
            mode_row.controls.append(ft.Container(
                expand=True, padding=ft.Padding.symmetric(vertical=10, horizontal=2),
                border_radius=12, on_click=lambda _, k=key: choose_mode(k),
                content=ft.Column([ft.Icon(icon, color=color, size=23),
                                   ft.Text(title, size=11, text_align=ft.TextAlign.CENTER,
                                           weight=ft.FontWeight.W_600)],
                                  tight=True, spacing=6, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            ))

        kind_dd = ft.Dropdown(
            expand=True, text_size=14,
            label="Тип карточек",
            value=state["kind"],
            options=[
                ft.dropdown.Option("all", "Все типы"),
                ft.dropdown.Option("link", "📍 Связки"),
                ft.dropdown.Option("qa", "❓ Вопрос → Ответ"),
                ft.dropdown.Option("quote", "📜 Цитаты"),
            ],
        )

        dir_dd = ft.Dropdown(
            expand=True, text_size=14,
            label="Направление",
            value="phr_to_sit" if state["kind"] == "quote" else state["dir"],
            disabled=(state["kind"] == "quote"),
            options=[
                ft.dropdown.Option("both", "В оба направления"),
                ft.dropdown.Option("sit_to_phr", "Контекст → Фраза"),
                ft.dropdown.Option("phr_to_sit", "Фраза → Контекст"),
            ],
        )

        def on_kind_dd_change(ev):
            if kind_dd.value == "quote":
                dir_dd.value = "phr_to_sit"
                dir_dd.disabled = True
            else:
                dir_dd.disabled = False
            describe(ev)

        kind_dd.on_select = on_kind_dd_change

        status_dd = ft.Dropdown(
            expand=True, text_size=14,
            label="Статус освоения",
            value=state["status"],
            options=[
                ft.dropdown.Option("all", "Любой статус"),
                ft.dropdown.Option("hard", "🔥 Фокус (сложные)"),
                ft.dropdown.Option("mid", "🟡 В работе"),
                ft.dropdown.Option("new", "🆕 Новые (0 тренировок)"),
                ft.dropdown.Option("easy", "✅ Освоенные"),
            ],
        )

        def _tag_btn_text(tag_val: str):
            if tag_val and tag_val != "all":
                return ft.Text(f"#{tag_val}", max_lines=2, overflow=ft.TextOverflow.ELLIPSIS)
            return f"Все теги ({len(all_tags)})"

        tag_pick_btn = ft.OutlinedButton(
            content=_tag_btn_text(state["tag"]), icon=ft.Icons.TAG,
            expand=True,
        )

        tag_clear_btn = ft.IconButton(
            icon=ft.Icons.CLEAR,
            icon_size=18,
            tooltip="Сбросить выбранный тег",
            visible=(state["tag"] != "all"),
        )

        def on_clear_tag(ev):
            state["tag"] = "all"
            tag_pick_btn.content = _tag_btn_text("all")
            tag_clear_btn.visible = False
            self._page.update()

        tag_clear_btn.on_click = on_clear_tag

        def on_open_tag_search(ev):
            def on_tag_picked(picked_tag: str):
                state["tag"] = picked_tag
                tag_pick_btn.content = _tag_btn_text(picked_tag)
                tag_clear_btn.visible = picked_tag != "all"
                self._page.update()

            picker_dlg = build_tag_picker_dialog(
                self._page,
                tags=self.repo.get_all_tags(),
                selected_tag=state["tag"],
                on_select_callback=on_tag_picked,
                include_all_option=True,
            )
            self._page.show_dialog(picker_dlg)

        tag_pick_btn.on_click = on_open_tag_search

        tag_picker_row = ft.Row(
            controls=[tag_pick_btn, tag_clear_btn],
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        tech_sw = ft.Switch(
            label="🎯 Приём юмора",
            value=state["tech"],
        )

        timer_dd = ft.Dropdown(
            expand=True, text_size=14,
            label="Таймер на ответ",
            value=state["timer"],
            options=[
                ft.dropdown.Option("0", "Без таймера"),
                ft.dropdown.Option("10", "10 секунд (блиц)"),
                ft.dropdown.Option("15", "15 секунд"),
                ft.dropdown.Option("20", "20 секунд"),
                ft.dropdown.Option("30", "30 секунд"),
                ft.dropdown.Option("45", "45 секунд"),
                ft.dropdown.Option("60", "60 секунд"),
            ],
        )

        base_options = ft.Column([ft.Row([kind_dd]), ft.Row([dir_dd]), ft.Row([status_dd])],
                                 tight=True, spacing=14)
        hint = ft.Text(size=12, color=theme.ACCENT_CYAN)
        def describe(ev=None):
            for tile, (key, _, _, color) in zip(mode_row.controls, modes):
                selected = state["mode"] == key
                tile.bgcolor = ft.Colors.with_opacity(0.15, color) if selected else theme.CARD_BG
                tile.border = ft.Border.all(1, color if selected else ft.Colors.TRANSPARENT)
            base = state["mode"] == "base"
            base_options.visible = base
            hint.value = {
                "base": "Оба направления выбираются случайно. Цитаты — только в обратном. Новые — до первого завершения.",
                "sparring": "Отвечай собеседнику. «Продолжить» передаёт всю историю текущего диалога.",
                "association": "Объедини два слова неожиданным сравнением или шуткой.",
            }[state["mode"]]
            if kind_dd.value == "qa":
                dir_dd.options[1].text = "Вопрос → Ответ"
                dir_dd.options[2].text = "Ответ → Вопрос"
            else:
                dir_dd.options[1].text = "Контекст → Фраза"
                dir_dd.options[2].text = "Фраза → Контекст"
            if ev:
                self._page.update()
        describe()

        async def apply_settings(ev):
            if self.running or self.primary_btn.disabled or self.practice_mode != state["mode"]:
                self._reset_round_ui()
            selected_kind = kind_dd.value or "all"
            selected_dir = "phr_to_sit" if selected_kind == "quote" else (dir_dd.value or "sit_to_phr")

            self.practice_mode = state["mode"]
            self.engine.set_kind_filter(selected_kind)
            self.engine.set_mode(selected_dir)
            self.engine.set_status_filter(status_dd.value or "all")
            self.engine.set_tag(state["tag"] or "all")
            self.use_random_technique = bool(tech_sw.value)
            self.round_duration = int(timer_dd.value or 15)
            self.engine.set_duration(self.round_duration)
            await self.repo.save_round_duration(self.round_duration)
            self._update_mode_summary()
            self._page.pop_dialog()
            self._page.update()

        dlg = ft.AlertDialog(
            title=ft.Text("Параметры раунда", size=19, weight=ft.FontWeight.BOLD),
            inset_padding=16, scrollable=True,
            content=ft.Container(width=440, content=ft.Column(
                tight=True,
                spacing=14,
                controls=[
                    mode_row,
                    hint,
                    base_options,
                    tag_picker_row,
                    tech_sw,
                    ft.Row([timer_dd]),
                ],
            )),
            actions=[
                ft.TextButton("Отмена", on_click=lambda _: self._page.pop_dialog()),
                ft.FilledButton("Применить", on_click=apply_settings),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dlg)

    # -------------------------------------------------------------------------
    # Логика запуска, пропуска, остановки и завершения раундов
    # -------------------------------------------------------------------------
    async def _on_primary_click(self, e):
        if self.running:
            await self._finish_round(timed_out=False)
        else:
            await self.start_round()

    async def _on_skip_click(self, e):
        if not self.running:
            return
        self._cancel_timer()
        self.running = False
        await self.start_round(continue_dialogue=self.practice_mode == "sparring")

    def _on_stop_click(self, e):
        self._reset_round_ui()
        self._show_snack("⏹ Тренировка остановлена")
        self._page.update()

    async def _on_submit_input(self, e):
        if self.running:
            await self._finish_round(timed_out=False)

    def _set_technique_banner(self, tech: dict[str, str] | None):
        self.current_technique = tech
        if tech:
            self.tech_title_lbl.value = f"🎯 Приём раунда: {tech['name']}"
            self.tech_hint_lbl.value = tech["hint"]
            self.technique_banner.visible = True
        else:
            self.technique_banner.visible = False

    def _begin_round_state(self):
        self._cancel_timer()
        self.running = True
        self.badge_row.visible = True
        self.timer_label.visible = True
        self.retry_start_btn.visible = False
        self.review_container.visible = False
        self.review_container.controls.clear()

        self.answer_input.value = ""
        self.answer_input.visible = True
        self.answer_input.disabled = False

        self.primary_btn.content = ft.Text("✅ Готово", weight=ft.FontWeight.BOLD)
        self.skip_btn.visible = True
        self.skip_btn.disabled = False
        self.stop_btn.visible = True

        if self.round_duration > 0:
            self.remaining_seconds = self.round_duration
            self.timer_progress.value = 1.0
            self.timer_progress.color = theme.ACCENT_CYAN
            self.timer_progress.visible = True
            self.timer_label.value = f"⏱ {self.remaining_seconds} с"
            self.timer_label.color = theme.ACCENT_CYAN
            self.timer_task = self._page.run_task(self._timer_loop)
        else:
            self.timer_progress.visible = False
            self.timer_label.value = "∞ Без таймера"
            self.timer_label.color = ft.Colors.GREY_400

        self._page.update()
        if self.answer_input.parent is not None:
            self._page.run_task(self._focus_answer, self.generation)

    async def _focus_answer(self, generation):
        if generation == self.generation and self.running and self.answer_input.parent is not None:
            await self.answer_input.focus()

    async def _timer_loop(self):
        try:
            while self.remaining_seconds > 0 and self.running:
                await asyncio.sleep(1)
                if not self.running:
                    return
                self.remaining_seconds -= 1
                ratio = max(0.0, self.remaining_seconds / max(1, self.round_duration))
                self.timer_progress.value = ratio
                self.timer_label.value = f"⏱ {self.remaining_seconds} с"
                if self.remaining_seconds <= 5:
                    self.timer_progress.color = theme.ACCENT_RED
                    self.timer_label.color = theme.ACCENT_RED
                self._page.update()

            if self.running:
                self.timer_task = None
                await self._finish_round(timed_out=True)
        except asyncio.CancelledError:
            pass

    async def _start_base_round(self):
        if self.engine.kind_filter == "quote" and self.engine.mode == "sit_to_phr":
            self.engine.set_mode("phr_to_sit")
            self._update_mode_summary()

        prompt_str = self.engine.next_round()
        if not prompt_str:
            self._reset_round_ui()
            self._show_snack("⚠️ Нет карточек под выбранные фильтры.")
            self._page.update()
            return

        self.sparring_dialogue.clear()
        self.association_pair = None
        self._set_technique_banner(None)

        if self.use_random_technique:
            if not self.ai.is_configured:
                self._reset_round_ui()
                self._show_snack("⚠️ Для генерации приёмов юмора укажи ключ API в Настройках.")
                self._page.update()
                return

            self.primary_btn.disabled = True
            self.skip_btn.visible = False
            self.stop_btn.visible = True
            self.retry_start_btn.visible = False
            self.prompt_title.value = "🎯 ИИ подбирает приём юмора..."
            self.prompt_text.value = prompt_str
            self.review_container.visible = False
            self._page.update()

            try:
                generation = self.generation
                tech = await self.ai.generate_comedy_technique(context_hint=prompt_str)
                if generation != self.generation:
                    return
                self._set_technique_banner(tech)
                self.primary_btn.disabled = False
            except Exception as ex:
                if generation != self.generation:
                    return
                self.primary_btn.disabled = False
                self.stop_btn.visible = False
                self.prompt_title.value = "⚠️ Ошибка генерации приёма"
                self.prompt_text.value = str(ex)
                self.retry_start_btn.visible = True
                self._page.update()
                return

        k = self.engine.get_current_kind()
        tags = self.engine.get_current_tags()
        self.badge_row.controls = [
            self._make_badge({"link": "📍 Связка", "qa": "❓ Вопрос", "quote": "📜 Цитата"}.get(k, "Карточка"))
        ] + [self._make_badge(f"#{t}") for t in tags[:3]]

        self.prompt_text.value = prompt_str
        if k == "qa" and self.engine.mode == "phr_to_sit":
            self.prompt_title.value = "Ответ:"
            self.answer_input.label = "Какой вопрос ему подходит?"
        elif k == "qa":
            self.prompt_title.value = "Реплика собеседника:"
            self.answer_input.label = "Твой ответ"
        elif k == "quote":
            self.prompt_title.value = "Вспомни или обыграй цитату:"
            self.answer_input.label = "Твой вариант / контекст"
        elif self.engine.mode == "sit_to_phr":
            self.prompt_title.value = "Контекст:"
            self.answer_input.label = "Что ответишь?"
        else:
            self.prompt_title.value = "Фраза:"
            self.answer_input.label = "К какой ситуации подойдёт?"

        self._begin_round_state()

    async def _start_association_round(self):
        if not self.ai.is_configured:
            self._reset_round_ui()
            self._show_snack("⚠️ Сначала укажи ключ API во вкладке «Настройки»!")
            self._page.update()
            return

        self.sparring_dialogue.clear()
        self._set_technique_banner(None)

        self.primary_btn.disabled = True
        self.skip_btn.visible = False
        self.stop_btn.visible = True
        self.retry_start_btn.visible = False
        self.prompt_title.value = "⚡ ИИ генерирует пару слов..."
        self.prompt_text.value = "Готовься искать неожиданную связь..."
        self.review_container.visible = False
        self._page.update()

        try:
            generation = self.generation
            cur_tag = self.engine.selected_tag
            res = await self.ai.generate_association_pair(
                topic="" if cur_tag == "all" else cur_tag,
                with_technique=self.use_random_technique,
                exclude_words=self.used_association_words,
            )
            if generation != self.generation:
                return
            w1, w2 = res["word1"], res["word2"]
            self.association_pair = (w1, w2)
            self.used_association_words.extend([w1, w2])
            if len(self.used_association_words) > 30:
                self.used_association_words = self.used_association_words[-30:]

            self._set_technique_banner(res.get("technique"))

            self.badge_row.controls = [self._make_badge("⚡ Ассоциации")]
            self.prompt_title.value = "Свяжи два слова в одну шутку или сравнение:"
            self.prompt_text.value = f"«{w1}»  +  «{w2}»"
            self.answer_input.label = "Твоя шутка / связка"

            self.primary_btn.disabled = False
            self._begin_round_state()
        except Exception as ex:
            if generation != self.generation:
                return
            self.primary_btn.disabled = False
            self.stop_btn.visible = False
            self.prompt_title.value = "⚠️ Ошибка генерации ассоциаций"
            self.prompt_text.value = str(ex)
            self.retry_start_btn.visible = True
            self._page.update()

    async def _start_sparring_round(self, continue_dialogue: bool = False):
        if not self.ai.is_configured:
            self._reset_round_ui()
            self._show_snack("⚠️ Сначала укажи ключ API во вкладке «Настройки»!")
            self._page.update()
            return

        if not continue_dialogue:
            self.sparring_dialogue.clear()
        elif self.sparring_dialogue and self.sparring_dialogue[-1][0] == "Собеседник":
            self.sparring_dialogue.append(("Ты", "[пропуск]"))

        self.association_pair = None
        self._set_technique_banner(None)

        self.primary_btn.disabled = True
        self.skip_btn.visible = False
        self.stop_btn.visible = True
        self.retry_start_btn.visible = False
        self.prompt_title.value = "🎲 ИИ придумывает подкол..."
        self.prompt_text.value = "Готовься отвечать с ходу..."
        self.review_container.visible = False
        self._page.update()

        try:
            generation = self.generation
            cur_tag = self.engine.selected_tag
            res = await self.ai.generate_sparring_prompt(
                topic="" if cur_tag == "all" else cur_tag,
                with_technique=self.use_random_technique,
                previous_dialogue=self.sparring_dialogue.copy() if continue_dialogue else None,
            )
            if generation != self.generation:
                return
            self.sparring_prompt = res["prompt"]
            self.sparring_tag = res.get("context_tag", "")
            self.sparring_dialogue.append(("Собеседник", self.sparring_prompt))
            self._set_technique_banner(res.get("technique"))

            turn_num = (len(self.sparring_dialogue) + 1) // 2
            self.badge_row.controls = [
                self._make_badge(f"🎲 ИИ-спарринг • Ход {turn_num}"),
            ]
            if self.sparring_tag:
                self.badge_row.controls.append(self._make_badge(f"#{self.sparring_tag}"))
            self.prompt_title.value = "Собеседник говорит:"
            self.prompt_text.value = f"«{self.sparring_prompt}»"
            self.answer_input.label = "Твой контр-ответ"

            self.primary_btn.disabled = False
            self._begin_round_state()
        except Exception as ex:
            if generation != self.generation:
                return
            self.primary_btn.disabled = False
            self.stop_btn.visible = False
            self.prompt_title.value = "⚠️ Ошибка ИИ-спарринга"
            self.prompt_text.value = str(ex)
            self.retry_start_btn.visible = True
            self._page.update()

    async def _finish_round(self, timed_out: bool = False):
        if not self.running:
            return
        self._cancel_timer()
        self.running = False

        user_ans = (self.answer_input.value or "").strip()
        self.answer_input.disabled = True
        self.answer_input.visible = False
        self.badge_row.visible = False
        self.timer_progress.visible = False
        self.timer_label.color = theme.ACCENT_AMBER if timed_out else theme.ACCENT_GREEN
        self.timer_label.value = "⏰ Время вышло" if timed_out else "✅ Ответ принят"
        self.stop_btn.visible = False

        self.primary_btn.content = ft.Text(self._idle_primary_label(), weight=ft.FontWeight.BOLD)
        self.skip_btn.visible = False

        self.primary_btn.disabled = True
        generation = self.generation
        if self.practice_mode == "base":
            await self.repo.update_round({x.id for x in self.engine.round_items},
                                         int(timed_out and not user_ans), completed=True)
        if user_ans:
            self.engine.calculate_points(self.remaining_seconds, timed_out)
        await self.repo.record_practice(self.engine.score)
        await self.refresh_activity_badge()
        if self.on_db_updated:
            await self.on_db_updated()
        if generation != self.generation:
            return
        self.primary_btn.disabled = False

        if self.practice_mode == "sparring":
            self.sparring_dialogue.append(
                ("Ты", user_ans if user_ans else "[промолчал / не успел ответить]")
            )

        self._render_review(user_ans)
        self._page.update()

    def snapshot(self, answer):
        sparring = self.practice_mode == "sparring"
        base = self.practice_mode == "base"
        prompt = self.engine.current_prompt
        kind = self.engine.get_current_kind()
        tags = self.engine.get_current_tags()
        if sparring:
            prompt, kind = self.sparring_prompt, "qa"
            tags = [self.sparring_tag] if self.sparring_tag else []
        elif not base:
            prompt = "Свяжи слова: " + " и ".join(self.association_pair)
            kind, tags = "association", ["ассоциации"]
        elif self.engine.mode == "sit_to_phr":
            tags = self.repo.card_tags(kind, prompt)
        return dict(id=uuid4().hex, prompt_text=prompt, user_answer=answer,
                    mode=self.engine.mode if base else "sit_to_phr", card_kind=kind,
                    tags=tags, is_sparring=sparring, history=self.sparring_dialogue[:-2] if sparring else [],
                    ids=[x.id for x in self.engine.round_items] if base else [],
                    technique=(self.current_technique or {}).get("name", ""),
                    reference_answers=self.engine.get_categorized_variants()[0] if base else [])

    def _render_review(self, user_ans: str):
        self.review_container.controls.clear()
        self.review_container.visible = True

        review = self.snapshot(user_ans)
        # 1. Ответ пользователя (сохраняется как личный ответ: is_ai=False)
        user_header_controls = [
            ft.Text("Твой ответ:", size=12, color=ft.Colors.GREY_400, expand=True),
        ]
        if user_ans:
            def saved(count):
                save_own_btn.icon = ft.Icons.CHECK_CIRCLE
                save_own_btn.tooltip = "В базе"
                save_own_btn.disabled = True
                user_header_controls[0].value = "Твой ответ · ✓ В базе" if count else "Твой ответ · Уже в базе"
            save_own_btn = ft.IconButton(
                icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                icon_color=theme.ACCENT_GREEN,
                icon_size=20,
                tooltip="Сохранить свой ответ в базу",
            )
            save_own_btn.on_click = lambda _: save_dialog(self, review, user_ans, on_saved=saved)
            user_header_controls.append(save_own_btn)

        self.review_container.controls.append(
            ft.Container(
                padding=12,
                border_radius=12,
                bgcolor=ft.Colors.SURFACE_CONTAINER,
                content=ft.Column(
                    spacing=4,
                    controls=[
                        ft.Row(user_header_controls, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        ft.Text(
                            user_ans if user_ans else "— (не успел ответить, нажми кнопку ИИ ниже для идей)",
                            size=15,
                            color=ft.Colors.WHITE if user_ans else ft.Colors.GREY_400,
                            italic=not bool(user_ans),
                        ),
                    ],
                ),
            )
        )

        # 2. Эталоны из базы и кнопки сложности (в режиме базы)
        if self.practice_mode == "base" and self.engine.current_prompt:
            variants = list(self.engine.round_items)
            if variants:
                self.review_container.controls.append(self._variant_list(variants, self.engine.mode))

            def difficulty(label, color):
                return ft.OutlinedButton(ft.Text(label, size=13, text_align=ft.TextAlign.CENTER, color=color),
                    expand=True, style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=2, vertical=10)))

            btn_hard = difficulty("😅 Сложно", theme.ACCENT_RED)
            btn_mid = difficulty("👌 Норм", theme.ACCENT_AMBER)
            btn_easy = difficulty("😎 Легко", theme.ACCENT_GREEN)
            rated = False
            async def rate_card(delta: int, msg: str, clicked_btn: ft.OutlinedButton):
                nonlocal rated
                if rated:
                    return
                rated = True
                btn_hard.disabled = btn_mid.disabled = btn_easy.disabled = True
                await self.repo.update_round(set(review["ids"]), delta)
                clicked_btn.bgcolor = ft.Colors.with_opacity(0.16, theme.ACCENT_CYAN)
                if self.on_db_updated:
                    await self.on_db_updated()
                self._show_snack(msg)
                self._page.update()

            btn_hard.on_click = lambda _: self._page.run_task(rate_card, 1, "Будет выпадать чаще", btn_hard)
            btn_mid.on_click = lambda _: self._page.run_task(rate_card, 0, "Отмечено", btn_mid)
            btn_easy.on_click = lambda _: self._page.run_task(rate_card, -1, "Будет выпадать реже", btn_easy)

            self.review_container.controls.append(
                ft.Row(spacing=8, controls=[btn_hard, btn_mid, btn_easy])
            )

        async def defer(e):
            if any(r["id"] == review["id"] for r in self.repo.pending):
                await self.repo.resolve(review["id"])
                self._show_snack("Метка снята")
            else:
                await self.repo.defer(review.copy())
                self._show_snack("Сохранено в «База → На разбор»")
            sync_mark()

        compact = ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=9, vertical=12))
        later = ft.OutlinedButton(on_click=defer, style=compact)

        def sync_mark():
            pending = any(r["id"] == review["id"] for r in self.repo.pending)
            later.content = "Снять" if pending else "Позже"
            later.icon = ft.Icons.BOOKMARK_REMOVE_OUTLINED if pending else ft.Icons.BOOKMARK_ADD_OUTLINED
            later.tooltip = "Снять с разбора" if pending else "Разобрать через ИИ позже"
            self._page.update()

        sync_mark()
        self.review_container.controls.extend([
            ft.Text("Разбор ответа", size=13, color=theme.ACCENT_CYAN, weight=ft.FontWeight.W_600),
            ft.Row([
                ft.FilledTonalButton("Разобрать с ИИ", icon=ft.Icons.AUTO_AWESOME, style=compact,
                    on_click=lambda _: review_dialog(self, review, on_mark=sync_mark)),
                later,
            ], wrap=True, spacing=6, run_spacing=4),
        ])
        if self.practice_mode == "sparring":
            self.review_container.controls.append(ft.Row([
                ft.FilledButton("Продолжить", icon=ft.Icons.FORUM_OUTLINED, style=compact,
                                on_click=lambda _: self._page.run_task(self.start_round, True)),
                ft.TextButton("Завершить", icon=ft.Icons.FLAG_OUTLINED, style=compact, on_click=self._on_stop_click),
            ], wrap=True, spacing=6))

    def _variant_list(self, variants, mode):
        body = ft.Column(spacing=8, tight=True)
        more = ft.TextButton("Ещё варианты", icon=ft.Icons.EXPAND_MORE)
        pending = {i for review in self.repo.pending for i in review.get("ids", [])}

        def append(e=None):
            start = len(body.controls)
            for item in variants[start:start + 5]:
                value = item.phrase if mode == "sit_to_phr" else item.situation
                labels = [self._make_badge("🤖 ИИ" if item.is_ai else "Свой вариант")]
                if item.is_reference:
                    labels.append(self._make_badge("⭐ Эталон", fg=theme.ACCENT_AMBER))
                if item.id in pending:
                    labels.append(self._make_badge("На разбор", fg=theme.ACCENT_BLUE))
                body.controls.append(ft.Column([
                    ft.Row(labels, wrap=True, spacing=5, run_spacing=4),
                    ft.Text(value or "Предложи свой контекст для цитаты", size=14, selectable=True),
                    ft.Text("  ".join(f"#{t}" for t in item.tags), color=theme.ACCENT_CYAN,
                            size=12, visible=bool(item.tags)),
                ], tight=True, spacing=4))
            more.visible = len(body.controls) < len(variants)
            if e:
                self._page.update()

        more.on_click = append
        append()
        return ft.Container(padding=12, border_radius=12, bgcolor=theme.CARD_BG, content=ft.Column([
            ft.Text(f"Варианты из базы · {len(variants)}", size=13, weight=ft.FontWeight.BOLD,
                    color=theme.ACCENT_BLUE), body, more,
        ], tight=True, spacing=8))

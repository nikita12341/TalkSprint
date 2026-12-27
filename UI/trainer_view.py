import asyncio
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
        self.build_on_user_answer = False
        self.current_technique: dict[str, str] | None = None
        self.sparring_prompt: str = ""
        self.sparring_tag: str = "юмор"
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
        self._cancel_timer()
        self.running = False
        self.sparring_dialogue.clear()
        self.timer_progress.visible = False
        self.timer_label.value = ""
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

    async def start_round(self):
        if self.practice_mode == "sparring":
            await self._start_sparring_round(continue_dialogue=False)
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

        header_row = ft.Row(
            controls=[
                self.stat_streak,
                self.stat_today,
                self.stat_score,
                self.stat_total,
                ft.Container(expand=True),
                self.settings_btn,
            ],
            spacing=5,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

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

        self.badge_row = ft.Row(controls=[], wrap=True, spacing=6)
        self.timer_label = ft.Text("", size=13, weight=ft.FontWeight.BOLD, color=theme.ACCENT_CYAN)

        self.stop_btn = ft.IconButton(
            icon=ft.Icons.STOP_CIRCLE_OUTLINED,
            icon_color=theme.ACCENT_RED,
            icon_size=20,
            tooltip="Остановить тренировку",
            visible=False,
            on_click=self._on_stop_click,
        )

        card_top_bar = ft.Row(
            controls=[
                ft.Container(content=self.badge_row, expand=True),
                self.timer_label,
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
            on_click=lambda _: self._page.run_task(self.start_round),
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
                    card_top_bar,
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
            actions_row,
            self.review_container,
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
    def _open_round_settings(self, e, initial_state: dict | None = None):
        all_tags = self.repo.get_all_tags()
        default_tag = self.engine.selected_tag if self.engine.selected_tag in all_tags else "all"

        state = {
            "mode": self.practice_mode,
            "kind": self.engine.kind_filter,
            "dir": self.engine.mode,
            "status": self.engine.status_filter,
            "tag": default_tag,
            "tech": self.use_random_technique,
            "timer": str(self.round_duration),
        }
        if initial_state:
            state.update(initial_state)

        mode_dd = ft.Dropdown(
            label="Режим тренировки",
            value=state["mode"],
            options=[
                ft.dropdown.Option("base", "🃏 По моей базе карточек"),
                ft.dropdown.Option("sparring", "🎲 ИИ-спарринг (случайные подколы)"),
                ft.dropdown.Option("association", "⚡ Разминка ассоциаций (2 слова)"),
            ],
        )

        kind_dd = ft.Dropdown(
            label="Тип карточек (для базы)",
            value=state["kind"],
            options=[
                ft.dropdown.Option("all", "Все типы"),
                ft.dropdown.Option("link", "📍 Связки"),
                ft.dropdown.Option("qa", "❓ Вопрос → Ответ"),
                ft.dropdown.Option("quote", "📜 Цитаты"),
            ],
        )

        dir_dd = ft.Dropdown(
            label="Направление (для связок)",
            value="phr_to_sit" if state["kind"] == "quote" else state["dir"],
            disabled=(state["kind"] == "quote"),
            options=[
                ft.dropdown.Option("sit_to_phr", "Ситуация → Фраза"),
                ft.dropdown.Option("phr_to_sit", "Фраза → Ситуация"),
            ],
        )

        def on_kind_dd_change(ev):
            if kind_dd.value == "quote":
                dir_dd.value = "phr_to_sit"
                dir_dd.disabled = True
            else:
                dir_dd.disabled = False
            self._page.update()

        kind_dd.on_select = on_kind_dd_change

        status_dd = ft.Dropdown(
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

        def _tag_btn_text(tag_val: str) -> str:
            if tag_val and tag_val != "all":
                return f"🏷️ Тема: #{tag_val} ▾"
            return f"🏷️ Тема / тег: Все ({len(all_tags)}) ▾"

        tag_pick_btn = ft.OutlinedButton(
            content=_tag_btn_text(state["tag"]),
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
            state["mode"] = mode_dd.value or state["mode"]
            state["kind"] = kind_dd.value or state["kind"]
            state["dir"] = dir_dd.value or state["dir"]
            state["status"] = status_dd.value or state["status"]
            state["tech"] = bool(tech_sw.value)
            state["timer"] = timer_dd.value or state["timer"]

            self._page.pop_dialog()

            def on_tag_picked(picked_tag: str):
                state["tag"] = picked_tag
                self._open_round_settings(None, initial_state=state)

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
            label="🎯 Случайный приём юмора перед раундом",
            value=state["tech"],
        )

        timer_dd = ft.Dropdown(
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

        async def apply_settings(ev):
            selected_kind = kind_dd.value or "all"
            selected_dir = "phr_to_sit" if selected_kind == "quote" else (dir_dd.value or "sit_to_phr")

            self.practice_mode = mode_dd.value or "base"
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
            title=ft.Text("🎛 Параметры раунда", size=18, weight=ft.FontWeight.BOLD),
            content=ft.Column(
                tight=True,
                spacing=10,
                scroll=ft.ScrollMode.AUTO,
                controls=[
                    mode_dd,
                    kind_dd,
                    dir_dd,
                    status_dd,
                    tag_picker_row,
                    tech_sw,
                    timer_dd,
                ],
            ),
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
        await self.start_round()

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
        try:
            self._page.run_task(self.answer_input.focus)
        except Exception:
            pass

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
                self._show_snack("⚠️ Для генерации приёмов юмора укажи ключ Gemini API в Настройках.")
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
                tech = await self.ai.generate_comedy_technique(context_hint=prompt_str)
                self._set_technique_banner(tech)
                self.primary_btn.disabled = False
            except Exception as ex:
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
        if k == "qa":
            self.prompt_title.value = "Реплика собеседника:"
            self.answer_input.label = "Твой ответ"
        elif k == "quote":
            self.prompt_title.value = "Вспомни или обыграй цитату:"
            self.answer_input.label = "Твой вариант / контекст"
        elif self.engine.mode == "sit_to_phr":
            self.prompt_title.value = "Ситуация:"
            self.answer_input.label = "Что ответишь?"
        else:
            self.prompt_title.value = "Фраза:"
            self.answer_input.label = "К какой ситуации подойдёт?"

        self._begin_round_state()

    async def _start_association_round(self):
        if not self.ai.is_configured:
            self._reset_round_ui()
            self._show_snack("⚠️ Сначала укажи ключ Gemini API во вкладке «Настройки»!")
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
            cur_tag = self.engine.selected_tag
            res = await self.ai.generate_association_pair(
                topic="" if cur_tag == "all" else cur_tag,
                with_technique=self.use_random_technique,
                exclude_words=self.used_association_words,
            )
            w1, w2 = res["word1"], res["word2"]
            self.association_pair = (w1, w2)
            self.used_association_words.extend([w1, w2])
            if len(self.used_association_words) > 30:
                self.used_association_words = self.used_association_words[-30:]

            self._set_technique_banner(res.get("technique"))

            self.badge_row.controls = [
                self._make_badge("⚡ Ассоциации"),
                self._make_badge("#юмор"),
            ]
            self.prompt_title.value = "Свяжи два слова в одну шутку или сравнение:"
            self.prompt_text.value = f"«{w1}»  +  «{w2}»"
            self.answer_input.label = "Твоя шутка / связка"

            self.primary_btn.disabled = False
            self._begin_round_state()
        except Exception as ex:
            self.primary_btn.disabled = False
            self.stop_btn.visible = False
            self.prompt_title.value = "⚠️ Ошибка генерации ассоциаций"
            self.prompt_text.value = str(ex)
            self.retry_start_btn.visible = True
            self._page.update()

    async def _start_sparring_round(self, continue_dialogue: bool = False):
        if not self.ai.is_configured:
            self._reset_round_ui()
            self._show_snack("⚠️ Сначала укажи ключ Gemini API во вкладке «Настройки»!")
            self._page.update()
            return

        if not continue_dialogue:
            self.sparring_dialogue.clear()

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
            cur_tag = self.engine.selected_tag
            res = await self.ai.generate_sparring_prompt(
                topic="" if cur_tag == "all" else cur_tag,
                with_technique=self.use_random_technique,
                previous_dialogue=self.sparring_dialogue if continue_dialogue else None,
            )
            self.sparring_prompt = res["prompt"]
            self.sparring_tag = res.get("context_tag", "юмор")
            self.sparring_dialogue.append(("Собеседник", self.sparring_prompt))
            self._set_technique_banner(res.get("technique"))

            turn_num = (len(self.sparring_dialogue) + 1) // 2
            self.badge_row.controls = [
                self._make_badge(f"🎲 ИИ-спарринг • Ход {turn_num}"),
                self._make_badge(f"#{self.sparring_tag}"),
            ]
            self.prompt_title.value = "Собеседник говорит:"
            self.prompt_text.value = f"«{self.sparring_prompt}»"
            self.answer_input.label = "Твой контр-ответ"

            self.primary_btn.disabled = False
            self._begin_round_state()
        except Exception as ex:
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
        self.timer_progress.visible = False
        self.timer_label.value = "⏰ Время вышло" if timed_out else "✅ Ответ принят"
        self.stop_btn.visible = False

        self.primary_btn.content = ft.Text(self._idle_primary_label(), weight=ft.FontWeight.BOLD)
        self.skip_btn.visible = False

        if user_ans:
            self.engine.calculate_points(self.remaining_seconds, timed_out)
            await self.repo.record_practice(self.engine.score)
            await self.refresh_activity_badge()
            if self.on_db_updated:
                await self.on_db_updated()
        elif timed_out and self.practice_mode == "base" and self.engine.current_prompt:
            await self.repo.adjust_weight(
                self.engine.mode,
                self.engine.current_prompt,
                1,
                kind_filter=self.engine.kind_filter,
                tag_filter=self.engine.selected_tag,
            )
            if self.on_db_updated:
                await self.on_db_updated()

        if self.practice_mode == "sparring":
            self.sparring_dialogue.append(
                ("Ты", user_ans if user_ans else "[промолчал / не успел ответить]")
            )

        self._render_review(user_ans)
        self._page.update()

    def _is_humor_round(self) -> bool:
        if self.practice_mode in ("sparring", "association"):
            return True
        if self.use_random_technique or self.ai.coach_style == "humor":
            return True
        humor_words = {
            "юмор", "шутка", "шутки", "ирония", "самоирония", "сарказм",
            "подкол", "гипербола", "абсурд", "импровизация", "панчлайн", "каламбур",
        }
        tags = {t.strip().lstrip("#").lower() for t in self.engine.get_current_tags()}
        if self.ai.use_tags and self.engine.selected_tag and self.engine.selected_tag != "all":
            tags.add(self.engine.selected_tag.strip().lstrip("#").lower())
        return bool(tags & humor_words)

    def _build_ai_mode_switcher(
        self,
        ai_box: ft.Container,
        user_ans: str,
        auto_request: bool = True,
    ) -> ft.Control | None:
        if not user_ans.strip():
            return None

        def on_switch_origin(e):
            sel = list(e.control.selected)[0]
            new_flag = (sel == "user")
            if new_flag != self.build_on_user_answer:
                self.build_on_user_answer = new_flag
                if auto_request:
                    self._start_ai_feedback_request(ai_box, user_ans)

        return ft.SegmentedButton(
            selected={"user" if self.build_on_user_answer else "scratch"},
            allow_multiple_selection=False,
            on_change=on_switch_origin,
            expand=True,
            segments=[
                ft.Segment(value="scratch", label=ft.Text("💡 С нуля", size=11)),
                ft.Segment(value="user", label=ft.Text("🛠 На основе моего ответа", size=11)),
            ],
        )

    def _render_ai_prompt_card(self, ai_box: ft.Container, user_ans: str):
        """Показывает кнопку ручного запуска ИИ-разбора (без автоматического запроса)."""
        controls: list[ft.Control] = [
            ft.Text("🤖 ИИ-тренер Gemini", size=13, weight=ft.FontWeight.BOLD, color=theme.ACCENT_CYAN),
        ]

        switcher = self._build_ai_mode_switcher(ai_box, user_ans, auto_request=False)
        if switcher is not None:
            controls.append(ft.Row([switcher]))

        btn_label = "🤖 Разобрать ответ с ИИ" if user_ans.strip() else "💡 Получить идеи от ИИ"
        controls.append(
            ft.FilledTonalButton(
                content=btn_label,
                icon=ft.Icons.AUTO_AWESOME,
                expand=True,
                on_click=lambda _: self._start_ai_feedback_request(ai_box, user_ans),
            )
        )

        if self.practice_mode == "sparring":
            controls.append(
                ft.Row(
                    spacing=8,
                    controls=[
                        ft.OutlinedButton(
                            content="💬 Продолжить диалог",
                            expand=True,
                            on_click=lambda _: self._page.run_task(self._start_sparring_round, True),
                        ),
                        ft.OutlinedButton(
                            content="🏁 Завершить",
                            on_click=self._on_stop_click,
                        ),
                    ],
                )
            )

        ai_box.content = ft.Column(spacing=8, controls=controls)

    def _start_ai_feedback_request(self, ai_box: ft.Container, user_ans: str):
        loading_label = (
            "Gemini докручивает твой ответ..."
            if (user_ans.strip() and self.build_on_user_answer)
            else (
                "Gemini придумывает варианты шуток с нуля..."
                if self._is_humor_round()
                else "Gemini анализирует ответ и подбирает варианты..."
            )
        )
        controls: list[ft.Control] = []
        switcher = self._build_ai_mode_switcher(ai_box, user_ans, auto_request=True)
        if switcher is not None:
            controls.append(ft.Row([switcher]))

        controls.append(
            ft.Row(
                spacing=10,
                controls=[
                    ft.ProgressRing(width=18, height=18, stroke_width=2),
                    ft.Text(loading_label, size=13),
                ],
            )
        )
        ai_box.content = ft.Column(spacing=8, controls=controls)
        self._page.update()
        self._page.run_task(self._load_ai_feedback, ai_box, user_ans)

    def _render_review(self, user_ans: str):
        self.review_container.controls.clear()
        self.review_container.visible = True

        # 1. Ответ пользователя (сохраняется как личный ответ: is_ai=False)
        user_header_controls = [
            ft.Text("Твой ответ:", size=12, color=ft.Colors.GREY_400, expand=True),
        ]
        if user_ans:
            save_own_btn = ft.IconButton(
                icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                icon_color=theme.ACCENT_GREEN,
                icon_size=20,
                tooltip="Сохранить свой ответ в базу",
            )
            prompt_snap = self.sparring_prompt if self.practice_mode == "sparring" else (
                f"Свяжи два слова: «{self.association_pair[0]}» и «{self.association_pair[1]}»"
                if self.practice_mode == "association" and self.association_pair
                else self.engine.current_prompt
            )
            save_own_btn.on_click = lambda ev, b=save_own_btn, p=user_ans, q=prompt_snap: self._page.run_task(
                self._save_ai_phrase, q, p, b, False
            )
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
            variants = self.engine.get_matching_variants()
            if variants:
                self.review_container.controls.append(
                    ft.Container(
                        padding=12,
                        border_radius=12,
                        bgcolor=theme.CARD_BG,
                        content=ft.Column(
                            spacing=6,
                            controls=[
                                ft.Text("Варианты из твоей базы:", size=12, weight=ft.FontWeight.BOLD, color=theme.ACCENT_BLUE),
                                *[ft.Text(f"• {v}", size=14, selectable=True) for v in variants[:5]],
                            ],
                        ),
                    )
                )

            prompt_snapshot = self.engine.current_prompt
            mode_snapshot = self.engine.mode
            kind_snapshot = self.engine.kind_filter
            tag_snapshot = self.engine.selected_tag

            btn_hard = ft.OutlinedButton("😅 Сложно", expand=True)
            btn_mid = ft.OutlinedButton("👌 Норм", expand=True)
            btn_easy = ft.OutlinedButton("😎 Легко", expand=True)

            async def rate_card(delta: int, msg: str, clicked_btn: ft.OutlinedButton):
                btn_hard.disabled = True
                btn_mid.disabled = True
                btn_easy.disabled = True
                await self.repo.adjust_weight(
                    mode_snapshot,
                    prompt_snapshot,
                    delta,
                    kind_filter=kind_snapshot,
                    tag_filter=tag_snapshot,
                )
                clicked_btn.icon = ft.Icons.CHECK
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

        # 3. Блок ручного запроса разбора у ИИ (запрос уходит только по нажатию кнопки)
        if self.ai.is_configured:
            ai_box = ft.Container(
                padding=14,
                border_radius=12,
                bgcolor=theme.CARD_BG,
                border=ft.Border.all(1, ft.Colors.with_opacity(0.45, theme.ACCENT_CYAN)),
            )
            self._render_ai_prompt_card(ai_box, user_ans)
            self.review_container.controls.append(ai_box)

    async def _load_ai_feedback(self, container: ft.Container, user_ans: str):
        try:
            if self.practice_mode == "sparring":
                prompt_text = self.sparring_prompt
                refs = []
                card_kind = "qa"
                tags = ["юмор", self.sparring_tag]
            elif self.practice_mode == "association" and self.association_pair:
                prompt_text = f"Свяжи два слова в шутку: «{self.association_pair[0]}» и «{self.association_pair[1]}»"
                refs = []
                card_kind = "association"
                tags = ["юмор", "ассоциации"]
            else:
                prompt_text = self.engine.current_prompt
                card_kind = self.engine.get_current_kind()
                ref_only, _ = self.engine.get_categorized_variants()
                refs = ref_only
                tags = list(self.engine.get_current_tags())
                if self.ai.use_tags and self.engine.selected_tag and self.engine.selected_tag != "all":
                    if self.engine.selected_tag not in tags:
                        tags.append(self.engine.selected_tag)

            tech_name = self.current_technique["name"] if self.current_technique else ""

            res = await self.ai.evaluate_answer(
                prompt_text=prompt_text,
                user_answer=user_ans,
                reference_answers=refs,
                mode=self.engine.mode,
                card_kind=card_kind,
                tags=tags,
                technique=tech_name,
                is_sparring=(self.practice_mode == "sparring"),
                build_on_user_answer=self.build_on_user_answer,
            )

            title = "🎭 ИИ-разбор (режим юмора)" if res.get("humor_mode") else "🤖 ИИ-разбор"
            score_text = f"Оценка: {res['score']}/10 • {res['verdict']}" if res["score"] > 0 else res["verdict"]
            sug_header = (
                "🛠 Варианты на основе твоего ответа:"
                if (user_ans.strip() and self.build_on_user_answer)
                else "💡 Варианты ответа от ИИ (с нуля):"
            )

            sug_rows = []
            for idx, phrase in enumerate(res.get("suggested_phrases", []), start=1):
                add_btn = ft.IconButton(
                    icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                    icon_color=theme.ACCENT_GREEN,
                    tooltip="Сохранить эту фразу в базу",
                )
                add_btn.on_click = lambda ev, b=add_btn, p=phrase, q=prompt_text: self._page.run_task(
                    self._save_ai_phrase, q, p, b, True
                )
                sug_rows.append(
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                        border_radius=10,
                        bgcolor=ft.Colors.SURFACE_CONTAINER,
                        content=ft.Row(
                            spacing=8,
                            controls=[
                                ft.Text(f"{idx}. {phrase}", size=13, expand=True, selectable=True),
                                add_btn,
                            ],
                        ),
                    )
                )

            extra_controls = []
            if self.practice_mode == "sparring":
                extra_controls.append(
                    ft.Row(
                        spacing=8,
                        controls=[
                            ft.FilledTonalButton(
                                content="💬 Продолжить диалог",
                                expand=True,
                                on_click=lambda _: self._page.run_task(self._start_sparring_round, True),
                            ),
                            ft.OutlinedButton(
                                content="🏁 Завершить",
                                on_click=self._on_stop_click,
                            ),
                        ],
                    )
                )

            header_controls: list[ft.Control] = [
                ft.Text(title, size=13, weight=ft.FontWeight.BOLD, color=theme.ACCENT_CYAN),
            ]
            switcher = self._build_ai_mode_switcher(container, user_ans, auto_request=True)
            if switcher is not None:
                header_controls.append(ft.Row([switcher]))

            container.content = ft.Column(
                spacing=8,
                controls=[
                    *header_controls,
                    ft.Text(score_text, size=14, weight=ft.FontWeight.BOLD),
                    ft.Text(res.get("feedback", ""), size=13, color=ft.Colors.GREY_300),
                    ft.Divider(height=6),
                    ft.Text(sug_header, size=12, weight=ft.FontWeight.BOLD),
                    *sug_rows,
                    *extra_controls,
                ],
            )
            self._page.update()
        except Exception as ex:
            err_controls: list[ft.Control] = []
            switcher = self._build_ai_mode_switcher(container, user_ans, auto_request=True)
            if switcher is not None:
                err_controls.append(ft.Row([switcher]))
            err_controls.extend([
                ft.Text(f"⚠️ Не удалось получить разбор ИИ: {ex}", size=12, color=theme.ACCENT_RED),
                ft.FilledTonalButton(
                    content="🔄 Повторить разбор",
                    on_click=lambda _: self._start_ai_feedback_request(container, user_ans),
                ),
            ])
            container.content = ft.Column(spacing=8, controls=err_controls)
            self._page.update()

    async def _save_ai_phrase(
        self,
        prompt_text: str,
        phrase: str,
        btn: ft.IconButton | None = None,
        is_ai: bool = True,
    ):
        if self.practice_mode == "association":
            added = await self.repo.add_link(prompt_text, phrase, tags=["юмор", "ассоциации"], is_ai=is_ai, kind="link")
        elif self.practice_mode == "sparring":
            added = await self.repo.add_link(self.sparring_prompt, phrase, tags=["юмор", self.sparring_tag], is_ai=is_ai, kind="qa")
        else:
            k = self.engine.get_current_kind()
            tags = list(self.engine.get_current_tags() or ["юмор"])
            if k == "quote":
                added = await self.repo.add_link("", phrase, tags=tags, is_ai=is_ai, kind="quote")
            elif self.engine.mode == "phr_to_sit":
                added = await self.repo.add_link(phrase, self.engine.current_prompt, tags=tags, is_ai=is_ai, kind=k)
            else:
                added = await self.repo.add_link(self.engine.current_prompt, phrase, tags=tags, is_ai=is_ai, kind=k)

        if btn is not None:
            btn.icon = ft.Icons.CHECK_CIRCLE
            btn.icon_color = theme.ACCENT_GREEN
            btn.tooltip = "Уже в базе"
            btn.disabled = True

        if added:
            self.refresh_tags()
            if self.on_db_updated:
                await self.on_db_updated()
            self._show_snack("✅ Вариант сохранён в базу!" if is_ai else "✅ Твой ответ сохранён в базу!")
        else:
            self._show_snack("ℹ️ Такая карточка уже есть в базе")

        self._page.update()

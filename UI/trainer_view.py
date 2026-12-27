import asyncio
import flet as ft
from core.game_engine import GameEngine
from core.ai_service import GeminiService
from Storage.repository import LinkRepository
from UI import theme
from UI.round_review_box import RoundReviewBox
from UI.tag_picker_dialog import build_tag_picker_dialog


class TrainerView(ft.Column):
    def __init__(
        self,
        page: ft.Page,
        engine: GameEngine,
        repo: LinkRepository,
        ai_service: GeminiService,
        on_db_updated,
    ):
        super().__init__(spacing=8, scroll=ft.ScrollMode.AUTO, expand=True)
        self._page = page
        self.engine = engine
        self.repo = repo
        self.ai = ai_service
        self.on_db_updated = on_db_updated

        self.time_left = self.engine.round_duration
        self.running = False
        self.timer_task: asyncio.Task | None = None
        self.is_rating_locked = False
        self.last_user_answer = ""
        self.current_card_kind = "link"

        # Состояние текущего спарринга
        self.sparring_situation = ""
        self.sparring_persona: tuple[str, str] = ("", "")
        self.sparring_history: list[tuple[str, str]] = []

        self.score_text = ft.Text(f"Очки: {self.engine.score}", size=14, weight=ft.FontWeight.BOLD, color=theme.ACCENT_AMBER)
        self.daily_badge_text = ft.Text("📅 0 | 🔥 0 дн.", size=12, color=theme.ACCENT_CYAN)
        self.timer_text = ft.Text(f"{self.time_left} сек", size=17, weight=ft.FontWeight.BOLD, color=theme.ACCENT_GREEN)

        self.mode_tabs = ft.SegmentedButton(
            selected={"0"},
            allow_multiple_selection=False,
            on_change=self._on_mode_change,
            expand=True,
            segments=[
                ft.Segment(value="0", label=ft.Text("Ситуация → Фраза", size=12)),
                ft.Segment(value="1", label=ft.Text("Фраза → Ситуация", size=12)),
            ],
        )

        self.custom_timer_label = ft.Text("⚙️ Своё", size=12)
        self.timer_tabs = ft.SegmentedButton(
            selected={"15"},
            allow_multiple_selection=False,
            on_change=self._on_timer_change,
            expand=True,
            segments=[
                ft.Segment(value="10", label=ft.Text("10с", size=12)),
                ft.Segment(value="15", label=ft.Text("15с", size=12)),
                ft.Segment(value="custom", label=self.custom_timer_label),
                ft.Segment(value="0", label=ft.Text("∞", size=13)),
            ],
        )

        self.kind_dropdown = ft.Dropdown(
            label="Тип",
            value="all",
            dense=True,
            expand=True,
            options=[
                ft.dropdown.Option(key="all", text="🗂️ Все типы"),
                ft.dropdown.Option(key="link", text="📍 Связки"),
                ft.dropdown.Option(key="qa", text="❓ Вопрос–Ответ"),
                ft.dropdown.Option(key="quote", text="📜 Цитаты"),
            ],
            on_select=self._on_kind_filter_change,
        )

        self.status_dropdown = ft.Dropdown(
            label="Статус",
            value="all",
            dense=True,
            expand=True,
            options=[
                ft.dropdown.Option(key="all", text="📋 Все"),
                ft.dropdown.Option(key="hard", text="🔥 Фокус"),
                ft.dropdown.Option(key="mid", text="🟡 В процессе"),
                ft.dropdown.Option(key="easy", text="✅ Готово"),
                ft.dropdown.Option(key="new", text="🆕 Новые"),
            ],
            on_select=self._on_pool_filter_change,
        )

        self.tag_picker_btn = ft.OutlinedButton(
            content="🏷️ Все темы ▾",
            on_click=self._open_tag_picker,
            expand=True,
        )

        self.pool_count_text = ft.Text("", size=11, color=ft.Colors.GREY_400)

        self.prompt_label = ft.Text("Нажми «Новый раунд»", size=12, color=theme.ACCENT_BLUE)
        self.prompt_value = ft.Text("Выбери параметры сверху и начни тренировку.", size=16, weight=ft.FontWeight.W_500)

        self.answer_input = ft.TextField(
            label="Надиктуй через 🎤 на клавиатуре или напиши...",
            prefix_icon=ft.Icons.MIC,
            multiline=True,
            min_lines=2,
            max_lines=3,
            content_padding=12,
            disabled=True,
            visible=True,
        )

        self.review_box = RoundReviewBox(
            on_save_answer=self._save_answer_to_db,
            on_mark_hard=self._mark_hard,
            on_mark_easy=self._mark_easy,
            on_ai_evaluate=self._handle_ai_evaluate,
            on_start_sparring=self._handle_start_sparring,
            on_sparring_send=self._handle_sparring_send,
            on_sparring_finish=self._handle_sparring_finish,
            on_save_ai_suggestion=self._save_ai_suggestion_to_db,
            on_save_sparring_card=self._save_sparring_card_to_db,
        )

        self.controls = [
            ft.Row([self.mode_tabs]),
            ft.Row([self.timer_tabs]),
            ft.Row([self.kind_dropdown, self.status_dropdown], spacing=8),
            ft.Row([self.tag_picker_btn]),
            ft.Row([self.score_text, self.daily_badge_text, self.timer_text], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Container(
                content=ft.Column([
                    ft.Row([self.prompt_label, self.pool_count_text], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    self.prompt_value,
                ], spacing=4),
                padding=12,
                bgcolor=theme.CARD_BG,
                border_radius=12,
            ),
            self.answer_input,
            ft.Row([
                ft.Button(content="Новый раунд", on_click=self.start_round, expand=True),
                ft.FilledButton(content="Готово", on_click=self._on_submit, expand=True),
            ], spacing=8),
            self.review_box,
        ]
        self.refresh_tags()

    async def refresh_activity_badge(self):
        act = await self.repo.get_activity_stats()
        best = max(act["best_score"], self.engine.score)
        self.score_text.value = f"Очки: {self.engine.score} (🏆{best})"
        self.daily_badge_text.value = f"📅 {act['today_count']} | 🔥 {act['streak']} дн."

    def _update_pool_counter(self):
        count = len(self.engine._get_filtered_links())
        self.pool_count_text.value = f"В пуле: {count}"

    def refresh_tags(self):
        tags = self.repo.get_all_tags()
        current = self.engine.selected_tag
        if current != "all" and current not in tags:
            current = "all"
            self.engine.set_tag("all")

        self.tag_picker_btn.content = "🏷️ Все темы ▾" if current == "all" else f"🏷️ #{current} ▾"
        self._update_pool_counter()

    def _open_tag_picker(self, e):
        def on_picked(tag_val: str):
            self.engine.set_tag(tag_val)
            self.refresh_tags()
            self._reset_round_ui()
            self._page.update()

        dlg = build_tag_picker_dialog(
            self._page,
            tags=self.repo.get_all_tags(),
            selected_tag=self.engine.selected_tag,
            on_select_callback=on_picked,
            include_all_option=True,
        )
        self._page.show_dialog(dlg)

    def _cancel_timer(self):
        self.running = False
        if self.timer_task and not self.timer_task.done():
            if asyncio.current_task() is not self.timer_task:
                self.timer_task.cancel()
        self.timer_task = None

    def _reset_round_ui(self):
        self._cancel_timer()
        self.is_rating_locked = False
        self._update_pool_counter()
        self.prompt_label.value = "Нажми «Новый раунд»"
        self.prompt_value.value = "Здесь появится задание..."
        self.answer_input.value = ""
        self.answer_input.disabled = True
        self.answer_input.visible = True
        self.review_box.visible = False
        self.timer_text.color = theme.ACCENT_GREEN
        self.timer_text.value = "∞" if self.engine.round_duration == 0 else f"{self.engine.round_duration} сек"

    async def _on_mode_change(self, e):
        idx = list(e.control.selected)[0]
        self.engine.set_mode("sit_to_phr" if idx == "0" else "phr_to_sit")
        self._reset_round_ui()
        self._page.update()

    async def load_timer_setting(self):
        saved_sec = await self.repo.get_round_duration()
        self.engine.set_duration(saved_sec)
        if saved_sec in (0, 10, 15):
            self.timer_tabs.selected = {str(saved_sec)}
            self.custom_timer_label.value = "⚙️ Своё"
        else:
            self.timer_tabs.selected = {"custom"}
            self.custom_timer_label.value = f"⚙️ {saved_sec}с"
        self._reset_round_ui()

    async def _on_timer_change(self, e):
        val = list(e.control.selected)[0]
        if val != "custom":
            sec = int(val)
            self.custom_timer_label.value = "⚙️ Своё"
            self.engine.set_duration(sec)
            await self.repo.save_round_duration(sec)
            self._reset_round_ui()
            self._page.update()
            return

        initial_sec = self.engine.round_duration if self.engine.round_duration not in (0, 10, 15) else 30
        sec_field = ft.TextField(
            label="Время на ответ (в секундах)",
            value=str(initial_sec),
            hint_text="От 3 до 300 секунд",
            keyboard_type=ft.KeyboardType.NUMBER,
            autofocus=True,
        )
        err_text = ft.Text("", size=12, color=theme.ACCENT_RED, visible=False)

        async def apply_custom_timer(ev):
            raw = (sec_field.value or "").strip()
            if not raw.isdigit() or not (3 <= int(raw) <= 300):
                err_text.value = "⚠️ Введи целое число от 3 до 300 секунд!"
                err_text.visible = True
                self._page.update()
                return

            sec = int(raw)
            self._page.pop_dialog()
            self.custom_timer_label.value = f"⚙️ {sec}с"
            self.timer_tabs.selected = {"custom"}
            self.engine.set_duration(sec)
            await self.repo.save_round_duration(sec)
            self._reset_round_ui()
            self._page.update()

        def cancel_custom_timer(ev):
            self._page.pop_dialog()
            cur = self.engine.round_duration
            if cur in (0, 10, 15):
                self.timer_tabs.selected = {str(cur)}
            else:
                self.timer_tabs.selected = {"custom"}
            self._page.update()

        dlg = ft.AlertDialog(
            title=ft.Text("⏱️ Настройка таймера", size=18, weight=ft.FontWeight.BOLD),
            content=ft.Column([
                ft.Text("Укажи комфортное время на один раунд (от 3 до 300 сек):", size=12, color=ft.Colors.GREY_400),
                sec_field,
                err_text,
            ], tight=True, spacing=8),
            actions=[
                ft.TextButton(content="Отмена", on_click=cancel_custom_timer),
                ft.FilledButton(content="Применить", on_click=apply_custom_timer),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dlg)

    async def _on_kind_filter_change(self, e):
        val = self.kind_dropdown.value or "all"
        self.engine.set_kind_filter(val)
        if val == "quote" and self.engine.mode == "sit_to_phr":
            self.engine.set_mode("phr_to_sit")
            self.mode_tabs.selected = {"1"}
        self._reset_round_ui()
        self._page.update()

    async def _on_pool_filter_change(self, e):
        val = self.status_dropdown.value or "all"
        self.engine.set_status_filter(val)
        self._reset_round_ui()
        self._page.update()

    async def _timer_loop(self):
        if self.engine.round_duration == 0:
            return
        try:
            while self.running and self.time_left > 0:
                await asyncio.sleep(1)
                if not self.running:
                    return
                self.time_left -= 1
                self.timer_text.value = f"{self.time_left} сек"
                if self.time_left <= 5:
                    self.timer_text.color = theme.ACCENT_RED
                self._page.update()

            if self.running and self.time_left == 0:
                await self._finish_round(timed_out=True)
        except asyncio.CancelledError:
            pass
        except Exception as ex:
            print("TIMER ERROR:", ex)

    async def start_round(self, e=None):
        self._cancel_timer()
        self.is_rating_locked = False
        self._update_pool_counter()

        prompt = self.engine.next_round()
        if not prompt:
            empty_messages = {
                "hard": ("🔥 Сложных карточек нет!", "В этой теме нет карточек со статусом «Фокус». Выбери другой статус."),
                "mid": ("🟡 Карточек «В процессе» нет!", "Все карточки либо освоены, либо в фокусе. Выбери другой статус."),
                "easy": ("✅ Освоенных карточек пока нет!", "Оценивай уверенные ответы кнопкой «Легко», чтобы они попали сюда."),
                "new": ("🆕 Новых карточек нет!", "Ты уже проходил все карточки из этого списка. Выбери «Все»."),
            }
            title, desc = empty_messages.get(
                self.engine.status_filter,
                ("Нет карточек для тренировки!", "Добавь карточки во вкладке «База» или смени фильтр сверху."),
            )
            self.prompt_label.value = title
            self.prompt_value.value = desc
            self._page.update()
            return

        self.current_card_kind = self.engine.get_current_kind()

        if self.current_card_kind == "qa":
            if self.engine.mode == "sit_to_phr":
                self.prompt_label.value = "❓ Вопрос (сформулируй ответ):"
                self.answer_input.label = "Надиктуй ответ через 🎤..."
            else:
                self.prompt_label.value = "💡 Ответ (на какой вопрос он отвечает?):"
                self.answer_input.label = "Надиктуй вопрос через 🎤..."
        elif self.current_card_kind == "quote":
            self.prompt_label.value = "📜 Цитата (в какой ситуации применить?):"
            self.answer_input.label = "Надиктуй жизненную ситуацию через 🎤..."
        else:
            if self.engine.mode == "sit_to_phr":
                self.prompt_label.value = "📍 Обстоятельства (отреагируй):"
                self.answer_input.label = "Надиктуй фразу через 🎤..."
            else:
                self.prompt_label.value = "💬 Исходная фраза (в каких обстоятельствах?):"
                self.answer_input.label = "Надиктуй ситуацию через 🎤..."

        self.prompt_value.value = f"«{prompt}»"
        self.time_left = self.engine.round_duration
        self.running = True
        self.last_user_answer = ""
        self.sparring_history = []

        self.timer_text.value = "∞" if self.time_left == 0 else f"{self.time_left} сек"
        self.timer_text.color = theme.ACCENT_GREEN
        self.answer_input.value = ""
        self.answer_input.disabled = False
        self.answer_input.visible = True
        self.review_box.visible = False
        self._page.update()

        try:
            await asyncio.sleep(0.05)
            await self.answer_input.focus()
        except Exception:
            pass

        if self.engine.round_duration > 0:
            self.timer_task = self._page.run_task(self._timer_loop)

    async def _finish_round(self, timed_out=False):
        if not self.running:
            return
        self.running = False
        self.timer_task = None

        user_ans = (self.answer_input.value or "").strip()
        self.last_user_answer = user_ans

        self.answer_input.disabled = True
        self.answer_input.visible = False

        variants = self.engine.get_matching_variants()

        if timed_out and not user_ans:
            msg, color = "⏰ Время вышло! Варианты из базы:", theme.ACCENT_RED
            await self.repo.adjust_weight(self.engine.mode, self.engine.current_prompt, +2)
            await self.refresh_activity_badge()
        else:
            earned = self.engine.calculate_points(self.time_left, timed_out)
            msg, color = f"🔥 Отлично! (+{earned} очков)", theme.ACCENT_GREEN
            act = await self.repo.record_practice(self.engine.score)
            self.score_text.value = f"Очки: {self.engine.score} (🏆{act['best_score']})"
            self.daily_badge_text.value = f"📅 {act['today_count']} | 🔥 {act['streak']} дн."

        self.review_box.show_review(
            msg,
            color,
            variants,
            can_save_text=(len(user_ans) >= 2),
            ai_enabled=self.ai.is_configured,
        )
        self._page.update()
        await self.on_db_updated()

    async def _on_submit(self, e):
        if self.running:
            await self._finish_round(timed_out=False)

    async def _handle_ai_evaluate(self):
        if not self.last_user_answer or not self.engine.current_prompt:
            return
        self.review_box.set_ai_loading(f"⏳ Gemini подбирает {self.ai.suggestions_count} вариантов и разбор...")
        self._page.update()
        refs, customs = self.engine.get_categorized_variants()
        active_tags = [self.engine.selected_tag] if self.engine.selected_tag != "all" else []
        try:
            res = await self.ai.evaluate_answer(
                self.engine.mode,
                self.engine.current_prompt,
                self.last_user_answer,
                reference_variants=refs,
                custom_variants=customs,
                tags=active_tags,
                card_kind=self.current_card_kind,
            )
            self.review_box.set_ai_evaluation(res["feedback"], res["suggestions"])
        except Exception as ex:
            self.review_box.set_ai_error(str(ex))
        self._page.update()

    # --- 3-шаговый чат-спарринг ---

    async def _handle_start_sparring(self):
        if not self.last_user_answer or not self.engine.current_prompt:
            return

        if self.engine.mode == "sit_to_phr":
            self.sparring_situation = self.engine.current_prompt
            first_user_phrase = self.last_user_answer
        else:
            self.sparring_situation = self.last_user_answer
            first_user_phrase = self.engine.current_prompt

        self.sparring_persona = self.ai.pick_random_persona()
        self.sparring_history = [("user", first_user_phrase)]

        p_name, p_desc = self.sparring_persona
        self.review_box.render_sparring_state(
            persona_name=p_name,
            history=self.sparring_history,
            user_turn=2,
            is_loading=True,
            loading_text=f"⏳ {p_name} обдумывает ответ...",
        )
        self._page.update()

        try:
            bot_reply = await self.ai.continue_sparring(
                situation=self.sparring_situation,
                persona_name=p_name,
                persona_desc=p_desc,
                history=self.sparring_history,
                is_final_turn=False,
            )
            self.sparring_history.append(("bot", bot_reply))
            self.review_box.sparring_input.value = ""
            self.review_box.render_sparring_state(
                persona_name=p_name,
                history=self.sparring_history,
                user_turn=2,
                is_loading=False,
            )
            self._page.update()
            try:
                await asyncio.sleep(0.05)
                await self.review_box.sparring_input.focus()
            except Exception:
                pass
        except Exception as ex:
            self.review_box.render_sparring_state(
                persona_name=p_name,
                history=self.sparring_history,
                user_turn=2,
                is_loading=False,
                error_text=str(ex),
            )
            self._page.update()

    async def _handle_sparring_send(self, user_text: str):
        p_name, p_desc = self.sparring_persona
        user_turns_done = sum(1 for r, _ in self.sparring_history if r == "user")

        if len(user_text) < 2:
            self.review_box.render_sparring_state(
                persona_name=p_name,
                history=self.sparring_history,
                user_turn=user_turns_done + 1,
                error_text="Сначала надиктуй или напиши свою реплику!",
            )
            self._page.update()
            return

        self.sparring_history.append(("user", user_text))
        next_turn_number = user_turns_done + 2
        is_third_user_turn = (user_turns_done + 1 >= 3)

        self.review_box.sparring_input.value = ""
        self.review_box.render_sparring_state(
            persona_name=p_name,
            history=self.sparring_history,
            user_turn=next_turn_number,
            is_loading=True,
            loading_text=(
                "⏳ Собеседник отвечает и ИИ подводит итог спарринга..."
                if is_third_user_turn
                else f"⏳ {p_name} отвечает..."
            ),
        )
        self._page.update()

        try:
            bot_reply = await self.ai.continue_sparring(
                situation=self.sparring_situation,
                persona_name=p_name,
                persona_desc=p_desc,
                history=self.sparring_history,
                is_final_turn=is_third_user_turn,
            )
            self.sparring_history.append(("bot", bot_reply))

            if is_third_user_turn:
                await self._complete_sparring_with_verdict()
            else:
                self.review_box.render_sparring_state(
                    persona_name=p_name,
                    history=self.sparring_history,
                    user_turn=next_turn_number,
                    is_loading=False,
                )
                self._page.update()
                try:
                    await asyncio.sleep(0.05)
                    await self.review_box.sparring_input.focus()
                except Exception:
                    pass
        except Exception as ex:
            if self.sparring_history and self.sparring_history[-1] == ("user", user_text):
                self.sparring_history.pop()
            self.review_box.sparring_input.value = user_text
            self.review_box.render_sparring_state(
                persona_name=p_name,
                history=self.sparring_history,
                user_turn=user_turns_done + 1,
                is_loading=False,
                error_text=str(ex),
            )
            self._page.update()

    async def _handle_sparring_finish(self):
        if len(self.sparring_history) < 2:
            return
        p_name, _ = self.sparring_persona
        self.review_box.render_sparring_state(
            persona_name=p_name,
            history=self.sparring_history,
            user_turn=3,
            is_loading=True,
            loading_text="⏳ ИИ разбирает весь диалог...",
        )
        self._page.update()
        try:
            await self._complete_sparring_with_verdict()
        except Exception as ex:
            self.review_box.render_sparring_state(
                persona_name=p_name,
                history=self.sparring_history,
                user_turn=3,
                is_loading=False,
                error_text=str(ex),
            )
            self._page.update()

    async def _complete_sparring_with_verdict(self):
        p_name, _ = self.sparring_persona
        res = await self.ai.evaluate_sparring(
            situation=self.sparring_situation,
            persona_name=p_name,
            history=self.sparring_history,
        )

        bonus = 10
        self.engine.score += bonus
        act = await self.repo.get_activity_stats()
        best = max(act["best_score"], self.engine.score)
        if self.engine.score > act["best_score"]:
            await self.repo.prefs.set("stat_best_score", str(self.engine.score))
        self.score_text.value = f"Очки: {self.engine.score} (🏆{best})"

        self.review_box.render_sparring_state(
            persona_name=p_name,
            history=self.sparring_history,
            user_turn=3,
            is_loading=False,
            is_finished=True,
        )
        self.review_box.set_sparring_verdict(
            verdict=res["verdict"],
            bonus_points=bonus,
            new_situation=res["new_situation"],
            best_phrase=res["best_phrase"],
        )
        self._page.update()

    async def _save_sparring_card_to_db(self, new_sit: str, best_phr: str) -> bool:
        active_tag = "" if self.engine.selected_tag == "all" else self.engine.selected_tag
        added = await self.repo.add_link(new_sit, best_phr, tags=active_tag, is_ai=True, kind="link")
        if added:
            await self.on_db_updated()
        return added

    async def _save_ai_suggestion_to_db(self, suggestion_text: str) -> bool:
        prompt = self.engine.current_prompt
        active_tag = "" if self.engine.selected_tag == "all" else self.engine.selected_tag
        if not suggestion_text or not prompt:
            return False

        save_kind = "qa" if self.current_card_kind == "qa" else "link"

        if self.engine.mode == "sit_to_phr":
            added = await self.repo.add_link(prompt, suggestion_text, tags=active_tag, is_ai=True, kind=save_kind)
        else:
            added = await self.repo.add_link(suggestion_text, prompt, tags=active_tag, is_ai=True, kind=save_kind)

        if added:
            await self.on_db_updated()
        return added

    async def _save_answer_to_db(self):
        ans = self.last_user_answer
        prompt = self.engine.current_prompt
        active_tag = "" if self.engine.selected_tag == "all" else self.engine.selected_tag

        if len(ans) < 2 or not prompt:
            self.review_box.set_warning("⚠️ Сначала надиктуй или впиши текст!")
            self._page.update()
            return

        save_kind = "qa" if self.current_card_kind == "qa" else "link"

        if self.engine.mode == "sit_to_phr":
            added = await self.repo.add_link(prompt, ans, tags=active_tag, kind=save_kind)
        else:
            added = await self.repo.add_link(ans, prompt, tags=active_tag, kind=save_kind)

        if added:
            await self.on_db_updated()
            self.review_box.set_saved_state()
        else:
            self.review_box.set_warning("ℹ️ Такая карточка уже есть в твоей базе!")
            self.review_box.save_btn.disabled = True

        self._page.update()

    async def _mark_hard(self, e):
        if self.is_rating_locked or not self.engine.current_prompt:
            return
        self.is_rating_locked = True
        await self.repo.adjust_weight(self.engine.mode, self.engine.current_prompt, +3)
        await self.on_db_updated()
        await self.start_round()

    async def _mark_easy(self, e):
        if self.is_rating_locked or not self.engine.current_prompt:
            return
        self.is_rating_locked = True
        await self.repo.adjust_weight(self.engine.mode, self.engine.current_prompt, -2)
        await self.on_db_updated()
        await self.start_round()

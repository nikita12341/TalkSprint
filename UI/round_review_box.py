import flet as ft
from UI import theme

class RoundReviewBox(ft.Container):
    def __init__(
        self,
        on_save_answer,
        on_mark_hard,
        on_mark_easy,
        on_ai_evaluate=None,
        on_start_sparring=None,
        on_sparring_send=None,
        on_sparring_finish=None,
        on_save_ai_suggestion=None,
        on_save_sparring_card=None,
    ):
        super().__init__(
            visible=False,
            padding=12,
            bgcolor=theme.CARD_BG,
            border_radius=12,
        )
        self.on_save_answer = on_save_answer
        self.on_ai_evaluate = on_ai_evaluate
        self.on_start_sparring = on_start_sparring
        self.on_sparring_send = on_sparring_send
        self.on_sparring_finish = on_sparring_finish
        self.on_save_ai_suggestion = on_save_ai_suggestion
        self.on_save_sparring_card = on_save_sparring_card

        self._sparring_card_pair: tuple[str, str] | None = None

        self.status_text = ft.Text("", size=14, weight=ft.FontWeight.BOLD)
        self.variants_list = ft.Column(spacing=4)

        self.save_btn = ft.FilledButton(
            content="➕ Сохранить свой ответ в базу",
            on_click=self._handle_save_click,
            expand=True,
        )

        # Кнопки ИИ
        self.ai_eval_btn = ft.OutlinedButton(
            content="🤖 Оценить ответ",
            on_click=self._handle_ai_eval,
            expand=True,
        )
        self.ai_sparring_btn = ft.OutlinedButton(
            content="🎭 Спарринг (3 шага)",
            on_click=self._handle_start_sparring,
            expand=True,
        )

        # Блок оценки ответа (советы)
        self.ai_feedback_text = ft.Text("", size=13, color=ft.Colors.GREY_200)
        self.ai_suggestions_col = ft.Column(spacing=6, visible=False)

        self.ai_eval_box = ft.Container(
            visible=False,
            padding=10,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border_radius=10,
            border=ft.Border.all(1, theme.ACCENT_BLUE),
            content=ft.Column([
                self.ai_feedback_text,
                self.ai_suggestions_col,
            ], spacing=8),
        )

        # --- Блок 3-шагового чат-спарринга ---
        self.persona_badge = ft.Text("", size=12, weight=ft.FontWeight.BOLD, color=theme.ACCENT_AMBER)
        self.step_counter_text = ft.Text("", size=12, color=ft.Colors.GREY_400)
        self.chat_messages_col = ft.Column(spacing=6)

        self.sparring_input = ft.TextField(
            label="Надиктуй продолжение диалога через 🎤...",
            prefix_icon=ft.Icons.MIC,
            multiline=True,
            min_lines=1,
            max_lines=3,
            content_padding=10,
        )
        self.sparring_send_btn = ft.FilledButton(
            content="💬 Ответить",
            on_click=self._handle_sparring_send,
            expand=True,
        )
        self.sparring_finish_btn = ft.OutlinedButton(
            content="🏁 Разобрать",
            on_click=self._handle_sparring_finish,
        )
        self.sparring_controls_row = ft.Column(
            spacing=6,
            controls=[
                self.sparring_input,
                ft.Row([self.sparring_send_btn, self.sparring_finish_btn], spacing=8),
            ],
        )

        self.sparring_verdict_text = ft.Text("", size=13, color=ft.Colors.GREY_200, visible=False)
        self.sparring_new_card_text = ft.Text("", size=12, color=theme.ACCENT_CYAN, visible=False)
        self.save_sparring_card_btn = ft.FilledTonalButton(
            content="➕ Сохранить связку из диалога в базу",
            on_click=self._handle_save_sparring_card,
            visible=False,
        )

        self.sparring_box = ft.Container(
            visible=False,
            padding=10,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border_radius=10,
            border=ft.Border.all(1, theme.ACCENT_CYAN),
            content=ft.Column([
                ft.Row([self.persona_badge, self.step_counter_text], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Divider(height=4),
                self.chat_messages_col,
                self.sparring_controls_row,
                self.sparring_verdict_text,
                self.sparring_new_card_text,
                self.save_sparring_card_btn,
            ], spacing=8),
        )

        self.hard_btn = ft.OutlinedButton(
            content="😅 Сложно",
            on_click=on_mark_hard,
            expand=True,
        )
        self.easy_btn = ft.OutlinedButton(
            content="😎 Легко",
            on_click=on_mark_easy,
            expand=True,
        )

        self.content = ft.Column([
            self.status_text,
            ft.Text("Варианты из твоей базы:", size=12, color=ft.Colors.GREY_400),
            self.variants_list,
            ft.Divider(height=6),
            ft.Row([self.save_btn]),
            ft.Row([self.ai_eval_btn, self.ai_sparring_btn], spacing=8),
            self.ai_eval_box,
            self.sparring_box,
            ft.Text("Оцени сложность (следующий раунд):", size=12, color=ft.Colors.GREY_400),
            ft.Row([self.hard_btn, self.easy_btn], spacing=8),
        ], spacing=8)

    async def _handle_save_click(self, e):
        await self.on_save_answer()

    async def _handle_ai_eval(self, e):
        if self.on_ai_evaluate:
            await self.on_ai_evaluate()

    async def _handle_start_sparring(self, e):
        if self.on_start_sparring:
            await self.on_start_sparring()

    async def _handle_sparring_send(self, e):
        if self.on_sparring_send:
            await self.on_sparring_send((self.sparring_input.value or "").strip())

    async def _handle_sparring_finish(self, e):
        if self.on_sparring_finish:
            await self.on_sparring_finish()

    async def _handle_save_sparring_card(self, e):
        if self.on_save_sparring_card and self._sparring_card_pair:
            sit, phr = self._sparring_card_pair
            ok = await self.on_save_sparring_card(sit, phr)
            if ok:
                self.save_sparring_card_btn.content = "✅ Связка сохранена в базу!"
                self.save_sparring_card_btn.disabled = True
            else:
                self.save_sparring_card_btn.content = "ℹ️ Такая связка уже есть в базе"
                self.save_sparring_card_btn.disabled = True
            self.save_sparring_card_btn.update()

    def show_review(
        self,
        status_msg: str,
        status_color: str,
        variants: list[str],
        can_save_text: bool,
        ai_enabled: bool = False,
    ):
        self.status_text.value = status_msg
        self.status_text.color = status_color

        self.variants_list.controls.clear()
        for v in variants:
            self.variants_list.controls.append(
                ft.Text(f"• {v}", size=14, color=theme.ACCENT_CYAN)
            )

        self.save_btn.disabled = not can_save_text

        # Сброс блоков ИИ
        self.ai_eval_box.visible = False
        self.ai_suggestions_col.controls.clear()
        self.ai_suggestions_col.visible = False

        self.sparring_box.visible = False
        self.chat_messages_col.controls.clear()
        self.sparring_input.value = ""
        self.sparring_input.disabled = False
        self.sparring_controls_row.visible = True
        self.sparring_verdict_text.visible = False
        self.sparring_new_card_text.visible = False
        self.save_sparring_card_btn.visible = False
        self.save_sparring_card_btn.disabled = False
        self.save_sparring_card_btn.content = "➕ Сохранить связку из диалога в базу"
        self._sparring_card_pair = None

        can_use_ai = ai_enabled and can_save_text
        self.ai_eval_btn.disabled = not can_use_ai
        self.ai_sparring_btn.disabled = not can_use_ai

        self.visible = True

    # --- Методы блока оценки ---

    def set_ai_loading(self, label: str = "⏳ Gemini анализирует ответ..."):
        self.ai_eval_btn.disabled = True
        self.ai_sparring_btn.disabled = True
        self.ai_feedback_text.value = label
        self.ai_feedback_text.color = theme.ACCENT_AMBER
        self.ai_suggestions_col.visible = False
        self.ai_eval_box.visible = True

    def set_ai_evaluation(self, feedback: str, suggestions: list[str]):
        self.ai_eval_btn.disabled = False
        self.ai_sparring_btn.disabled = False
        self.ai_feedback_text.value = f"🤖 {feedback}"
        self.ai_feedback_text.color = ft.Colors.GREY_200

        self.ai_suggestions_col.controls.clear()
        if suggestions:
            self.ai_suggestions_col.controls.append(
                ft.Text("✨ Варианты-советы (нажми ➕ чтобы сохранить):", size=12, color=theme.ACCENT_AMBER)
            )
            for idx, sug in enumerate(suggestions, start=1):
                save_icon_btn = ft.IconButton(
                    icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                    icon_color=theme.ACCENT_GREEN,
                    icon_size=20,
                    tooltip="Сохранить этот вариант в базу",
                )

                async def on_save_one(e, text=sug, btn=save_icon_btn):
                    if self.on_save_ai_suggestion:
                        ok = await self.on_save_ai_suggestion(text)
                        if ok:
                            btn.icon = ft.Icons.CHECK_CIRCLE
                            btn.disabled = True
                        else:
                            btn.tooltip = "Уже есть в базе"
                            btn.disabled = True
                        btn.update()

                save_icon_btn.on_click = on_save_one
                self.ai_suggestions_col.controls.append(
                    ft.Row([
                        ft.Text(f"{idx}. «{sug}»", size=13, color=theme.ACCENT_CYAN, expand=True),
                        save_icon_btn,
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, spacing=4)
                )
            self.ai_suggestions_col.visible = True

        self.ai_eval_box.visible = True

    def set_ai_error(self, err_msg: str):
        self.ai_eval_btn.disabled = False
        self.ai_sparring_btn.disabled = False
        self.ai_feedback_text.value = f"⚠️ {err_msg}"
        self.ai_feedback_text.color = theme.ACCENT_RED
        self.ai_suggestions_col.visible = False
        self.ai_eval_box.visible = True

    # --- Методы чат-спарринга ---

    def _build_chat_bubble(self, role: str, text: str) -> ft.Row:
        is_user = (role == "user")
        bubble = ft.Container(
            padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            border_radius=10,
            bgcolor=ft.Colors.BLUE_900 if is_user else theme.CARD_BG,
            content=ft.Column([
                ft.Text(
                    "Вы" if is_user else "Собеседник",
                    size=10,
                    weight=ft.FontWeight.BOLD,
                    color=theme.ACCENT_CYAN if is_user else theme.ACCENT_AMBER,
                ),
                ft.Text(text, size=13, color=ft.Colors.WHITE),
            ], spacing=2),
        )
        if is_user:
            return ft.Row([ft.Container(width=24), ft.Container(content=bubble, expand=True)])
        return ft.Row([ft.Container(content=bubble, expand=True), ft.Container(width=24)])

    def render_sparring_state(
            self,
            persona_name: str,
            history: list[tuple[str, str]],
            user_turn: int,
            max_turns: int = 3,
            is_loading: bool = False,
            loading_text: str = "⏳ Собеседник печатает...",
            error_text: str = "",
            is_finished: bool = False,
    ):
        self.ai_eval_btn.disabled = is_loading
        self.ai_sparring_btn.disabled = is_loading

        self.persona_badge.value = f"Характер: {persona_name}"
        self.step_counter_text.value = (
            "Диалог завершён" if is_finished else f"Ход {min(user_turn, max_turns)} из {max_turns}"
        )

        self.chat_messages_col.controls.clear()
        for role, msg in history:
            self.chat_messages_col.controls.append(self._build_chat_bubble(role, msg))

        if is_loading:
            self.chat_messages_col.controls.append(
                ft.Text(loading_text, size=12, color=theme.ACCENT_AMBER)
            )
        elif error_text:
            self.chat_messages_col.controls.append(
                ft.Text(f"⚠️ {error_text}", size=12, color=theme.ACCENT_RED)
            )

        if not is_finished:
            self.sparring_verdict_text.visible = False
            self.sparring_new_card_text.visible = False
            self.save_sparring_card_btn.visible = False
            self.save_sparring_card_btn.disabled = False
            self.save_sparring_card_btn.content = "➕ Сохранить связку из диалога в базу"
            self._sparring_card_pair = None

        self.sparring_controls_row.visible = not is_finished
        self.sparring_input.disabled = is_loading
        self.sparring_send_btn.disabled = is_loading
        self.sparring_finish_btn.disabled = is_loading or (len(history) < 2)

        self.sparring_box.visible = True

    def set_sparring_verdict(
        self,
        verdict: str,
        bonus_points: int,
        new_situation: str = "",
        best_phrase: str = "",
    ):
        self.ai_eval_btn.disabled = False
        self.ai_sparring_btn.disabled = False
        self.sparring_controls_row.visible = False

        self.sparring_verdict_text.value = f"🏆 Спарринг пройден (+{bonus_points} очков)!\n🤖 {verdict}"
        self.sparring_verdict_text.color = theme.ACCENT_GREEN
        self.sparring_verdict_text.visible = True

        if new_situation and best_phrase:
            self._sparring_card_pair = (new_situation, best_phrase)
            self.sparring_new_card_text.value = (
                f"💡 Новая связка из диалога:\n📍 {new_situation}\n💬 «{best_phrase}»"
            )
            self.sparring_new_card_text.visible = True
            self.save_sparring_card_btn.visible = True
            self.save_sparring_card_btn.disabled = False
        else:
            self._sparring_card_pair = None
            self.sparring_new_card_text.visible = False
            self.save_sparring_card_btn.visible = False

    def set_saved_state(self):
        self.status_text.value = "✅ Добавлено в твою базу!"
        self.status_text.color = theme.ACCENT_GREEN
        self.save_btn.disabled = True

    def set_warning(self, msg: str):
        self.status_text.value = msg
        self.status_text.color = theme.ACCENT_AMBER

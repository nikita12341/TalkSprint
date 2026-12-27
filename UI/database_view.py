import asyncio
import flet as ft
from Storage.repository import LinkRepository
from core.ai_service import GeminiService
from models.link_model import SituationPhraseLink
from UI import theme
from UI.edit_dialog import build_edit_link_dialog, build_rename_situation_dialog
from UI.tag_picker_dialog import build_tag_picker_dialog


class DatabaseView(ft.Column):
    PAGE_SIZE = 40

    def __init__(self, page: ft.Page, repo: LinkRepository, ai_service: GeminiService, on_db_updated=None):
        super().__init__(visible=False, spacing=8, expand=True)
        self._page = page
        self.repo = repo
        self.ai = ai_service
        self.on_db_updated = on_db_updated

        self.search_query = ""
        self.kind_filter = "all"     # "all", "link", "qa", "quote"
        self.status_filter = "all"   # "all", "hard", "mid", "easy"
        self.special_filter = "all"  # "all", "new", "ref", "ai"
        self.tag_filter = "all"      # "all" или конкретный тег
        self.visible_cards_limit = self.PAGE_SIZE
        self.add_kind = "link"

        self.search_input = ft.TextField(
            hint_text="Поиск...",
            prefix_icon=ft.Icons.SEARCH,
            on_change=self._on_search_change,
            expand=True,
            dense=True,
            suffix=ft.IconButton(
                icon=ft.Icons.CLEAR,
                icon_size=16,
                tooltip="Очистить поиск",
                on_click=self._clear_search,
            ),
        )

        self.ai_gen_btn = ft.IconButton(
            icon=ft.Icons.AUTO_AWESOME,
            icon_color=theme.ACCENT_CYAN,
            tooltip="Сгенерировать карточки через Gemini ИИ",
            on_click=self._open_ai_generate_dialog,
        )

        self.toggle_form_btn = ft.FilledTonalButton(
            content="➕",
            tooltip="Добавить вручную",
            on_click=self._toggle_add_form,
        )

        # 1. Фильтр по типу карточки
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

        # 2. Фильтр по статусу освоения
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

        # 3. Комбинируемая строка: быстрые метки (Новые/Эталоны/ИИ) + выбор #Тега
        self.tag_filter_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO, visible=False)

        # Форма добавления карточки
        self.kind_tabs = ft.SegmentedButton(
            selected={"link"},
            allow_multiple_selection=False,
            on_change=self._on_add_kind_change,
            expand=True,
            segments=[
                ft.Segment(value="link", label=ft.Text("📍 Связка", size=11)),
                ft.Segment(value="qa", label=ft.Text("❓ Вопрос–Ответ", size=11)),
                ft.Segment(value="quote", label=ft.Text("📜 Цитата", size=11)),
            ],
        )

        self.sit_input = ft.TextField(
            label="Обстоятельства (ситуация)",
            multiline=True,
            min_lines=1,
            max_lines=3,
        )
        self.phr_input = ft.TextField(
            label="Фраза / ответ",
            multiline=True,
            min_lines=1,
            max_lines=3,
        )
        self.tag_input = ft.TextField(
            label="Теги через запятую (необязательно)",
            hint_text="Начни вводить для подсказки похожих тегов...",
            prefix_icon=ft.Icons.TAG,
            dense=True,
            on_change=self._on_tag_input_change,
        )
        self.ref_checkbox = ft.Checkbox(
            label="⭐ Эталонный вариант (образец подачи)",
            value=False,
            active_color=theme.ACCENT_AMBER,
        )
        self.save_card_btn = ft.FilledButton(
            content="Сохранить связь",
            on_click=self._add_link,
            expand=True,
        )
        self.quick_tags_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO)

        self.add_form_container = ft.Container(
            visible=False,
            padding=12,
            bgcolor=theme.CARD_BG,
            border_radius=12,
            content=ft.Column([
                ft.Row([self.kind_tabs]),
                self.sit_input,
                self.phr_input,
                self.tag_input,
                self.quick_tags_row,
                self.ref_checkbox,
                ft.Row([
                    self.save_card_btn,
                    ft.OutlinedButton(content="Скрыть", on_click=self._toggle_add_form),
                ]),
            ], spacing=8),
        )

        self.results_count_text = ft.Text("", size=12, color=ft.Colors.GREY_400)
        self.db_list_view = ft.Column(spacing=12, scroll=ft.ScrollMode.AUTO, expand=True)

        self.controls = [
            ft.Row([self.search_input, self.ai_gen_btn, self.toggle_form_btn], spacing=4),
            ft.Row([self.kind_filter_tabs]),
            ft.Row([self.filter_tabs]),
            self.tag_filter_row,
            self.add_form_container,
            self.results_count_text,
            self.db_list_view,
        ]

    def _apply_add_kind_ui(self, kind_val: str):
        self.add_kind = kind_val
        self.kind_tabs.selected = {kind_val}
        if kind_val == "qa":
            self.sit_input.visible = True
            self.sit_input.label = "Вопрос"
            self.phr_input.label = "Ответ на вопрос"
            self.save_card_btn.content = "Сохранить вопрос–ответ"
        elif kind_val == "quote":
            self.sit_input.visible = False
            self.sit_input.value = ""
            self.phr_input.label = "Цитата или мысль (без ситуации)"
            self.save_card_btn.content = "Сохранить цитату"
        else:
            self.sit_input.visible = True
            self.sit_input.label = "Обстоятельства (ситуация)"
            self.phr_input.label = "Фраза / ответ"
            self.save_card_btn.content = "Сохранить связь"

    def _on_add_kind_change(self, e):
        val = list(e.control.selected)[0]
        self._apply_add_kind_ui(val)
        self._page.update()

    def _show_snack(self, message: str, action_label: str | None = None, on_action=None):
        snack = ft.SnackBar(
            content=ft.Text(message),
            action=action_label,
            on_action=on_action,
            show_close_icon=True,
            duration=3500,
        )
        self._page.show_dialog(snack)

        async def auto_hide():
            await asyncio.sleep(3.5)
            try:
                self._page.pop_dialog()
                self._page.update()
            except Exception:
                pass

        self._page.run_task(auto_hide)

    def _reset_filters_to_show_new(self):
        self.search_input.value = ""
        self.search_query = ""
        self.kind_filter = "all"
        self.kind_filter_tabs.selected = {"all"}
        self.status_filter = "all"
        self.filter_tabs.selected = {"all"}
        self.special_filter = "all"
        self.tag_filter = "all"
        self.visible_cards_limit = self.PAGE_SIZE

    def _open_ai_generate_dialog(self, e):
        if not self.ai.is_configured:
            self._show_snack("⚠️ Сначала укажи бесплатный ключ Gemini API во вкладке «Настройки»!")
            return

        gen_kind_tabs = ft.SegmentedButton(
            selected={"link"},
            allow_multiple_selection=False,
            expand=True,
            segments=[
                ft.Segment(value="link", label=ft.Text("📍 Связки", size=11)),
                ft.Segment(value="qa", label=ft.Text("❓ Вопросы", size=11)),
                ft.Segment(value="quote", label=ft.Text("📜 Цитаты", size=11)),
            ],
        )

        topic_field = ft.TextField(
            label="Тема, книга или автор",
            hint_text="Например: Мягкий отказ на работе, собеседование, Сенека",
            multiline=True,
            min_lines=1,
            max_lines=3,
        )
        status_label = ft.Text("", size=12, color=theme.ACCENT_AMBER, visible=False)
        gen_btn = ft.FilledButton(content="✨ Сгенерировать 5 карточек")
        cancel_btn = ft.TextButton(content="Отмена")

        async def handle_generate(ev):
            topic = (topic_field.value or "").strip()
            selected_kind = list(gen_kind_tabs.selected)[0]
            if len(topic) < 2:
                status_label.value = "⚠️ Введи тему, вопрос или автора!"
                status_label.color = theme.ACCENT_RED
                status_label.visible = True
                self._page.update()
                return

            gen_btn.disabled = True
            cancel_btn.disabled = True
            status_label.value = "⏳ Gemini генерирует 5 карточек..."
            status_label.color = theme.ACCENT_AMBER
            status_label.visible = True
            self._page.update()

            try:
                cards = await self.ai.generate_cards(topic, count=5, card_kind=selected_kind)
                added = 0
                for c in reversed(cards):
                    s = str(c.get("situation", "")).strip()
                    p = str(c.get("phrase", "")).strip()
                    t = c.get("tags", [])
                    if selected_kind == "quote":
                        if p and await self.repo.add_link("", p, tags=t, is_ai=True, is_reference=False, kind="quote"):
                            added += 1
                    else:
                        if s and p and await self.repo.add_link(s, p, tags=t, is_ai=True, is_reference=False, kind=selected_kind):
                            added += 1

                self._page.pop_dialog()
                self._reset_filters_to_show_new()
                if self.on_db_updated:
                    await self.on_db_updated()
                else:
                    self.render(reset_limit=True)
                self._show_snack(f"🤖 ИИ добавил {added} новых карточек наверх списка!")
            except Exception as ex:
                gen_btn.disabled = False
                cancel_btn.disabled = False
                status_label.value = f"⚠️ {ex}"
                status_label.color = theme.ACCENT_RED
                self._page.update()

        def handle_cancel(ev):
            self._page.pop_dialog()

        gen_btn.on_click = handle_generate
        cancel_btn.on_click = handle_cancel

        dlg = ft.AlertDialog(
            title=ft.Text("✨ Генератор карточек Gemini", size=18, weight=ft.FontWeight.BOLD),
            content=ft.Column([
                ft.Text(
                    "Выбери формат и напиши тему — ИИ создаст 5 карточек и добавит их наверх списка.",
                    size=12,
                    color=ft.Colors.GREY_400,
                ),
                ft.Row([gen_kind_tabs]),
                topic_field,
                status_label,
            ], tight=True, spacing=8),
            actions=[cancel_btn, gen_btn],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dlg)

    def _open_db_tag_picker(self):
        def on_picked(tag_val: str):
            self.tag_filter = tag_val
            self.render(reset_limit=True)

        dlg = build_tag_picker_dialog(
            self._page,
            tags=self.repo.get_all_tags(),
            selected_tag=self.tag_filter,
            on_select_callback=on_picked,
            include_all_option=True,
        )
        self._page.show_dialog(dlg)

    def _rebuild_tag_chips(self):
        tags = self.repo.get_all_tags()
        all_items = self.repo.get_all()
        has_ai_cards = any(item.is_ai for item in all_items)
        has_ref_cards = any(item.is_reference for item in all_items)
        has_new_cards = any(item.practiced_count == 0 for item in all_items)

        if self.tag_filter != "all" and self.tag_filter not in tags:
            self.tag_filter = "all"
        if self.special_filter == "ai" and not has_ai_cards:
            self.special_filter = "all"
        if self.special_filter == "ref" and not has_ref_cards:
            self.special_filter = "all"
        if self.special_filter == "new" and not has_new_cards:
            self.special_filter = "all"

        self.tag_filter_row.controls.clear()

        if not (tags or has_ai_cards or has_ref_cards or has_new_cards):
            self.tag_filter_row.visible = False
        else:
            self.tag_filter_row.visible = True

            if tags:
                has_tag = (self.tag_filter != "all")
                tag_btn_label = f"🏷️ #{self.tag_filter} ▾" if has_tag else f"🏷️ Теги ({len(tags)}) ▾"
                self.tag_filter_row.controls.append(
                    ft.Chip(
                        label=ft.Text(
                            tag_btn_label,
                            size=11,
                            weight=ft.FontWeight.BOLD if has_tag else ft.FontWeight.NORMAL,
                            color=theme.ACCENT_CYAN if has_tag else None,
                        ),
                        selected=has_tag,
                        show_checkmark=False,
                        on_click=lambda e: self._open_db_tag_picker(),
                    )
                )
                if has_tag:
                    self.tag_filter_row.controls.append(
                        ft.Chip(
                            label=ft.Text("✕ Сбросить тег", size=11),
                            selected=False,
                            show_checkmark=False,
                            on_click=lambda e: self._select_tag_filter("all"),
                        )
                    )

            def make_special_chip(label: str, value: str):
                is_selected = (self.special_filter == value)
                return ft.Chip(
                    label=ft.Text(label, size=11),
                    selected=is_selected,
                    on_select=lambda e, v=value: self._select_special_filter(v),
                )

            if has_new_cards or has_ref_cards or has_ai_cards:
                self.tag_filter_row.controls.append(make_special_chip("Все метки", "all"))
            if has_new_cards:
                self.tag_filter_row.controls.append(make_special_chip("🆕 Новые", "new"))
            if has_ref_cards:
                self.tag_filter_row.controls.append(make_special_chip("⭐ Эталоны", "ref"))
            if has_ai_cards:
                self.tag_filter_row.controls.append(make_special_chip("🤖 От ИИ", "ai"))

        self._rebuild_tag_suggestions()

    def _rebuild_tag_suggestions(self):
        """Живая подсказка похожих тегов по последнему вводимому слову после запятой."""
        from UI.edit_dialog import DEFAULT_HUMOR_TAGS

        self.quick_tags_row.controls.clear()
        all_tags = sorted(set(self.repo.get_all_tags()) | set(DEFAULT_HUMOR_TAGS))

        if not all_tags:
            self.quick_tags_row.visible = False
            return

        raw_val = self.tag_input.value or ""
        parts = raw_val.split(",")
        typing_fragment = parts[-1].strip().lstrip("#").lower()
        already_selected = {t.lower() for t in self.repo.parse_tags(raw_val)}

        if typing_fragment:
            matched = [
                t for t in all_tags
                if typing_fragment in t.lower() and t.lower() not in already_selected
            ]
            matched.sort(key=lambda t: (0 if t.lower().startswith(typing_fragment) else 1, t.lower()))
        else:
            humor_first = [t for t in DEFAULT_HUMOR_TAGS if t.lower() not in already_selected]
            others = [t for t in all_tags if t.lower() not in already_selected and t not in DEFAULT_HUMOR_TAGS]
            matched = humor_first + others

        if not matched:
            self.quick_tags_row.visible = False
            return

        self.quick_tags_row.visible = True
        for t in matched[:20]:
            self.quick_tags_row.controls.append(
                ft.TextButton(
                    content=f"+ #{t}",
                    on_click=lambda e, val=t: self._apply_suggested_tag(val),
                )
            )

    def _on_tag_input_change(self, e):
        self._rebuild_tag_suggestions()
        self._page.update()

    def _apply_suggested_tag(self, tag_val: str):
        """Заменяет недописанный фрагмент после последней запятой выбранным тегом."""
        raw_val = self.tag_input.value or ""
        parts = raw_val.split(",")
        committed = self.repo.parse_tags(",".join(parts[:-1])) if len(parts) > 1 else []
        if tag_val.lower() not in {t.lower() for t in committed}:
            committed.append(tag_val)
        self.tag_input.value = ", ".join(committed) + ", "
        self._rebuild_tag_suggestions()
        self._page.update()

    def _select_tag_filter(self, tag_val: str):
        self.tag_filter = tag_val
        self.render(reset_limit=True)

    def _select_special_filter(self, spec_val: str):
        self.special_filter = spec_val
        self.render(reset_limit=True)

    def _toggle_add_form(self, e=None):
        self.add_form_container.visible = not self.add_form_container.visible
        if self.add_form_container.visible:
            self._apply_add_kind_ui(self.add_kind)
            self._rebuild_tag_suggestions()
        self._page.update()

    def _on_search_change(self, e):
        self.search_query = e.control.value.strip().lower()
        self.render(reset_limit=True)

    def _clear_search(self, e):
        self.search_input.value = ""
        self.search_query = ""
        self.render(reset_limit=True)

    def _on_kind_filter_change(self, e):
        self.kind_filter = list(e.control.selected)[0]
        self.render(reset_limit=True)

    def _on_filter_change(self, e):
        self.status_filter = list(e.control.selected)[0]
        self.render(reset_limit=True)

    def _load_more(self, e):
        self.visible_cards_limit += self.PAGE_SIZE
        self.render(reset_limit=False)

    async def _add_link(self, e):
        s = self.sit_input.value.strip()
        p = self.phr_input.value.strip()
        t = self.tag_input.value.strip()
        is_ref = bool(self.ref_checkbox.value)
        k = self.add_kind

        if k == "quote" and not p:
            self._show_snack("⚠️ Введи текст цитаты!")
            return
        if k != "quote" and (not s or not p):
            self._show_snack("⚠️ Заполни оба поля!")
            return

        added = await self.repo.add_link(s, p, tags=t, is_ai=False, is_reference=is_ref, kind=k)
        if not added:
            self._show_snack("ℹ️ Такая карточка уже есть в базе!")
            return

        self.sit_input.value = ""
        self.phr_input.value = ""
        self.tag_input.value = ""
        self.ref_checkbox.value = False
        self.add_form_container.visible = False
        self._reset_filters_to_show_new()
        self.render(reset_limit=True)
        self._show_snack("✅ Карточка добавлена в начало списка")

    async def _toggle_ref_click(self, item: SituationPhraseLink):
        await self.repo.toggle_reference(item)
        self.render(reset_limit=False)
        msg = "⭐ Помечено как эталонный вариант" if item.is_reference else "Снята отметка эталона"
        self._show_snack(msg)

    async def _delete_link(self, item: SituationPhraseLink):
        removed_idx = await self.repo.remove_link(item)
        if removed_idx is None:
            return
        self.render(reset_limit=False)

        async def undo_delete(e):
            restored = await self.repo.restore_link(item, removed_idx)
            if restored:
                self.render(reset_limit=False)

        self._show_snack(
            message="🗑️ Карточка удалена",
            action_label="Отменить",
            on_action=undo_delete,
        )

    async def _save_edited_link(
        self,
        link: SituationPhraseLink,
        new_sit: str,
        new_phr: str,
        new_tag: str = "",
        is_ref: bool = False,
        new_kind: str | None = None,
    ) -> bool:
        updated = await self.repo.update_link(
            link,
            new_sit,
            new_phr,
            new_tag,
            is_reference=is_ref,
            new_kind=new_kind,
        )
        if updated:
            self.render(reset_limit=False)
        return updated

    async def _save_renamed_situation(self, old_sit: str, new_sit: str, kind: str = "link"):
        await self.repo.rename_situation(old_sit, new_sit, kind=kind)
        self.render(reset_limit=False)

    def _open_edit_link(self, link: SituationPhraseLink):
        dlg = build_edit_link_dialog(self._page, link, self._save_edited_link, all_tags=self.repo.get_all_tags())
        self._page.show_dialog(dlg)

    def _open_rename_situation(self, situation: str, kind: str = "link"):
        dlg = build_rename_situation_dialog(
            self._page,
            situation,
            lambda old_s, new_s: self._save_renamed_situation(old_s, new_s, kind=kind),
        )
        self._page.show_dialog(dlg)

    def _quick_fill_situation(self, sit_text: str, kind: str = "link"):
        self._apply_add_kind_ui("qa" if kind == "qa" else "link")
        self.sit_input.value = sit_text
        self.phr_input.value = ""
        self.add_form_container.visible = True
        self._rebuild_tag_suggestions()
        self._page.update()

    def _quick_fill_phrase(self, phr_text: str):
        self._apply_add_kind_ui("link")
        self.phr_input.value = phr_text
        self.sit_input.value = ""
        self.add_form_container.visible = True
        self._rebuild_tag_suggestions()
        self._page.update()

    def _quick_fill_quote(self):
        self._apply_add_kind_ui("quote")
        self.sit_input.value = ""
        self.phr_input.value = ""
        self.add_form_container.visible = True
        self._rebuild_tag_suggestions()
        self._page.update()

    def _build_phrase_card(self, it: SituationPhraseLink) -> ft.Container:
        async def on_del_click(e, obj=it):
            await self._delete_link(obj)

        async def on_star_click(e, obj=it):
            await self._toggle_ref_click(obj)

        badge = theme.get_status_badge(it.weight)
        k = getattr(it, "kind", "link")

        meta_items: list[ft.Control] = [ft.Text(badge, size=12)]

        if it.is_reference:
            meta_items.append(
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=6, vertical=1),
                    bgcolor=ft.Colors.AMBER_900,
                    border_radius=5,
                    content=ft.Text("⭐ Эталон", size=10, weight=ft.FontWeight.BOLD, color=ft.Colors.AMBER_100),
                )
            )

        if it.is_ai:
            meta_items.append(
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=6, vertical=1),
                    bgcolor=ft.Colors.DEEP_PURPLE_900,
                    border_radius=5,
                    content=ft.Text("🤖 ИИ", size=10, weight=ft.FontWeight.BOLD, color=ft.Colors.PURPLE_100),
                )
            )

        for t in it.tags:
            meta_items.append(ft.Text(f"#{t}", size=11, color=theme.ACCENT_CYAN))

        meta_row = ft.Row(
            wrap=True,
            spacing=6,
            run_spacing=2,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=meta_items,
        )

        menu_items = [
            ft.PopupMenuItem(
                icon=ft.Icons.EDIT_OUTLINED,
                content="Редактировать",
                on_click=lambda e, obj=it: self._open_edit_link(obj),
            ),
        ]
        if k != "qa":
            menu_items.append(
                ft.PopupMenuItem(
                    icon=ft.Icons.ADD_LINK,
                    content="Привязать ситуацию" if k == "quote" else "Добавить другую ситуацию",
                    on_click=lambda e, p=it.phrase: self._quick_fill_phrase(p),
                )
            )
        menu_items.append(
            ft.PopupMenuItem(
                icon=ft.Icons.DELETE_OUTLINE,
                content="Удалить",
                on_click=on_del_click,
            )
        )

        actions_row = ft.Row(
            spacing=0,
            tight=True,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.STAR if it.is_reference else ft.Icons.STAR_BORDER,
                    icon_color=theme.ACCENT_AMBER if it.is_reference else ft.Colors.GREY_500,
                    tooltip="Эталонный вариант",
                    icon_size=18,
                    on_click=on_star_click,
                ),
                ft.PopupMenuButton(
                    icon=ft.Icons.MORE_VERT,
                    icon_size=18,
                    icon_color=ft.Colors.GREY_400,
                    tooltip="Действия",
                    items=menu_items,
                ),
            ],
        )

        return ft.Container(
            padding=ft.Padding.only(left=10, right=4, top=8, bottom=10),
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border_radius=8,
            border=ft.Border.all(
                1,
                ft.Colors.with_opacity(0.35, theme.ACCENT_AMBER) if it.is_reference else ft.Colors.TRANSPARENT,
            ),
            content=ft.Column(
                spacing=4,
                controls=[
                    ft.Row(
                        [meta_row, actions_row],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Container(
                        padding=ft.Padding.only(right=8),
                        content=ft.Text(it.phrase, size=14, color=ft.Colors.WHITE),
                    ),
                ],
            ),
        )

    def render(self, reset_limit: bool = False):
        if reset_limit:
            self.visible_cards_limit = self.PAGE_SIZE

        self._rebuild_tag_chips()
        self.db_list_view.controls.clear()
        all_links = self.repo.get_all()

        filtered_links = []
        for item in all_links:
            k = getattr(item, "kind", "link")
            if self.kind_filter != "all" and k != self.kind_filter:
                continue
            if self.status_filter != "all" and theme.get_status_code(item.weight) != self.status_filter:
                continue
            if self.special_filter == "new" and item.practiced_count != 0:
                continue
            if self.special_filter == "ai" and not item.is_ai:
                continue
            if self.special_filter == "ref" and not item.is_reference:
                continue
            if self.tag_filter != "all" and self.tag_filter not in item.tags:
                continue

            if self.search_query:
                in_sit = self.search_query in item.situation.lower()
                in_phr = self.search_query in item.phrase.lower()
                in_tag = any(self.search_query in t.lower() for t in item.tags)
                in_ai = self.search_query in ("ии", "ai") and item.is_ai
                in_ref = self.search_query in ("эталон", "эталоны") and item.is_reference
                in_qa = self.search_query in ("вопрос", "вопросы") and k == "qa"
                in_quote = self.search_query in ("цитата", "цитаты") and k == "quote"
                if not (in_sit or in_phr or in_tag or in_ai or in_ref or in_qa or in_quote):
                    continue
            filtered_links.append(item)

        self.results_count_text.value = f"Найдено карточек: {len(filtered_links)} из {len(all_links)}"

        if not filtered_links:
            self.db_list_view.controls.append(
                ft.Container(
                    padding=20,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Text("Ничего не найдено по вашему запросу.", color=ft.Colors.GREY_400),
                )
            )
            self._page.update()
            return

        # Сначала группируем все отфильтрованные карточки, чтобы группы не разрывались между страницами
        grouped: dict[tuple[str, str], list[SituationPhraseLink]] = {}
        for item in filtered_links:
            k = getattr(item, "kind", "link")
            group_key = ("quote", "") if k == "quote" else (k, item.situation)
            grouped.setdefault(group_key, []).append(item)

        shown_cards = 0
        for (group_kind, sit), items in grouped.items():
            if shown_cards >= self.visible_cards_limit:
                break

            phrase_cards = [self._build_phrase_card(it) for it in items]

            if group_kind == "quote":
                header_row = ft.Row([
                    ft.Text(
                        "📜 Цитаты и мысли (без ситуации)",
                        weight=ft.FontWeight.BOLD,
                        size=15,
                        color=theme.ACCENT_AMBER,
                        expand=True,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                        tooltip="Добавить ещё цитату",
                        icon_color=theme.ACCENT_GREEN,
                        icon_size=20,
                        on_click=lambda e: self._quick_fill_quote(),
                    ),
                ], spacing=0, vertical_alignment=ft.CrossAxisAlignment.CENTER)
            else:
                prefix = "❓" if group_kind == "qa" else "📍"
                header_color = theme.ACCENT_CYAN if group_kind == "qa" else theme.ACCENT_BLUE
                edit_tip = "Изменить текст вопроса" if group_kind == "qa" else "Изменить текст ситуации для всех фраз"
                add_tip = "Добавить ещё вариант ответа" if group_kind == "qa" else "Добавить ещё фразу к этой ситуации"

                header_row = ft.Row([
                    ft.Text(
                        f"{prefix} {sit}",
                        weight=ft.FontWeight.BOLD,
                        size=15,
                        color=header_color,
                        expand=True,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.EDIT_OUTLINED,
                        tooltip=edit_tip,
                        icon_size=18,
                        icon_color=ft.Colors.GREY_400,
                        on_click=lambda e, s=sit, gk=group_kind: self._open_rename_situation(s, kind=gk),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                        tooltip=add_tip,
                        icon_color=theme.ACCENT_GREEN,
                        icon_size=20,
                        on_click=lambda e, s=sit, gk=group_kind: self._quick_fill_situation(s, kind=gk),
                    ),
                ], spacing=0, vertical_alignment=ft.CrossAxisAlignment.CENTER)

            self.db_list_view.controls.append(
                ft.Container(
                    padding=12,
                    bgcolor=theme.CARD_BG,
                    border_radius=12,
                    content=ft.Column([
                        header_row,
                        ft.Column(phrase_cards, spacing=8),
                    ], spacing=8),
                )
            )
            shown_cards += len(items)

        remaining = len(filtered_links) - shown_cards
        if remaining > 0:
            self.db_list_view.controls.append(
                ft.OutlinedButton(
                    content=f"Показать ещё {min(self.PAGE_SIZE, remaining)} (осталось {remaining})",
                    on_click=self._load_more,
                )
            )

        self._page.update()

from uuid import uuid4
from UI.review_dialog import review_dialog
import flet as ft
from Storage.repository import LinkRepository
from core.ai_service import GeminiService
from models.link_model import SituationPhraseLink
from UI import theme
from UI.tag_editor import TagEditor
from UI.edit_dialog import build_edit_link_dialog, build_rename_situation_dialog
from UI.tag_picker_dialog import multi_picker, tag_groups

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
        self.tag_filter = set()
        self.visible_cards_limit = self.PAGE_SIZE
        self.add_kind = "link"
        self.pending_by_id = {}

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
            tooltip="Сгенерировать карточки через ИИ",
            on_click=self._open_ai_generate_dialog,
        )

        self.toggle_form_btn = ft.IconButton(
            icon=ft.Icons.ADD_CIRCLE_OUTLINE, icon_color=theme.ACCENT_GREEN,
            tooltip="Добавить вручную",
            on_click=self._open_blank_card,
        )

        # 1. Фильтр по типу карточки
        self.kind_filter_tabs = ft.SegmentedButton(
            selected={"all"},
            allow_multiple_selection=False, show_selected_icon=False,
            on_change=self._on_kind_filter_change,
            expand=True,
            segments=[
                ft.Segment(value="all", label=ft.Text("Все", size=11)),
                ft.Segment(value="link", label=ft.Text("Связки", size=11)),
                ft.Segment(value="qa", label=ft.Text("Вопросы", size=11)),
                ft.Segment(value="quote", label=ft.Text("Цитаты", size=11)),
            ],
        )

        # 2. Фильтр по статусу освоения
        self.filter_tabs = ft.SegmentedButton(
            selected={"all"},
            allow_multiple_selection=False, show_selected_icon=False,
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
        self.tag_filter_row = ft.Row(spacing=6, wrap=True, run_spacing=2, visible=False)

        self.results_count_text = ft.Text("", size=12, color=ft.Colors.GREY_400)
        self.db_list_view = ft.Column(spacing=12, scroll=ft.ScrollMode.AUTO, expand=True)
        self.controls = [
            ft.Row([self.search_input, self.ai_gen_btn, self.toggle_form_btn], spacing=4),
            ft.Row([self.kind_filter_tabs]),
            ft.Row([self.filter_tabs]),
            self.tag_filter_row,
            self.results_count_text,
            self.db_list_view,
        ]

    def _open_add_dialog(self, kind="link", context="", phrase="", tags=None):
        self.kind_tabs = ft.Dropdown(
            label="Тип карточки", value=kind, expand=True, on_select=self._on_add_kind_change,
            options=[ft.dropdown.Option("link", "📍 Связка"),
                     ft.dropdown.Option("qa", "❓ Вопрос и ответ"),
                     ft.dropdown.Option("quote", "📜 Цитата")],
        )
        self.sit_input = ft.TextField(
            label="Контекст", value=context, on_change=self._context_changed,
            multiline=True,
            min_lines=1,
            max_lines=3,
        )
        self.phr_input = ft.TextField(
            label="Фраза / ответ", value=phrase,
            multiline=True,
            min_lines=1,
            max_lines=3,
        )
        self.tag_input = TagEditor(self._page, self.repo.get_all_tags())
        self.ref_checkbox = ft.Checkbox(label="⭐ Эталон", active_color=theme.ACCENT_AMBER)
        self.form_hint = ft.Text(size=12, color=ft.Colors.GREY_400)
        self.form_error = ft.Text(size=13, color=theme.ACCENT_RED, visible=False)
        self.save_card_btn = ft.FilledButton("Сохранить", icon=ft.Icons.SAVE_OUTLINED, on_click=self._add_link)
        self._apply_add_kind_ui(kind, tags)
        self._page.show_dialog(ft.AlertDialog(
            title=ft.Text("Новая карточка", size=19, weight=ft.FontWeight.BOLD),
            modal=True, scrollable=True, inset_padding=16,
            content=ft.Container(width=440, content=ft.Column([
                ft.Row([self.kind_tabs]), self.form_hint, self.sit_input, self.phr_input,
                self.tag_input, self.ref_checkbox, self.form_error,
            ], tight=True, spacing=14)),
            actions=[ft.TextButton("Отмена", on_click=lambda _: self._page.pop_dialog()), self.save_card_btn],
        ))

    def _apply_add_kind_ui(self, kind, tags=None):
        self.add_kind = kind
        self.sit_input.label, self.phr_input.label = {
            "qa": ("Вопрос", "Ответ"),
            "link": ("Контекст", "Фраза или ответ"),
            "quote": ("Контекст для связки", "Цитата или мысль"),
        }[kind]
        self.form_hint.value = ("Без контекста — цитата, с контекстом — связка." if kind == "quote"
                                else "Можно заполнить одно поле и сохранить черновик.")
        explicit = tags is not None
        if tags is None:
            if kind == "quote":
                tags = self.repo.links[0].tags if self.repo.links else []
            else:
                tags = self.repo.card_tags(kind, self.sit_input.value)
        self.tag_input.value = tags
        self._inherited_tags = None if explicit else self.tag_input.value
        self.form_error.visible = False

    def _context_changed(self, e):
        if self.add_kind != "quote" and self.tag_input.value == self._inherited_tags:
            self.tag_input.value = self.repo.card_tags(self.add_kind, self.sit_input.value)
            self._inherited_tags = self.tag_input.value
            self._page.update()

    def _on_add_kind_change(self, e):
        explicit = self.tag_input.value if self.tag_input.value != self._inherited_tags else None
        self._apply_add_kind_ui(e.control.value, explicit)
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

    def _reset_filters_to_show_new(self):
        self.search_input.value = ""
        self.search_query = ""
        self.kind_filter = "all"
        self.kind_filter_tabs.selected = {"all"}
        self.status_filter = "all"
        self.filter_tabs.selected = {"all"}
        self.special_filter = "all"
        self.tag_filter = set()
        self.visible_cards_limit = self.PAGE_SIZE

    def _open_ai_generate_dialog(self, e):
        if not self.ai.is_configured:
            self._show_snack("⚠️ Сначала укажи API-ключ во вкладке «Настройки»!")
            return

        gen_kind_tabs = ft.SegmentedButton(
            selected={"link"},
            allow_multiple_selection=False, show_selected_icon=False,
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
            if gen_btn.disabled:
                return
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
            status_label.value = "⏳ ИИ генерирует 5 карточек..."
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
            modal=True, scrollable=True,
            title=ft.Text("✨ Генератор карточек ИИ", size=18, weight=ft.FontWeight.BOLD),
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

    def _open_card_ai_variants_dialog(
        self,
        situation: str,
        kind: str = "link",
        phrase: str = "",
        inherited_tags: list[str] | None = None,
    ):
        tags = inherited_tags if kind == "quote" else self.repo.card_tags(kind, situation)
        review = dict(id=uuid4().hex, prompt_text=phrase if kind == "quote" else situation,
                      card_kind=kind, mode="phr_to_sit" if kind == "quote" else "sit_to_phr",
                      user_answer="" if kind == "quote" else phrase, tags=tags or [])
        review_dialog(self, review, card=True)

    def _open_db_tag_picker(self):
        self._page.show_dialog(multi_picker(self._page, self.repo, self.tag_filter, self._select_tag_filter))

    def _rebuild_tag_chips(self):
        tags = self.repo.get_all_tags()
        all_items = self.repo.get_all()
        has_ai_cards = any(item.is_ai for item in all_items)
        has_ref_cards = any(item.is_reference for item in all_items)
        has_new_cards = any(not item.is_draft and item.practiced_count == 0 for item in all_items)

        self.tag_filter.intersection_update(t.casefold() for t in tags)
        has_drafts = any(x.is_draft for x in all_items)
        if (self.special_filter == "draft" and not has_drafts) or (self.special_filter == "pending" and not self.repo.pending):
            self.special_filter = "all"
        if self.special_filter == "ai" and not has_ai_cards:
            self.special_filter = "all"
        if self.special_filter == "ref" and not has_ref_cards:
            self.special_filter = "all"
        if self.special_filter == "new" and not has_new_cards:
            self.special_filter = "all"

        self.tag_filter_row.controls.clear()

        if not (tags or all_items or self.repo.pending):
            self.tag_filter_row.visible = False
        else:
            self.tag_filter_row.visible = True

            if tags:
                has_tag = bool(self.tag_filter)
                tag_btn_label = " + ".join(sorted(self.tag_filter)) + " ▾" if has_tag else f"🏷️ Теги ({len(tags)}) ▾"
                self.tag_filter_row.controls.append(
                    ft.Chip(
                        label=ft.Text(
                            tag_btn_label, max_width=180, overflow=ft.TextOverflow.ELLIPSIS,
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
                            on_click=lambda e: self._select_tag_filter(set()),
                        )
                    )

            def make_special_chip(label: str, value: str):
                is_selected = (self.special_filter == value)
                return ft.Chip(
                    label=ft.Text(label, size=11),
                    selected=is_selected,
                    on_select=lambda e, v=value: self._select_special_filter(v),
                )

            self.tag_filter_row.controls.append(make_special_chip("Все метки", "all"))
            if self.repo.pending:
                self.tag_filter_row.controls.append(make_special_chip(f"На разбор · {len(self.repo.pending)}", "pending"))
            if has_drafts:
                self.tag_filter_row.controls.append(make_special_chip("Черновики", "draft"))
            if has_new_cards:
                self.tag_filter_row.controls.append(make_special_chip("🆕 Новые", "new"))
            if has_ref_cards:
                self.tag_filter_row.controls.append(make_special_chip("⭐ Эталоны", "ref"))
            if has_ai_cards:
                self.tag_filter_row.controls.append(make_special_chip("🤖 От ИИ", "ai"))

    def _select_tag_filter(self, tag_val: set[str]):
        self.tag_filter = tag_val
        self.render(reset_limit=True)

    def _select_special_filter(self, spec_val: str):
        self.special_filter = spec_val
        self.render(reset_limit=True)

    def _open_blank_card(self, e=None):
        self._open_add_dialog(self.kind_filter if self.kind_filter != "all" else "link")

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

        if self.save_card_btn.disabled:
            return
        self.save_card_btn.disabled = True
        try:
            if k == "quote" and not p:
                self.form_error.value = "Введи текст цитаты"
            elif not (s or p):
                self.form_error.value = "Заполни хотя бы одно поле"
            elif not await self.repo.add_link(s, p, tags=t, is_reference=is_ref, kind=k):
                self.form_error.value = "Такая карточка уже есть в базе"
            else:
                self._page.pop_dialog()
                self._reset_filters_to_show_new()
                self.render(reset_limit=True)
                self._show_snack("✅ Черновик сохранён" if self.repo.links[0].is_draft else "✅ Карточка сохранена")
                return
            self.form_error.visible = True
        finally:
            self.save_card_btn.disabled = False
            self._page.update()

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
        self._open_add_dialog(kind, context=sit_text)

    def _quick_fill_phrase(self, phr_text: str, tags=None):
        self._open_add_dialog("link", phrase=phr_text, tags=tags)

    def _quick_fill_quote(self):
        self._open_add_dialog("quote")

    async def _unmark_review(self, review):
        if not any(r["id"] == review["id"] for r in self.repo.pending):
            return
        await self.repo.resolve(review["id"])
        self.render()
        async def undo(e):
            await self.repo.defer(review)
            self._select_special_filter("pending")
        self._show_snack("Метка «На разбор» снята", action_label="Вернуть", on_action=undo)

    def _remove_review_button(self, review, *, full=False):
        async def unmark(e):
            await self._unmark_review(review)
        if full:
            return ft.TextButton("Снять с разбора", icon=ft.Icons.BOOKMARK_REMOVE_OUTLINED, on_click=unmark)
        return ft.IconButton(icon=ft.Icons.BOOKMARK_REMOVE_OUTLINED, tooltip="Снять с разбора", on_click=unmark)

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

        if it.is_draft:
            meta_items.append(ft.Text("Черновик", color=theme.ACCENT_AMBER))
        for review in self.pending_by_id.get(it.id, []):
            meta_items.extend([ft.TextButton("На разбор", on_click=lambda _, r=review: review_dialog(self, r)),
                               self._remove_review_button(review)])
        for t in it.tags:
            meta_items.append(ft.Text(f"#{t}", size=11, color=theme.ACCENT_CYAN))

        meta_row = ft.Row(
            expand=True,
            wrap=True,
            spacing=6,
            run_spacing=2,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=meta_items,
        )

        menu_items = [
            ft.PopupMenuItem(
                icon=ft.Icons.AUTO_AWESOME,
                content="🤖 Подобрать ситуации от ИИ" if k == "quote" else "🤖 Варианты от ИИ",
                on_click=lambda e, obj=it, kind_val=k: self._open_card_ai_variants_dialog(
                    situation=obj.situation,
                    kind=kind_val,
                    phrase=obj.phrase,
                    inherited_tags=obj.tags,
                ),
            ),
            ft.PopupMenuItem(
                icon=ft.Icons.EDIT_OUTLINED,
                content="Дозаполнить" if it.is_draft else "Редактировать",
                on_click=lambda e, obj=it: self._open_edit_link(obj),
            ),
        ]
        if it.is_draft:
            menu_items.pop(0)
        elif k != "qa":
            menu_items.append(
                ft.PopupMenuItem(
                    icon=ft.Icons.ADD_LINK,
                    content="Добавить контекст" if k == "quote" else "Добавить другой контекст",
                    on_click=lambda e, obj=it: self._quick_fill_phrase(obj.phrase, obj.tags),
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
                        content=ft.Text(it.phrase or "Ответ пока не заполнен", size=14, color=ft.Colors.WHITE),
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

        self.pending_by_id = {}
        for review in self.repo.pending:
            for item_id in review.get("ids", []):
                self.pending_by_id.setdefault(item_id, []).append(review)

        if self.special_filter == "pending":
            for review in self.repo.pending:
                if self.kind_filter != "all" and review["card_kind"] != self.kind_filter:
                    continue
                if not self.tag_filter <= {t.casefold() for t in review.get("tags", [])}:
                    continue
                if self.search_query not in (review["prompt_text"] + " " + review["user_answer"]).lower():
                    continue
                self.db_list_view.controls.append(ft.Container(padding=12, bgcolor=theme.CARD_BG, border_radius=12,
                    content=ft.Column([ft.Text(review["prompt_text"], weight="bold"), ft.Text(review["user_answer"]),
                        ft.Row([
                            ft.FilledTonalButton("Разобрать", icon=ft.Icons.AUTO_AWESOME,
                                                 on_click=lambda _, r=review: review_dialog(self, r)),
                            self._remove_review_button(review, full=True),
                        ], wrap=True, spacing=4),
                    ])))
            self.results_count_text.value = f"Отложено: {len(self.db_list_view.controls)}"
            self._page.update()
            return

        groups = tag_groups(all_links)
        filtered_links = []
        for item in all_links:
            k = getattr(item, "kind", "link")
            if self.kind_filter != "all" and k != self.kind_filter:
                continue
            if self.status_filter != "all" and theme.get_status_code(item.weight) != self.status_filter:
                continue
            if self.special_filter == "draft" and not item.is_draft:
                continue
            if self.special_filter == "new" and (item.is_draft or item.practiced_count != 0):
                continue
            if self.special_filter == "ai" and not item.is_ai:
                continue
            if self.special_filter == "ref" and not item.is_reference:
                continue
            if not self.tag_filter <= groups[item.group_key]:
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

        self.results_count_text.value = f"Карточек: {len({x.group_key for x in filtered_links})} из {len(groups)} · записей: {len(filtered_links)}"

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

        grouped: dict[tuple[str, str], list[SituationPhraseLink]] = {}
        for item in filtered_links:
            k = getattr(item, "kind", "link")
            group_key = item.group_key
            grouped.setdefault(group_key, []).append(item)

        shown_cards = 0
        for (group_kind, sit), items in grouped.items():
            if shown_cards >= self.visible_cards_limit:
                break

            sit = items[0].situation
            phrase_cards = [self._build_phrase_card(it) for it in items]

            if not sit and group_kind != "quote":
                header_row = ft.Text("Не заполнен вопрос" if group_kind == "qa" else "Не заполнен контекст")
            elif group_kind == "quote":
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
                edit_tip = "Изменить текст вопроса" if group_kind == "qa" else "Изменить контекст для всех фраз"
                ai_tip = "Добавить варианты ответа от ИИ" if group_kind == "qa" else "Добавить варианты фраз от ИИ"
                add_tip = "Добавить ещё вариант ответа" if group_kind == "qa" else "Добавить ещё фразу к этому контексту"

                group_tags = [t for it in items for t in it.tags]

                header_row = ft.Row([
                    ft.Text(
                        f"{prefix} {sit}",
                        weight=ft.FontWeight.BOLD,
                        size=15,
                        color=header_color,
                        expand=True,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.AUTO_AWESOME,
                        tooltip=ai_tip,
                        icon_size=18,
                        icon_color=theme.ACCENT_CYAN,
                        on_click=lambda e, s=sit, gk=group_kind, gt=group_tags, p=items[0].phrase: self._open_card_ai_variants_dialog(
                            situation=s,
                            phrase=p,
                            kind=gk,
                            inherited_tags=gt,
                        ),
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

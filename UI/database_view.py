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
        self.status_filter = "all"
        self.tag_filter = "all"
        self.visible_groups_limit = self.PAGE_SIZE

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

        self.tag_filter_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO, visible=False)

        self.sit_input = ft.TextField(label="Обстоятельства (ситуация)", multiline=True, min_lines=1, max_lines=3)
        self.phr_input = ft.TextField(label="Фраза / ответ", multiline=True, min_lines=1, max_lines=3)
        self.tag_input = ft.TextField(
            label="Теги через запятую (необязательно)",
            hint_text="Например: переговоры, смолток, юмор",
            prefix_icon=ft.Icons.TAG,
            dense=True,
        )
        self.ref_checkbox = ft.Checkbox(
            label="⭐ Эталонный вариант (образец подачи)",
            value=False,
            active_color=theme.ACCENT_AMBER,
        )
        self.quick_tags_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO)

        self.add_form_container = ft.Container(
            visible=False,
            padding=12,
            bgcolor=theme.CARD_BG,
            border_radius=12,
            content=ft.Column([
                self.sit_input,
                self.phr_input,
                self.tag_input,
                self.quick_tags_row,
                self.ref_checkbox,
                ft.Row([
                    ft.FilledButton(content="Сохранить связь", on_click=self._add_link, expand=True),
                    ft.OutlinedButton(content="Скрыть", on_click=self._toggle_add_form),
                ]),
            ], spacing=8),
        )

        self.results_count_text = ft.Text("", size=12, color=ft.Colors.GREY_400)
        self.db_list_view = ft.Column(spacing=12, scroll=ft.ScrollMode.AUTO, expand=True)

        self.controls = [
            ft.Row([self.search_input, self.ai_gen_btn, self.toggle_form_btn], spacing=4),
            ft.Row([self.filter_tabs]),
            self.tag_filter_row,
            self.add_form_container,
            self.results_count_text,
            self.db_list_view,
        ]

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
        self.status_filter = "all"
        self.filter_tabs.selected = {"all"}
        self.tag_filter = "all"
        self.visible_groups_limit = self.PAGE_SIZE

    def _open_ai_generate_dialog(self, e):
        if not self.ai.is_configured:
            self._show_snack("⚠️ Сначала укажи бесплатный ключ Gemini API во вкладке «Настройки»!")
            return

        topic_field = ft.TextField(
            label="Тема или жизненная ситуация",
            hint_text="Например: Мягкий отказ на работе, светская беседа",
            multiline=True,
            min_lines=1,
            max_lines=3,
        )
        status_label = ft.Text("", size=12, color=theme.ACCENT_AMBER, visible=False)
        gen_btn = ft.FilledButton(content="✨ Сгенерировать 5 карточек")
        cancel_btn = ft.TextButton(content="Отмена")

        async def handle_generate(ev):
            topic = (topic_field.value or "").strip()
            if len(topic) < 2:
                status_label.value = "⚠️ Введи тему или ситуацию!"
                status_label.color = theme.ACCENT_RED
                status_label.visible = True
                self._page.update()
                return

            gen_btn.disabled = True
            cancel_btn.disabled = True
            status_label.value = "⏳ Gemini придумывает 5 живых фраз..."
            status_label.color = theme.ACCENT_AMBER
            status_label.visible = True
            self._page.update()

            try:
                cards = await self.ai.generate_cards(topic, count=5)
                added = 0
                for c in reversed(cards):
                    s = str(c.get("situation", "")).strip()
                    p = str(c.get("phrase", "")).strip()
                    t = c.get("tags", [])
                    if s and p:
                        if await self.repo.add_link(s, p, tags=t, is_ai=True, is_reference=False):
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
            title=ft.Text("✨ Генератор фраз Gemini", size=18, weight=ft.FontWeight.BOLD),
            content=ft.Column([
                ft.Text(
                    "Напиши тему — ИИ создаст 5 пар «ситуация — фраза» и добавит их в начало списка.",
                    size=12,
                    color=ft.Colors.GREY_400,
                ),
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
            selected_tag=self.tag_filter if self.tag_filter not in ("__new__", "__ai__", "__ref__") else "all",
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

        special = ("all", "__new__", "__ai__", "__ref__")
        if self.tag_filter not in special and self.tag_filter not in tags:
            self.tag_filter = "all"
        if self.tag_filter == "__ai__" and not has_ai_cards:
            self.tag_filter = "all"
        if self.tag_filter == "__ref__" and not has_ref_cards:
            self.tag_filter = "all"
        if self.tag_filter == "__new__" and not has_new_cards:
            self.tag_filter = "all"

        self.tag_filter_row.controls.clear()
        self.quick_tags_row.controls.clear()

        if not tags and not has_ai_cards and not has_ref_cards and not has_new_cards:
            self.tag_filter_row.visible = False
            return

        self.tag_filter_row.visible = True

        def make_filter_chip(label: str, value: str):
            is_selected = (self.tag_filter == value)
            return ft.Chip(
                label=ft.Text(label, size=11),
                selected=is_selected,
                on_select=lambda e, v=value: self._select_tag_filter(v),
            )

        self.tag_filter_row.controls.append(make_filter_chip("Все", "all"))
        if has_new_cards:
            self.tag_filter_row.controls.append(make_filter_chip("🆕 Новые", "__new__"))
        if has_ref_cards:
            self.tag_filter_row.controls.append(make_filter_chip("⭐ Эталоны", "__ref__"))
        if has_ai_cards:
            self.tag_filter_row.controls.append(make_filter_chip("🤖 От ИИ", "__ai__"))

        if tags:
            is_custom_tag = self.tag_filter not in special
            tag_btn_label = f"🏷️ #{self.tag_filter} ▾" if is_custom_tag else f"🏷️ Теги ({len(tags)}) ▾"
            self.tag_filter_row.controls.append(
                ft.Chip(
                    label=ft.Text(
                        tag_btn_label,
                        size=11,
                        weight=ft.FontWeight.BOLD if is_custom_tag else ft.FontWeight.NORMAL,
                        color=theme.ACCENT_CYAN if is_custom_tag else None,
                    ),
                    selected=is_custom_tag,
                    show_checkmark=False,
                    on_click=lambda e: self._open_db_tag_picker(),
                )
            )

        for t in tags[:25]:
            self.quick_tags_row.controls.append(
                ft.TextButton(
                    content=f"+ #{t}",
                    on_click=lambda e, val=t: self._toggle_tag_in_input(val),
                )
            )

    def _toggle_tag_in_input(self, tag_val: str):
        current = self.repo.parse_tags(self.tag_input.value or "")
        lower_map = {t.lower(): t for t in current}
        if tag_val.lower() in lower_map:
            current = [t for t in current if t.lower() != tag_val.lower()]
        else:
            current.append(tag_val)
        self.tag_input.value = ", ".join(current)
        self._page.update()

    def _select_tag_filter(self, tag_val: str):
        self.tag_filter = tag_val
        self.render(reset_limit=True)

    def _toggle_add_form(self, e=None):
        self.add_form_container.visible = not self.add_form_container.visible
        if self.add_form_container.visible:
            self._rebuild_tag_chips()
        self._page.update()

    def _on_search_change(self, e):
        self.search_query = e.control.value.strip().lower()
        self.render(reset_limit=True)

    def _clear_search(self, e):
        self.search_input.value = ""
        self.search_query = ""
        self.render(reset_limit=True)

    def _on_filter_change(self, e):
        self.status_filter = list(e.control.selected)[0]
        self.render(reset_limit=True)

    def _load_more(self, e):
        self.visible_groups_limit += self.PAGE_SIZE
        self.render(reset_limit=False)

    async def _add_link(self, e):
        s = self.sit_input.value.strip()
        p = self.phr_input.value.strip()
        t = self.tag_input.value.strip()
        is_ref = bool(self.ref_checkbox.value)
        if s and p:
            added = await self.repo.add_link(s, p, tags=t, is_ai=False, is_reference=is_ref)
            if not added:
                self._show_snack("ℹ️ Такая связка уже есть в базе!")
                return
            self.sit_input.value = ""
            self.phr_input.value = ""
            self.tag_input.value = ""
            self.ref_checkbox.value = False
            self.add_form_container.visible = False
            self._reset_filters_to_show_new()
            self.render(reset_limit=True)
            self._show_snack("✅ Связь добавлена в начало списка")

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
            message="🗑️ Связь удалена",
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
    ) -> bool:
        updated = await self.repo.update_link(link, new_sit, new_phr, new_tag, is_reference=is_ref)
        if updated:
            self.render(reset_limit=False)
        return updated

    async def _save_renamed_situation(self, old_sit: str, new_sit: str):
        await self.repo.rename_situation(old_sit, new_sit)
        self.render(reset_limit=False)

    def _open_edit_link(self, link: SituationPhraseLink):
        dlg = build_edit_link_dialog(self._page, link, self._save_edited_link)
        self._page.show_dialog(dlg)

    def _open_rename_situation(self, situation: str):
        dlg = build_rename_situation_dialog(self._page, situation, self._save_renamed_situation)
        self._page.show_dialog(dlg)

    def _quick_fill_situation(self, sit_text: str):
        self.sit_input.value = sit_text
        self.phr_input.value = ""
        self.add_form_container.visible = True
        self._rebuild_tag_chips()
        self._page.update()

    def _quick_fill_phrase(self, phr_text: str):
        self.phr_input.value = phr_text
        self.sit_input.value = ""
        self.add_form_container.visible = True
        self._rebuild_tag_chips()
        self._page.update()

    def _build_phrase_card(self, it: SituationPhraseLink) -> ft.Container:
        async def on_del_click(e, obj=it):
            await self._delete_link(obj)

        async def on_star_click(e, obj=it):
            await self._toggle_ref_click(obj)

        badge = theme.get_status_badge(it.weight)

        # Верхняя строка: статус + компактные бейджи + теги
        meta_items: list[ft.Control] = [
            ft.Text(badge, size=12),
        ]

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
            meta_items.append(
                ft.Text(f"#{t}", size=11, color=theme.ACCENT_CYAN)
            )

        meta_row = ft.Row(
            wrap=True,
            spacing=6,
            run_spacing=2,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=meta_items,
        )

        # Компактные действия справа: быстрая звезда и меню ⋮ для всего остального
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
                    items=[
                        ft.PopupMenuItem(
                            icon=ft.Icons.EDIT_OUTLINED,
                            content="Редактировать",
                            on_click=lambda e, obj=it: self._open_edit_link(obj),
                        ),
                        ft.PopupMenuItem(
                            icon=ft.Icons.ADD_LINK,
                            content="Добавить другую ситуацию",
                            on_click=lambda e, p=it.phrase: self._quick_fill_phrase(p),
                        ),
                        ft.PopupMenuItem(
                            icon=ft.Icons.DELETE_OUTLINE,
                            content="Удалить",
                            on_click=on_del_click,
                        ),
                    ],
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
            self.visible_groups_limit = self.PAGE_SIZE

        self._rebuild_tag_chips()
        self.db_list_view.controls.clear()
        all_links = self.repo.get_all()

        filtered_links = []
        for item in all_links:
            if self.status_filter != "all" and theme.get_status_code(item.weight) != self.status_filter:
                continue
            if self.tag_filter == "__new__":
                if item.practiced_count != 0:
                    continue
            elif self.tag_filter == "__ai__":
                if not item.is_ai:
                    continue
            elif self.tag_filter == "__ref__":
                if not item.is_reference:
                    continue
            elif self.tag_filter != "all" and self.tag_filter not in item.tags:
                continue
            if self.search_query:
                in_sit = self.search_query in item.situation.lower()
                in_phr = self.search_query in item.phrase.lower()
                in_tag = any(self.search_query in t.lower() for t in item.tags)
                in_ai = self.search_query in ("ии", "ai") and item.is_ai
                in_ref = self.search_query in ("эталон", "эталоны") and item.is_reference
                if not (in_sit or in_phr or in_tag or in_ai or in_ref):
                    continue
            filtered_links.append(item)

        self.results_count_text.value = f"Найдено связей: {len(filtered_links)} из {len(all_links)}"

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

        grouped: dict[str, list[SituationPhraseLink]] = {}
        for item in filtered_links:
            grouped.setdefault(item.situation, []).append(item)

        group_items = list(grouped.items())
        visible_groups = group_items[: self.visible_groups_limit]

        for sit, items in visible_groups:
            phrase_cards = [self._build_phrase_card(it) for it in items]

            self.db_list_view.controls.append(
                ft.Container(
                    padding=12,
                    bgcolor=theme.CARD_BG,
                    border_radius=12,
                    content=ft.Column([
                        ft.Row([
                            ft.Text(
                                f"📍 {sit}",
                                weight=ft.FontWeight.BOLD,
                                size=15,
                                color=theme.ACCENT_BLUE,
                                expand=True,
                            ),
                            ft.IconButton(
                                icon=ft.Icons.EDIT_OUTLINED,
                                tooltip="Изменить текст ситуации для всех фраз",
                                icon_size=18,
                                icon_color=ft.Colors.GREY_400,
                                on_click=lambda e, s=sit: self._open_rename_situation(s),
                            ),
                            ft.IconButton(
                                icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                                tooltip="Добавить еще фразу к этой ситуации",
                                icon_color=theme.ACCENT_GREEN,
                                icon_size=20,
                                on_click=lambda e, s=sit: self._quick_fill_situation(s),
                            ),
                        ], spacing=0, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        ft.Column(phrase_cards, spacing=8),
                    ], spacing=8),
                )
            )

        remaining = len(group_items) - len(visible_groups)
        if remaining > 0:
            self.db_list_view.controls.append(
                ft.OutlinedButton(
                    content=f"Показать ещё {min(self.PAGE_SIZE, remaining)} (осталось {remaining})",
                    on_click=self._load_more,
                )
            )

        self._page.update()

import flet as ft
from models.link_model import SituationPhraseLink
from UI import theme

from UI.tag_editor import TagEditor


def build_edit_link_dialog(
    page: ft.Page,
    link: SituationPhraseLink,
    on_save_callback,
    all_tags: list[str] | None = None,
) -> ft.AlertDialog:
    current_kind = getattr(link, "kind", "link")
    if current_kind not in ("link", "qa", "quote"):
        current_kind = "link"

    kind_tabs = ft.SegmentedButton(
        selected={current_kind},
        allow_multiple_selection=False,
        expand=True,
        segments=[
            ft.Segment(value="link", label=ft.Text("📍 Связка", size=11)),
            ft.Segment(value="qa", label=ft.Text("❓ Вопрос", size=11)),
            ft.Segment(value="quote", label=ft.Text("📜 Цитата", size=11)),
        ],
    )

    sit_field = ft.TextField(
        label="Контекст",
        value=link.situation,
        multiline=True,
        min_lines=1,
        max_lines=3,
    )
    phr_field = ft.TextField(
        label="Фраза / ответ",
        value=link.phrase,
        multiline=True,
        min_lines=1,
        max_lines=3,
    )
    tag_field = TagEditor(page, all_tags or [], link.tags)

    ref_checkbox = ft.Checkbox(
        label="⭐ Эталон",
        value=bool(link.is_reference),
        active_color=theme.ACCENT_AMBER,
    )
    err_text = ft.Text("", size=12, color=theme.ACCENT_RED, visible=False)

    def sync_kind_ui(k_val: str):
        if k_val == "quote":
            sit_field.visible = True
            sit_field.label = "Контекст для связки"
            phr_field.label = "Цитата или мысль"
        elif k_val == "qa":
            sit_field.visible = True
            sit_field.label = "Вопрос"
            phr_field.label = "Ответ на вопрос"
        else:
            sit_field.visible = True
            sit_field.label = "Контекст"
            phr_field.label = "Фраза / ответ"

    def on_kind_change(e):
        sync_kind_ui(list(e.control.selected)[0])
        page.update()

    kind_tabs.on_change = on_kind_change
    sync_kind_ui(current_kind)

    async def handle_save(e):
        selected_kind = list(kind_tabs.selected)[0]
        new_sit = (sit_field.value or "").strip()
        new_phr = (phr_field.value or "").strip()
        new_tag = (tag_field.value or "").strip()
        is_ref = bool(ref_checkbox.value)

        if selected_kind == "quote" and not new_phr:
            err_text.value = "⚠️ Введи текст цитаты!"
            err_text.visible = True
            page.update()
            return
        if selected_kind != "quote" and not (new_sit or new_phr):
            err_text.value = "⚠️ Заполни хотя бы одно поле"
            err_text.visible = True
            page.update()
            return

        ok = await on_save_callback(link, new_sit, new_phr, new_tag, is_ref, selected_kind)
        if not ok:
            err_text.value = "ℹ️ Такая карточка уже есть в базе!"
            err_text.visible = True
            page.update()
            return

        page.pop_dialog()

    dlg = ft.AlertDialog(
        scrollable=True, inset_padding=16,
        title=ft.Text("Редактировать карточку", size=18, weight=ft.FontWeight.BOLD),
        content=ft.Container(width=440, content=ft.Column([
            ft.Row([kind_tabs]),
            sit_field,
            phr_field,
            tag_field,
            ref_checkbox,
            err_text,
        ], tight=True, spacing=14)),
        actions=[
            ft.TextButton("Отмена", on_click=lambda e: page.pop_dialog()),
            ft.FilledButton("Сохранить", on_click=handle_save),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    return dlg


def build_rename_situation_dialog(
    page: ft.Page,
    old_situation: str,
    on_rename_callback,
) -> ft.AlertDialog:
    sit_field = ft.TextField(
        label="Новый текст",
        value=old_situation,
        multiline=True,
        min_lines=1,
        max_lines=3,
    )
    err_text = ft.Text("", size=12, color=theme.ACCENT_RED, visible=False)

    async def handle_save(e):
        new_sit = (sit_field.value or "").strip()
        if not new_sit:
            err_text.value = "⚠️ Поле не может быть пустым!"
            err_text.visible = True
            page.update()
            return
        await on_rename_callback(old_situation, new_sit)
        page.pop_dialog()

    return ft.AlertDialog(
        title=ft.Text("✏️ Изменить формулировку", size=18, weight=ft.FontWeight.BOLD),
        content=ft.Column([sit_field, err_text], tight=True, spacing=8),
        actions=[
            ft.TextButton("Отмена", on_click=lambda e: page.pop_dialog()),
            ft.FilledButton("Применить", on_click=handle_save),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

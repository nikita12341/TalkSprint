import flet as ft
from models.link_model import SituationPhraseLink
from UI import theme

def build_edit_link_dialog(page: ft.Page, link: SituationPhraseLink, on_save_callback) -> ft.AlertDialog:
    sit_field = ft.TextField(
        label="Обстоятельства (ситуация)",
        value=link.situation,
        multiline=True,
        min_lines=1,
        max_lines=3,
    )
    phr_field = ft.TextField(
        label="Фраза из книги или своя",
        value=link.phrase,
        multiline=True,
        min_lines=1,
        max_lines=3,
    )
    tag_field = ft.TextField(
        label="Теги через запятую (необязательно)",
        hint_text="Например: переговоры, смолток, Карнеги",
        value=", ".join(link.tags),
        prefix_icon=ft.Icons.TAG,
        dense=True,
    )
    ref_checkbox = ft.Checkbox(
        label="⭐ Эталонный вариант (образец подачи)",
        value=link.is_reference,
        active_color=theme.ACCENT_AMBER,
    )
    error_text = ft.Text("", size=12, color=theme.ACCENT_RED, visible=False)

    async def handle_save(e):
        new_s = sit_field.value.strip()
        new_p = phr_field.value.strip()
        new_t = tag_field.value.strip()
        is_ref = bool(ref_checkbox.value)
        if not new_s or not new_p:
            error_text.value = "⚠️ Заполни ситуацию и фразу!"
            error_text.visible = True
            page.update()
            return

        success = await on_save_callback(link, new_s, new_p, new_t, is_ref)
        if success:
            page.pop_dialog()
        else:
            error_text.value = "⚠️ Такая пара «ситуация — фраза» уже есть в базе!"
            error_text.visible = True
            page.update()

    def handle_cancel(e):
        page.pop_dialog()

    return ft.AlertDialog(
        title=ft.Text("Редактировать связь", size=18, weight=ft.FontWeight.BOLD),
        content=ft.Column([
            sit_field,
            phr_field,
            tag_field,
            ref_checkbox,
            error_text,
            ft.Text(f"Прогресс сохранится: {link.practiced_count} прохождений", size=12, color=ft.Colors.GREY_400),
        ], tight=True, spacing=10),
        actions=[
            ft.TextButton(content="Отмена", on_click=handle_cancel),
            ft.FilledButton(content="Сохранить", on_click=handle_save),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

def build_rename_situation_dialog(page: ft.Page, old_situation: str, on_rename_callback) -> ft.AlertDialog:
    sit_field = ft.TextField(
        label="Новое описание ситуации",
        value=old_situation,
        multiline=True,
        min_lines=1,
        max_lines=3,
    )

    async def handle_save(e):
        new_s = sit_field.value.strip()
        if new_s:
            page.pop_dialog()
            await on_rename_callback(old_situation, new_s)

    def handle_cancel(e):
        page.pop_dialog()

    return ft.AlertDialog(
        title=ft.Text("Изменить ситуацию для всех фраз", size=17, weight=ft.FontWeight.BOLD),
        content=sit_field,
        actions=[
            ft.TextButton(content="Отмена", on_click=handle_cancel),
            ft.FilledButton(content="Применить", on_click=handle_save),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

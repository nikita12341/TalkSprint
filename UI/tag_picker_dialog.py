import flet as ft
from UI import theme

def build_tag_picker_dialog(
    page: ft.Page,
    tags: list[str],
    selected_tag: str,
    on_select_callback,
    include_all_option: bool = True,
) -> ft.AlertDialog:
    search_field = ft.TextField(
        hint_text="Начни вводить название тега...",
        prefix_icon=ft.Icons.SEARCH,
        dense=True,
        autofocus=True,
    )
    list_col = ft.Column(spacing=4, scroll=ft.ScrollMode.AUTO, height=280)

    def render_list(query: str = ""):
        q = query.strip().lower().lstrip("#")
        list_col.controls.clear()

        if include_all_option and (not q or "все" in q):
            is_sel = (selected_tag == "all")
            list_col.controls.append(
                ft.ListTile(
                    leading=ft.Icon(
                        ft.Icons.CHECK_CIRCLE if is_sel else ft.Icons.PUBLIC,
                        color=theme.ACCENT_GREEN if is_sel else theme.ACCENT_BLUE,
                    ),
                    title=ft.Text("Все темы", weight=ft.FontWeight.BOLD if is_sel else ft.FontWeight.NORMAL),
                    on_click=lambda e: pick("all"),
                )
            )

        matched = [t for t in tags if not q or q in t.lower()]
        for t in matched:
            is_sel = (selected_tag == t)
            list_col.controls.append(
                ft.ListTile(
                    leading=ft.Icon(
                        ft.Icons.CHECK_CIRCLE if is_sel else ft.Icons.TAG,
                        color=theme.ACCENT_GREEN if is_sel else theme.ACCENT_CYAN,
                    ),
                    title=ft.Text(f"#{t}", weight=ft.FontWeight.BOLD if is_sel else ft.FontWeight.NORMAL),
                    on_click=lambda e, val=t: pick(val),
                )
            )

        if not list_col.controls:
            list_col.controls.append(
                ft.Container(
                    padding=16,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Text("Теги не найдены", color=ft.Colors.GREY_400),
                )
            )

    def pick(val: str):
        page.pop_dialog()
        on_select_callback(val)

    def on_search(e):
        render_list(e.control.value or "")
        page.update()

    def handle_close(e):
        page.pop_dialog()

    search_field.on_change = on_search
    render_list()

    return ft.AlertDialog(
        title=ft.Text("🏷️ Выбор темы / тега", size=17, weight=ft.FontWeight.BOLD),
        content=ft.Container(
            width=360,
            content=ft.Column([search_field, list_col], tight=True, spacing=8),
        ),
        actions=[ft.TextButton(content="Закрыть", on_click=handle_close)],
        actions_alignment=ft.MainAxisAlignment.END,
    )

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
        autofocus=False,
    )
    list_col = ft.Column(spacing=4, scroll=ft.ScrollMode.AUTO, height=220)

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

        list_col.controls.append(ft.Container(height=32))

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
        scrollable=True, inset_padding=16,
        title=ft.Text("Выбор темы", size=17, weight=ft.FontWeight.BOLD),
        content=ft.Container(
            width=360,
            content=ft.Column([search_field, list_col], tight=True, spacing=8),
        ),
        actions=[ft.TextButton(content="Закрыть", on_click=handle_close)],
        actions_alignment=ft.MainAxisAlignment.END,
    )


def tag_groups(links):
    groups = {}
    for item in links:
        groups.setdefault(item.group_key, set()).update(t.casefold() for t in item.tags)
    return groups


def multi_picker(page, repo, selected, apply):
    from collections import Counter
    groups = tag_groups(repo.links)
    chosen = set(selected)
    names = {t.casefold(): t for t in repo.get_all_tags()}
    search = ft.TextField(hint_text="Поиск тега", dense=True)
    rows = ft.Column(scroll=ft.ScrollMode.AUTO, height=220, spacing=0)
    summary = ft.Text(size=12)

    def toggle(key):
        chosen.symmetric_difference_update({key})
        refresh()

    def refresh(e=None):
        counts = Counter()
        for tags in groups.values():
            if chosen <= tags:
                counts.update(tags)
        summary.value = " + ".join(names[t] for t in sorted(chosen)) or "Все теги"
        query = (search.value or "").strip().lstrip("#").casefold()
        rows.controls = [
            ft.ListTile(title=ft.Text(f"#{names[tag]} · {counts[tag]}"),
                        leading=ft.Icon(ft.Icons.CHECK_CIRCLE if tag in chosen else ft.Icons.TAG),
                        on_click=lambda _, k=tag: toggle(k))
            for tag in sorted(counts, key=lambda t: (t not in chosen, -counts[t], t))
            if query in tag]
        if not rows.controls:
            rows.controls.append(ft.Text("Нет подходящих тегов"))
        rows.controls.append(ft.Container(height=40))
        if e is not False:
            page.update()

    def reset(e):
        chosen.clear()
        search.value = ""
        refresh()

    def confirm(e):
        page.pop_dialog()
        apply(chosen)

    search.on_change = refresh
    refresh(False)
    return ft.AlertDialog(title=ft.Text("Все выбранные теги"), inset_padding=16, scrollable=True,
        content=ft.Container(width=360, content=ft.Column([search, summary, rows], tight=True)),
        actions=[ft.TextButton("Сбросить", on_click=reset), ft.TextButton("Отмена", on_click=lambda _: page.pop_dialog()),
                 ft.FilledButton("Применить", on_click=confirm)])

import flet as ft
from models.link_model import SituationPhraseLink
from UI import theme


def build_edit_link_dialog(
    page: ft.Page,
    link: SituationPhraseLink,
    on_save_callback,
    all_tags: list[str] | None = None,
) -> ft.AlertDialog:
    initial_kind = getattr(link, "kind", "link")
    if initial_kind not in ("link", "qa", "quote"):
        initial_kind = "quote" if not link.situation.strip() else "link"

    known_tags = all_tags or []

    kind_tabs = ft.SegmentedButton(
        selected={initial_kind},
        allow_multiple_selection=False,
        expand=True,
        segments=[
            ft.Segment(value="link", label=ft.Text("📍 Связка", size=11)),
            ft.Segment(value="qa", label=ft.Text("❓ Вопрос–Ответ", size=11)),
            ft.Segment(value="quote", label=ft.Text("📜 Цитата", size=11)),
        ],
    )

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
        hint_text="Начни вводить для подсказки похожих тегов...",
        value=", ".join(link.tags),
        prefix_icon=ft.Icons.TAG,
        dense=True,
    )
    suggestions_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO, visible=False)

    ref_checkbox = ft.Checkbox(
        label="⭐ Эталонный вариант (образец подачи)",
        value=link.is_reference,
        active_color=theme.ACCENT_AMBER,
    )
    error_text = ft.Text("", size=12, color=theme.ACCENT_RED, visible=False)

    def _parse_local(raw: str) -> list[str]:
        res, seen = [], set()
        for part in raw.split(","):
            c = part.strip().lstrip("#").strip()
            if c and c.lower() not in seen:
                seen.add(c.lower())
                res.append(c)
        return res

    def rebuild_suggestions():
        suggestions_row.controls.clear()
        if not known_tags:
            suggestions_row.visible = False
            return

        raw_val = tag_field.value or ""
        parts = raw_val.split(",")
        frag = parts[-1].strip().lstrip("#").lower()
        already = {t.lower() for t in _parse_local(raw_val)}

        if frag:
            matched = [t for t in known_tags if frag in t.lower() and t.lower() not in already]
            matched.sort(key=lambda t: (0 if t.lower().startswith(frag) else 1, t.lower()))
        else:
            matched = [t for t in known_tags if t.lower() not in already]

        if not matched:
            suggestions_row.visible = False
            return

        suggestions_row.visible = True
        for t in matched[:15]:
            suggestions_row.controls.append(
                ft.TextButton(
                    content=f"+ #{t}",
                    on_click=lambda e, val=t: pick_tag(val),
                )
            )

    def pick_tag(tag_val: str):
        raw_val = tag_field.value or ""
        parts = raw_val.split(",")
        committed = _parse_local(",".join(parts[:-1])) if len(parts) > 1 else []
        if tag_val.lower() not in {t.lower() for t in committed}:
            committed.append(tag_val)
        tag_field.value = ", ".join(committed) + ", "
        rebuild_suggestions()
        page.update()

    def on_tag_change(e):
        rebuild_suggestions()
        page.update()

    tag_field.on_change = on_tag_change
    rebuild_suggestions()

    def apply_kind_fields(k_val: str):
        if k_val == "qa":
            sit_field.visible = True
            sit_field.label = "Вопрос"
            phr_field.label = "Ответ на вопрос"
        elif k_val == "quote":
            sit_field.visible = False
            phr_field.label = "Цитата или мысль (без ситуации)"
        else:
            sit_field.visible = True
            sit_field.label = "Обстоятельства (ситуация)"
            phr_field.label = "Фраза из книги или своя"

    def on_kind_change(e):
        selected_k = list(e.control.selected)[0]
        apply_kind_fields(selected_k)
        error_text.visible = False
        page.update()

    kind_tabs.on_change = on_kind_change
    apply_kind_fields(initial_kind)

    async def handle_save(e):
        selected_k = list(kind_tabs.selected)[0]
        new_s = "" if selected_k == "quote" else (sit_field.value or "").strip()
        new_p = (phr_field.value or "").strip()
        new_t = (tag_field.value or "").strip()
        is_ref = bool(ref_checkbox.value)

        if selected_k == "quote" and not new_p:
            error_text.value = "⚠️ Введи текст цитаты!"
            error_text.visible = True
            page.update()
            return

        if selected_k != "quote" and (not new_s or not new_p):
            error_text.value = "⚠️ Заполни оба поля!"
            error_text.visible = True
            page.update()
            return

        success = await on_save_callback(link, new_s, new_p, new_t, is_ref, selected_k)
        if success:
            page.pop_dialog()
        else:
            error_text.value = "⚠️ Такая карточка уже есть в базе!"
            error_text.visible = True
            page.update()

    def handle_cancel(e):
        page.pop_dialog()

    return ft.AlertDialog(
        title=ft.Text("Редактировать карточку", size=18, weight=ft.FontWeight.BOLD),
        content=ft.Column([
            ft.Row([kind_tabs]),
            sit_field,
            phr_field,
            tag_field,
            suggestions_row,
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
        label="Новое описание",
        value=old_situation,
        multiline=True,
        min_lines=1,
        max_lines=3,
    )

    async def handle_save(e):
        new_s = (sit_field.value or "").strip()
        if new_s:
            page.pop_dialog()
            await on_rename_callback(old_situation, new_s)

    def handle_cancel(e):
        page.pop_dialog()

    return ft.AlertDialog(
        title=ft.Text("Изменить заголовок для всех карточек", size=17, weight=ft.FontWeight.BOLD),
        content=sit_field,
        actions=[
            ft.TextButton(content="Отмена", on_click=handle_cancel),
            ft.FilledButton(content="Применить", on_click=handle_save),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

import flet as ft
from models.link_model import SituationPhraseLink
from UI import theme

DEFAULT_HUMOR_TAGS = [
    "юмор",
    "самоирония",
    "гипербола",
    "перевёртыш",
    "абсурд",
    "подкол",
    "импровизация",
]


def build_edit_link_dialog(
    page: ft.Page,
    link: SituationPhraseLink,
    on_save_callback,
    all_tags: list[str] | None = None,
) -> ft.AlertDialog:
    current_kind = getattr(link, "kind", "link")
    if current_kind not in ("link", "qa", "quote"):
        current_kind = "link"

    merged_tags = sorted(set(all_tags or []) | set(DEFAULT_HUMOR_TAGS))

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
        label="Обстоятельства (ситуация)",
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
    tag_field = ft.TextField(
        label="Теги через запятую",
        value=", ".join(link.tags),
        prefix_icon=ft.Icons.TAG,
        dense=True,
    )
    quick_tags_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO)

    ref_checkbox = ft.Checkbox(
        label="⭐ Эталонный вариант (образец подачи)",
        value=bool(link.is_reference),
        active_color=theme.ACCENT_AMBER,
    )
    err_text = ft.Text("", size=12, color=theme.ACCENT_RED, visible=False)

    def sync_kind_ui(k_val: str):
        if k_val == "quote":
            sit_field.visible = False
            phr_field.label = "Цитата или мысль (без ситуации)"
        elif k_val == "qa":
            sit_field.visible = True
            sit_field.label = "Вопрос"
            phr_field.label = "Ответ на вопрос"
        else:
            sit_field.visible = True
            sit_field.label = "Обстоятельства (ситуация)"
            phr_field.label = "Фраза / ответ"

    def on_kind_change(e):
        sync_kind_ui(list(e.control.selected)[0])
        page.update()

    kind_tabs.on_change = on_kind_change
    sync_kind_ui(current_kind)

    def parse_local_tags(raw: str) -> list[str]:
        seen = set()
        out = []
        for part in raw.split(","):
            clean = part.strip().lstrip("#").lower()
            if clean and clean not in seen:
                seen.add(clean)
                out.append(clean)
        return out

    def rebuild_suggestions(e=None):
        quick_tags_row.controls.clear()
        raw_val = tag_field.value or ""
        parts = raw_val.split(",")
        typing_fragment = parts[-1].strip().lstrip("#").lower()
        already_selected = {t.lower() for t in parse_local_tags(raw_val)}

        if typing_fragment:
            matched = [
                t for t in merged_tags
                if typing_fragment in t.lower() and t.lower() not in already_selected
            ]
            matched.sort(key=lambda t: (0 if t.lower().startswith(typing_fragment) else 1, t.lower()))
        else:
            # При пустом вводе сначала показываем теги юмора, затем остальные
            humor_first = [t for t in DEFAULT_HUMOR_TAGS if t not in already_selected]
            others = [t for t in merged_tags if t not in already_selected and t not in DEFAULT_HUMOR_TAGS]
            matched = humor_first + others

        if not matched:
            quick_tags_row.visible = False
        else:
            quick_tags_row.visible = True
            for t in matched[:15]:
                quick_tags_row.controls.append(
                    ft.TextButton(
                        content=f"+ #{t}",
                        on_click=lambda ev, val=t: apply_tag(val),
                    )
                )
        if e is not None:
            page.update()

    def apply_tag(tag_val: str):
        raw_val = tag_field.value or ""
        parts = raw_val.split(",")
        committed = parse_local_tags(",".join(parts[:-1])) if len(parts) > 1 else []
        if tag_val.lower() not in {t.lower() for t in committed}:
            committed.append(tag_val)
        tag_field.value = ", ".join(committed) + ", "
        rebuild_suggestions()
        page.update()

    tag_field.on_change = rebuild_suggestions
    rebuild_suggestions()

    async def handle_save(e):
        selected_kind = list(kind_tabs.selected)[0]
        new_sit = "" if selected_kind == "quote" else (sit_field.value or "").strip()
        new_phr = (phr_field.value or "").strip()
        new_tag = (tag_field.value or "").strip()
        is_ref = bool(ref_checkbox.value)

        if selected_kind == "quote" and not new_phr:
            err_text.value = "⚠️ Введи текст цитаты!"
            err_text.visible = True
            page.update()
            return
        if selected_kind != "quote" and (not new_sit or not new_phr):
            err_text.value = "⚠️ Заполни оба поля!"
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
        title=ft.Text("✏️ Редактировать карточку", size=18, weight=ft.FontWeight.BOLD),
        content=ft.Column([
            ft.Row([kind_tabs]),
            sit_field,
            phr_field,
            tag_field,
            quick_tags_row,
            ref_checkbox,
            err_text,
        ], tight=True, spacing=8, scroll=ft.ScrollMode.AUTO),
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

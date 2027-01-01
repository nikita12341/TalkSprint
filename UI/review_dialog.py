"""One review workflow for live rounds, saved cards and offline answers."""
import asyncio
import flet as ft
from UI import theme
from UI.tag_editor import TagEditor
from models.link_model import parse_tags


def variant_fields(review, value):
    prompt = review["prompt_text"]
    kind = review["card_kind"]
    reverse = review["mode"] == "phr_to_sit"
    return (value if reverse else prompt, prompt if reverse else value,
            "link" if kind in ("quote", "association") else kind)


async def save_variant(repo, review, value, tags, is_ai):
    context, phrase, kind = variant_fields(review, value)
    return await repo.add_link(context, phrase, tags=tags, is_ai=is_ai, kind=kind)


def show_request(page, text):
    page.show_dialog(ft.AlertDialog(
        title=ft.Text("Запрос к ИИ"),
        content=ft.Container(width=420, content=ft.Text(text or "Запросов ещё не было", selectable=True)),
        scrollable=True, actions=[ft.TextButton("Закрыть", on_click=lambda _: page.pop_dialog())]))


def save_dialog(view, review, value, is_ai=False, on_saved=None):
    page = view._page
    initial = review.get("tags", [])
    if is_ai:
        initial = review.get("selected_tags", initial)
    tags = TagEditor(page, view.repo.get_all_tags(), initial)
    values = value if isinstance(value, list) else [value]
    single = len(values) == 1
    status = ft.Text(size=13, color=theme.ACCENT_RED, visible=False)
    submit = ft.FilledButton("Сохранить", icon=ft.Icons.SAVE_OUTLINED)
    cancel = ft.TextButton("Отмена", on_click=lambda _: page.pop_dialog())

    async def save(e):
        if submit.disabled:
            return
        submit.disabled = cancel.disabled = True
        page.update()
        try:
            saved = 0
            for item in reversed(values):
                saved += await save_variant(view.repo, review, item, tags.value, is_ai)
        except Exception as error:
            status.value = f"Ошибка сохранения. {error}"
            status.visible = True
            submit.disabled = cancel.disabled = False
            page.update()
            return
        page.pop_dialog()
        if on_saved:
            on_saved(saved)
        if view.on_db_updated:
            await view.on_db_updated()
        page.update()

    submit.on_click = save
    page.show_dialog(ft.AlertDialog(
        title=ft.Text("Сохранить в базу", size=19, weight=ft.FontWeight.BOLD),
        modal=True, scrollable=True, inset_padding=16,
        content=ft.Container(width=420, content=ft.Column([
            ft.Text(values[0] if single else f"Вариантов для сохранения: {len(values)}", selectable=True),
            tags, status,
        ], tight=True, spacing=14)),
        actions=[cancel, submit]))


def review_dialog(view, review, *, card=False, on_mark=None):
    page, repo, ai = view._page, view.repo, view.ai
    answer = review["user_answer"]
    chosen = review.get("selected_tags", review.get("tags", []) if ai.use_tags else [])
    tags = TagEditor(page, repo.get_all_tags(), chosen)
    context = ft.TextField(label="Свой контекст", multiline=True, max_lines=4,
                           value=review.get("context", ""))
    based = ft.Switch(label="На основе моего ответа", disabled=not bool(answer),
                      value=bool(answer and review.get("build_on_user_answer")))
    hint = ft.Text(size=12, color=theme.ACCENT_CYAN)
    count = ft.Dropdown(label="Вариантов", expand=True, value="4",
                        options=[ft.dropdown.Option(str(n), str(n)) for n in (3, 4, 5)])
    status = ft.Text(size=13)
    results = ft.Column(spacing=8, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    send = ft.FilledButton("Отправить", icon=ft.Icons.SEND)
    close = ft.TextButton("Закрыть", on_click=lambda _: page.pop_dialog())
    form = ft.Column(tight=True, spacing=12)
    edit = ft.TextButton("Изменить запрос", icon=ft.Icons.TUNE, visible=False)

    def edit_request(e):
        form.visible = True
        edit.visible = False
        page.update()

    edit.on_click = edit_request
    pending = any(r["id"] == review["id"] for r in repo.pending)
    remove = ft.TextButton("Снять с разбора", icon=ft.Icons.BOOKMARK_REMOVE_OUTLINED, visible=pending)
    defer = ft.TextButton("Отложить разбор", icon=ft.Icons.BOOKMARK_ADD_OUTLINED, visible=not card and not pending)

    def update(e=None):
        hint.value = ("ИИ оценит ответ и предложит улучшения." if based.value else
                      "С нуля · текущий ответ и эталоны не отправляются.")
        if e:
            page.update()

    def prepare():
        review.update(selected_tags=parse_tags(tags.value), context=context.value.strip(),
                      build_on_user_answer=based.value)
        fields = ("prompt_text", "user_answer", "card_kind", "mode", "is_sparring", "history",
                  "technique", "reference_answers", "context", "build_on_user_answer")
        return ai.prepare_review(**{k: review[k] for k in fields if k in review},
                                 tags=review["selected_tags"], count=int(count.value) if card else None)

    async def mark(e):
        if e.control is remove:
            await repo.resolve(review["id"])
            remove.visible = False
            defer.visible = True
            status.value = "Метка снята"
        else:
            prepare()
            await repo.defer(review.copy())
            remove.visible = True
            defer.visible = False
            status.value = "Сохранено в «База → На разбор»"
        if on_mark:
            on_mark()
        if view.on_db_updated:
            await view.on_db_updated()
        page.update()

    async def generate(e):
        if send.disabled:
            return
        request = prepare()
        send.disabled = close.disabled = form.disabled = defer.disabled = remove.disabled = True
        status.color = theme.ACCENT_CYAN
        status.value = "Жду ответ…"
        results.controls.clear()
        edit.visible = False
        page.update()
        try:
            data = await asyncio.to_thread(ai._post_json_sync, request)
            values = list(dict.fromkeys(x.strip() for x in data["suggested_phrases"] if x.strip()))
            if not values:
                raise ValueError("Нет вариантов. Попробуйте изменить запрос.")
            if based.value:
                results.controls.extend([ft.Text(f"{data['score']}/10 · {data['verdict']}", weight="bold"),
                                         ft.Text(data["feedback"], selectable=True)])
            snapshot = review.copy()
            markers = {}
            save_all = ft.OutlinedButton("Сохранить все", icon=ft.Icons.DONE_ALL, visible=card)

            def refresh_saved(added=None):
                for text, (button, label) in markers.items():
                    context_text, phrase, kind = variant_fields(snapshot, text)
                    saved = repo.exists(context_text, phrase, kind=kind)
                    button.visible = not saved
                    label.visible = saved
                save_all.visible = card and any(button.visible for button, _ in markers.values())
                if added is not None:
                    status.value = f"✓ Сохранено в базу: {added}" if added else "Уже есть в базе"
                    status.color = theme.ACCENT_GREEN

            for value in values:
                button = ft.TextButton("В базу", icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                    on_click=lambda _, v=value: save_dialog(view, snapshot, v, True, refresh_saved))
                label = ft.Text("✓ В базе", color=theme.ACCENT_GREEN, weight=ft.FontWeight.W_600, size=13)
                markers[value] = button, label
                results.controls.append(ft.Container(
                    padding=12, border_radius=12, bgcolor=theme.CARD_BG,
                    content=ft.Column([ft.Text(value, selectable=True), button, label], tight=True, spacing=4)))
            if card:
                def save_remaining(ev):
                    remaining = [v for v, (button, _) in markers.items() if button.visible]
                    if remaining:
                        save_dialog(view, snapshot, remaining, True, refresh_saved)
                save_all.on_click = save_remaining
                results.controls.append(save_all)
            refresh_saved()
            remove.visible = any(r["id"] == review["id"] for r in repo.pending)
            status.value = "Разбор готов. Снять метку?" if remove.visible else "Готово"
            form.visible = False
            edit.visible = True
            send.content = "Ещё варианты"
            send.icon = ft.Icons.REPLAY
        except Exception as error:
            form.visible = True
            status.value = str(error)
        finally:
            send.disabled = close.disabled = form.disabled = defer.disabled = remove.disabled = False
            page.update()

    send.on_click = generate
    defer.on_click = remove.on_click = mark
    based.on_change = update
    update()
    form.controls = [ft.Text(review["prompt_text"], weight="bold"),
                     ft.Text(answer, visible=bool(answer)), based, hint, tags, ft.Divider(height=8), context, ft.Row([count], visible=card),
                     ft.TextButton("Посмотреть запрос", icon=ft.Icons.VISIBILITY_OUTLINED, on_click=lambda _: show_request(page, prepare().preview()))]
    page.show_dialog(ft.AlertDialog(modal=True, inset_padding=16, title=ft.Text("Варианты от ИИ" if card else "Разбор через ИИ", size=19),
        scrollable=True, content=ft.Container(width=420, content=ft.Column(
            [form, status, remove, edit, results, defer], tight=True)), actions=[close, send]))

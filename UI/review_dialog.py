"""One review workflow for live rounds, saved cards and offline answers."""
import asyncio
import flet as ft
from UI import theme
from models.link_model import parse_tags


async def save_variant(repo, review, value, tags, is_ai):
    prompt = review["prompt_text"]
    kind = review["card_kind"]
    reverse = review["mode"] == "phr_to_sit"
    return await repo.add_link(
        value if reverse else prompt, prompt if reverse else value, tags=tags, is_ai=is_ai,
        kind="link" if kind in ("quote", "association") else kind)


def show_request(page, text):
    page.show_dialog(ft.AlertDialog(
        title=ft.Text("Запрос к ИИ"),
        content=ft.Container(width=420, content=ft.Text(text or "Запросов ещё не было", selectable=True)),
        scrollable=True, actions=[ft.TextButton("Закрыть", on_click=lambda _: page.pop_dialog())]))


def save_dialog(view, review, value, is_ai=False):
    page = view._page
    tags = ft.TextField(label="Теги через запятую", value=", ".join(review.get("selected_tags" if is_ai else "tags", [])))
    status = ft.Text()
    async def save(e):
        e.control.disabled = True
        if await save_variant(view.repo, review, value, tags.value, is_ai):
            page.pop_dialog()
            if view.on_db_updated:
                await view.on_db_updated()
        else:
            status.value = "Такая запись уже есть в базе"
            e.control.disabled = False
        page.update()
    page.show_dialog(ft.AlertDialog(title=ft.Text("Сохранить в базу"), scrollable=True,
        content=ft.Column([ft.Text(value), tags, status], tight=True),
        actions=[ft.TextButton("Отмена", on_click=lambda _: page.pop_dialog()), ft.FilledButton("Сохранить", on_click=save)]))


def review_dialog(view, review, *, card=False):
    page, repo, ai = view._page, view.repo, view.ai
    answer = review["user_answer"]
    chosen = review.get("selected_tags", review.get("tags", []) if ai.use_tags else [])
    tags = ft.TextField(label="Теги через запятую", value=", ".join(chosen))
    suggestions = ft.Row(scroll=ft.ScrollMode.AUTO)
    context = ft.TextField(label="Дополнительный контекст", multiline=True, max_lines=4,
                           value=review.get("context", ""))
    based = ft.Switch(label="На основе моего ответа", disabled=not bool(answer),
                      value=bool(answer and review.get("build_on_user_answer")))
    hint = ft.Text(size=12, color=theme.ACCENT_CYAN)
    count = ft.Dropdown(label="Вариантов", visible=card, value="4",
                        options=[ft.dropdown.Option(str(n), str(n)) for n in (3, 4, 5)])
    status = ft.Text(size=13)
    results = ft.Column(spacing=8, tight=True)
    send = ft.FilledButton("Отправить")
    close = ft.TextButton("Закрыть", on_click=lambda _: page.pop_dialog())
    form = ft.Column(tight=True)
    remove = ft.TextButton("Снять метку «На разбор»", visible=False)
    defer = ft.TextButton("Разобрать через ИИ позже", visible=not card)
    all_tags = repo.get_all_tags()

    def update(e=None):
        hint.value = ("ИИ оценит ответ и предложит улучшения." if based.value else
                      "С нуля · текущий ответ и эталоны не отправляются.")
        selected = {t.casefold() for t in parse_tags(tags.value)}
        def add(tag):
            tags.value = ", ".join(parse_tags(tags.value) + [tag])
            update(True)
        suggestions.controls = [ft.TextButton(f"+ {t}", on_click=lambda _, v=t: add(v))
                                for t in all_tags if t.casefold() not in selected][:30]
        suggestions.visible = bool(suggestions.controls)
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
            status.value = "Метка снята"
        else:
            prepare()
            await repo.defer(review.copy())
            status.value = "Сохранено в «База → На разбор»"
        if view.on_db_updated:
            await view.on_db_updated()
        page.update()

    async def generate(e):
        if send.disabled:
            return
        request = prepare()
        send.disabled = close.disabled = form.disabled = defer.disabled = True
        status.value = "Жду ответ…"
        results.controls.clear()
        remove.visible = False
        page.update()
        try:
            data = await asyncio.to_thread(ai._post_json_sync, request)
            values = list(dict.fromkeys(x.strip() for x in data["suggested_phrases"] if x.strip()))
            if not values:
                raise ValueError("Нет вариантов. Попробуйте изменить запрос.")
            if based.value:
                results.controls.extend([ft.Text(f"{data['score']}/10 · {data['verdict']}", weight="bold"),
                                         ft.Text(data["feedback"], selectable=True)])
            for value in values:
                results.controls.append(ft.Row([ft.Text(value, expand=True, selectable=True),
                    ft.IconButton(icon=ft.Icons.ADD, tooltip="Сохранить вариант",
                                  on_click=lambda _, v=value, r=review.copy(): save_dialog(view, r, v, True))]))
            if card:
                saved_tags = review["selected_tags"]
                async def save_all(ev):
                    ev.control.disabled = True
                    added = 0
                    for value in reversed(values):
                        added += await save_variant(repo, review, value, saved_tags, True)
                    status.value = f"Добавлено вариантов: {added}"
                    if view.on_db_updated:
                        await view.on_db_updated()
                    page.update()
                results.controls.append(ft.OutlinedButton("Сохранить все", on_click=save_all))
            remove.visible = any(r["id"] == review["id"] for r in repo.pending)
            status.value = "Разбор готов. Снять метку?" if remove.visible else "Готово"
            send.content = "Сгенерировать ещё"
        except Exception as error:
            status.value = str(error)
        finally:
            send.disabled = close.disabled = form.disabled = defer.disabled = False
            page.update()

    send.on_click = generate
    defer.on_click = remove.on_click = mark
    tags.on_change = based.on_change = update
    update()
    form.controls = [ft.Text(review["prompt_text"], weight="bold"),
                     ft.Text(answer, visible=bool(answer)), based, hint, tags, suggestions, context, count,
                     ft.TextButton("Посмотреть запрос", on_click=lambda _: show_request(page, prepare().preview()))]
    page.show_dialog(ft.AlertDialog(modal=True, title=ft.Text("Варианты от ИИ" if card else "Разбор через ИИ"),
        scrollable=True, content=ft.Container(width=420, content=ft.Column(
            [form, status, remove, results, defer], tight=True)), actions=[close, send]))

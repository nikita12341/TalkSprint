"""Shared tag choices for card forms, requests and saved answers."""
import flet as ft

from models.link_model import parse_tags
from UI import theme


class TagEditor(ft.Column):
    def __init__(self, page, available, selected=()):
        super().__init__(tight=True, spacing=5)
        self._page = page
        self.catalog = parse_tags(available)
        self.names = {t.casefold(): t for t in self.catalog}
        self.selected = ft.Row(wrap=True, spacing=5, run_spacing=2)
        self.options = ft.Row(wrap=True, spacing=5, run_spacing=2)
        self.entry = ft.TextField(label="Найти или создать тег", dense=True,
                                  expand=True, text_size=14, on_change=self._search,
                                  on_submit=self._commit)
        self.add = ft.IconButton(icon=ft.Icons.ADD_CIRCLE_OUTLINE, tooltip="Добавить тег",
                                 on_click=self._commit, icon_color=theme.ACCENT_CYAN)
        self.more = ft.TextButton("Ещё теги", on_click=self._more)
        self.controls = [
            ft.Text("Теги", size=13, weight=ft.FontWeight.W_600),
            self.selected, ft.Row([self.entry, self.add], spacing=2), self.options, self.more,
        ]
        self.value = selected

    @property
    def value(self):
        # Saving a typed tag does not require an extra tap on “+”.
        tags = parse_tags(self.chosen + parse_tags(self.entry.value or ""))
        return ", ".join(self.names.get(t.casefold(), t) for t in tags)

    @value.setter
    def value(self, values):
        self.chosen = parse_tags(values)
        self.entry.value = ""
        self.limit = 5
        self._render()

    def _search(self, e):
        self.limit = 5
        self._render()
        self._page.update()

    def _more(self, e):
        self.limit += 12
        self._render()
        self._page.update()

    def _commit(self, e):
        self.value = self.value
        self._page.update()

    def _select(self, tag):
        # Keep complete entries if a comma-separated paste ends in a partial tag.
        before = (self.entry.value or "").rpartition(",")[0]
        self.value = self.chosen + parse_tags(before) + [tag]
        self._page.update()

    def _remove(self, tag):
        self.chosen.remove(tag)
        self._render()
        self._page.update()

    @staticmethod
    def _label(tag):
        return ft.Text("#" + tag, size=12, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                       max_width=155, tooltip=tag)

    def _render(self):
        self.selected.controls = [
            ft.Chip(label=self._label(t), selected=True, show_checkmark=False,
                    delete_icon=ft.Icon(ft.Icons.CLOSE, size=15), delete_icon_tooltip="Убрать тег",
                    on_delete=lambda _, tag=t: self._remove(tag)) for t in self.chosen
        ]
        self.selected.visible = bool(self.chosen)
        query = (self.entry.value or "").split(",")[-1].strip().lstrip("#").casefold()
        self.add.disabled = not bool(parse_tags(self.entry.value or ""))
        used = {t.casefold() for t in self.chosen}
        matches = [t for t in self.catalog if t.casefold() not in used and query in t.casefold()]
        if query:
            matches.sort(key=lambda t: not t.casefold().startswith(query))
        self.options.controls = [
            ft.Chip(label=self._label(t), leading=ft.Icon(ft.Icons.ADD, size=15),
                    on_click=lambda _, tag=t: self._select(tag)) for t in matches[:self.limit]
        ]
        self.options.visible = bool(matches)
        self.more.visible = len(matches) > self.limit
        self.more.content = f"Ещё теги ({len(matches) - self.limit})" if self.more.visible else "Ещё теги"

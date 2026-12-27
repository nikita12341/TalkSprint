import flet as ft
from models.link_model import SituationPhraseLink
from UI import theme

def build_situation_stat_card(situation: str, items: list[SituationPhraseLink], sort_desc: bool) -> ft.Container:
    sit_total_runs = sum(x.practiced_count for x in items)
    phrase_rows = []

    for it in sorted(items, key=lambda x: x.practiced_count, reverse=sort_desc):
        badge = theme.get_status_badge(it.weight)
        markers = ""
        if it.is_reference:
            markers += "⭐ "
        if it.is_ai:
            markers += "🤖 "

        phrase_rows.append(
            ft.Row([
                ft.Text(f"{badge} {markers}{it.phrase}", expand=True, size=13),
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                    bgcolor=ft.Colors.SURFACE_CONTAINER,
                    border_radius=8,
                    content=ft.Text(
                        f"{it.practiced_count} раз",
                        size=12,
                        weight=ft.FontWeight.BOLD,
                        color=theme.ACCENT_CYAN,
                    ),
                ),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        )

    if situation.startswith("📜"):
        header_text = situation
        header_color = theme.ACCENT_AMBER
    elif situation.startswith("❓"):
        header_text = situation
        header_color = theme.ACCENT_CYAN
    else:
        header_text = f"📍 {situation}"
        header_color = theme.ACCENT_BLUE

    return ft.Container(
        padding=12,
        bgcolor=theme.CARD_BG,
        border_radius=10,
        content=ft.Column([
            ft.Row([
                ft.Text(header_text, weight=ft.FontWeight.BOLD, size=14, color=header_color, expand=True),
                ft.Text(f"Всего: {sit_total_runs}", size=12, weight=ft.FontWeight.BOLD, color=theme.ACCENT_AMBER),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Divider(height=4),
            ft.Column(phrase_rows, spacing=6),
        ], spacing=6),
    )

import flet as ft
from UI import theme

def build_status_help_dialog(on_close) -> ft.AlertDialog:
    return ft.AlertDialog(
        title=ft.Text("Правила и статусы тренировки", size=18, weight=ft.FontWeight.BOLD),
        content=ft.Column([
            # Блок 1: Три статуса
            ft.Text("🔥 В фокусе (приоритет: максимальный)", weight=ft.FontWeight.BOLD, color=theme.ACCENT_RED, size=14),
            ft.Text(
                "Сложные фразы, на которых возникла заминка или вышло время. "
                "Выпадают чаще всего, пока ты не доведешь их до автоматизма.",
                size=13
            ),
            ft.Divider(height=6),

            ft.Text("🟡 В процессе (приоритет: средний)", weight=ft.FontWeight.BOLD, color=theme.ACCENT_AMBER, size=14),
            ft.Text(
                "Стартовый статус для всех новых фраз из книги, а также для освоенных фраз, "
                "если ты случайно забыл их на проверке. Выпадают регулярно.",
                size=13
            ),
            ft.Divider(height=6),

            ft.Text("✅ Готово / Освоено (приоритет: редкий)", weight=ft.FontWeight.BOLD, color=theme.ACCENT_GREEN, size=14),
            ft.Text(
                "При весе 1–2 карточка выпадает реже. Вес 3–6 означает «В процессе», "
                "а 7–10 — «В фокусе».",
                size=13
            ),
            ft.Divider(height=10),

            # Блок 2: Как твои действия меняют статус
            ft.Text("⚙️ Как твои оценки меняют статус:", weight=ft.FontWeight.BOLD, color=theme.ACCENT_BLUE, size=14),
            ft.Text("• Кнопка «😎 Легко» — снижает сложность. Вес снижается на 1 до минимума 1.", size=12, color=ft.Colors.GREY_300),
            ft.Text("• Кнопка «😅 Сложно» — повышает приоритет. Вес растёт на 1 до максимума 10.", size=12, color=ft.Colors.GREY_300),
            ft.Text("• Таймер истек без ответа — автоматически повышает приоритет повторения, так как в живом разговоре возникла пауза.", size=12, color=ft.Colors.GREY_300),
            ft.Text("• Защита от повторов — если фильтры и направление допускают другое задание, оно заменит повтор.", size=12, color=ft.Colors.GREY_300),
        ], tight=True, spacing=6, scroll=ft.ScrollMode.AUTO),
        actions=[
            ft.TextButton(content="Понятно", on_click=on_close)
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

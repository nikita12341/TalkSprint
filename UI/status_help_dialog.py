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
                "Фразы, которые ты уверенно вспомнил 2–3 раза подряд. Они не исчезают навсегда, "
                "а выпадают в 5–10 раз реже — для контрольной проверки, чтобы не забывались.",
                size=13
            ),
            ft.Divider(height=10),

            # Блок 2: Как твои действия меняют статус
            ft.Text("⚙️ Как твои оценки меняют статус:", weight=ft.FontWeight.BOLD, color=theme.ACCENT_BLUE, size=14),
            ft.Text("• Кнопка «😎 Легко» — снижает сложность. Новая фраза переходит в «✅ Готово» за 2 уверенных ответа подряд.", size=12, color=ft.Colors.GREY_300),
            ft.Text("• Кнопка «😅 Сложно» — повышает приоритет. Если фраза была в «✅ Готово», она вернется в «🟡 В процессе» (а при повторной ошибке — в «🔥 В фокусе»).", size=12, color=ft.Colors.GREY_300),
            ft.Text("• Таймер истек без ответа — автоматически повышает приоритет повторения, так как в живом разговоре возникла пауза.", size=12, color=ft.Colors.GREY_300),
            ft.Text("• Защита от повторов — алгоритм никогда не дает одно и то же задание два раза подряд (если в базе больше одной записи).", size=12, color=ft.Colors.GREY_300),
        ], tight=True, spacing=6, scroll=ft.ScrollMode.AUTO),
        actions=[
            ft.TextButton(content="Понятно", on_click=on_close)
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

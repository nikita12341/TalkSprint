import flet as ft

CARD_BG = ft.Colors.SURFACE_CONTAINER_HIGHEST
ACCENT_BLUE = ft.Colors.BLUE_200
ACCENT_CYAN = ft.Colors.CYAN_200
ACCENT_GREEN = ft.Colors.GREEN_400
ACCENT_RED = ft.Colors.RED_400
ACCENT_AMBER = ft.Colors.AMBER

def get_status_code(weight: int) -> str:
    if weight >= 7:
        return "hard"
    elif weight <= 2:
        return "easy"
    return "mid"

def get_status_badge(weight: int) -> str:
    code = get_status_code(weight)
    if code == "hard":
        return "🔥"
    elif code == "easy":
        return "✅"
    return "🟡"

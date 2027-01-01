import flet as ft
from Storage.repository import LinkRepository
from core.game_engine import GameEngine
from core.notification_service import NotificationService
from core.ai_service import GeminiService
from UI.trainer_view import TrainerView
from UI.database_view import DatabaseView
from UI.stats_view import StatsView
from UI.settings_view import SettingsView

async def main(page: ft.Page):
    page.title = "TalkSprint"
    page.theme_mode = ft.ThemeMode.DARK
    page.padding = 16

    repo = LinkRepository()
    await repo.load()

    engine = GameEngine(repo)
    ai_service = GeminiService()

    trainer_view = None
    db_view = None
    stats_view = StatsView(page, repo)

    async def refresh_active_views():
        # Перерисовываем только видимые вкладки, чтобы 10 000+ карточек не тормозили тренажёр
        if db_view is not None and db_view.visible:
            db_view.render()
        if stats_view.visible:
            await stats_view.render()
        if trainer_view is not None:
            trainer_view.refresh_tags()
            await trainer_view.refresh_activity_badge()

    db_view = DatabaseView(page, repo, ai_service, on_db_updated=refresh_active_views)
    trainer_view = TrainerView(page, engine, repo, ai_service, on_db_updated=refresh_active_views)

    async def on_notification_tap(e):
        if repo.load_error:
            return
        if settings_view.visible:
            await settings_view._on_save_ai()
        page.navigation_bar.selected_index = 0
        trainer_view.visible = True
        db_view.visible = False
        stats_view.visible = False
        settings_view.visible = False
        page.update()
        await trainer_view.start_round()

    notifier = NotificationService(page, on_tap_callback=on_notification_tap)
    settings_view = SettingsView(page, repo, notifier, ai_service, on_db_updated=refresh_active_views)

    page.on_app_lifecycle_state_change = settings_view.on_resume

    async def on_nav_change(e):
        idx = int(e.control.selected_index)
        if repo.load_error:
            page.navigation_bar.selected_index = 3
            await settings_view._on_open_import_dialog(e)
            return
        if settings_view.visible and idx != 3:
            await settings_view._on_save_ai()
        if idx != 0 and (trainer_view.running or trainer_view.primary_btn.disabled):
            trainer_view._reset_round_ui()
        trainer_view.visible = (idx == 0)
        db_view.visible = (idx == 1)
        stats_view.visible = (idx == 2)
        settings_view.visible = (idx == 3)
        if idx == 0:
            trainer_view.refresh_tags()
            await trainer_view.refresh_activity_badge()
        elif idx == 1:
            db_view.render(reset_limit=True)
        elif idx == 2:
            await stats_view.render(reset_limit=True)
        page.update()

    page.navigation_bar = ft.NavigationBar(
        destinations=[
            ft.NavigationBarDestination(icon=ft.Icons.SPORTS_ESPORTS, label="Тренажер"),
            ft.NavigationBarDestination(icon=ft.Icons.ACCOUNT_TREE, label="База"),
            ft.NavigationBarDestination(icon=ft.Icons.BAR_CHART, label="Статистика"),
            ft.NavigationBarDestination(icon=ft.Icons.SETTINGS, label="Настройки"),
        ],
        on_change=on_nav_change,
    )

    trainer_view.refresh_tags()
    await trainer_view.load_timer_setting()
    await trainer_view.refresh_activity_badge()

    page.add(
        ft.SafeArea(
            content=ft.Column([trainer_view, db_view, stats_view, settings_view], expand=True),
            expand=True,
        )
    )

    await settings_view.load_and_apply()
    if repo.load_error:
        page.navigation_bar.selected_index = 3
        trainer_view.visible = False
        settings_view.visible = True
        async def recover(e):
            raw = await repo.prefs.get("links_before_v4")
            if raw:
                ok, msg = await repo.import_from_json(raw)
                if ok:
                    page.pop_dialog()
                settings_view._set_backup_status(msg, ft.Colors.AMBER)
                page.update()
        page.show_dialog(ft.AlertDialog(title=ft.Text("Восстановление базы"),
            content=ft.Text(repo.load_error + " Импортируйте резервную копию в настройках."),
            actions=[ft.TextButton("До обновления", visible=bool(await repo.prefs.get("links_before_v4")), on_click=recover),
                     ft.TextButton("К настройкам", on_click=lambda _: page.pop_dialog())]))
    page.update()

if __name__ == "__main__":
    ft.run(main)

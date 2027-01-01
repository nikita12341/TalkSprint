import random
from datetime import timedelta
import flet as ft
import flet_notifications as ftn
from models.link_model import SituationPhraseLink


class NotificationService:
    def __init__(self, page: ft.Page, on_tap_callback=None):
        self.page = page
        self.notifications = ftn.Notifications(on_tap=on_tap_callback)

    async def _ensure_permission(self) -> tuple[bool, str]:
        if self.page.platform in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS):
            try:
                granted = await self.notifications.request_permissions()
                if not granted:
                    return False, "PERMISSION_DENIED"
            except Exception as ex:
                return False, f"Ошибка прав: {ex}"
        return True, ""

    async def open_settings(self, exact=False):
        if exact and self.page.platform == ft.PagePlatform.ANDROID:
            await self.notifications.request_exact_alarm_permission()
        else:
            await self.notifications.open_settings()

    async def test_in_minute(self, links, with_phrase):
        ok, err = await self._ensure_permission()
        if not ok:
            return ok, err
        title, body = self._build_content(links, with_phrase, True)
        try:
            await self.notifications.schedule(id=103, when=timedelta(minutes=1),
                                              title=title, body=body, payload="test_sprint")
            return True, ""
        except Exception as error:
            return False, str(error)

    def _build_content(self, links: list[SituationPhraseLink], with_phrase: bool, is_test: bool = False) -> tuple[
        str, str]:
        links = [x for x in links if not x.is_draft]
        if with_phrase and links:
            pool = sorted(links, key=lambda x: x.weight, reverse=True)[:5] if not is_test else links
            chosen = random.choice(pool)
            k = getattr(chosen, "kind", "link")
            if k == "quote" or not chosen.situation.strip():
                return "📜 Цитата дня TalkSprint", f"«{chosen.phrase}»"
            if k == "qa":
                return "❓ Вопрос дня TalkSprint", f"Вопрос: «{chosen.situation}»\nОтвет: «{chosen.phrase}»"
            return "🗣️ Мини-разминка TalkSprint", f"Ситуация: «{chosen.situation}»\nФраза: «{chosen.phrase}»"

        title = "⚡ TalkSprint: время тренировки!"
        body = "Зайди на 2 минуты, чтобы закрепить"
        return title, body

    async def enable_daily_reminder(
        self,
        links: list[SituationPhraseLink],
        hours_delay: int = 24,
        with_phrase: bool = False,
        *, ensure_only: bool = False,
    ) -> tuple[bool, str]:
        ok, err = await self._ensure_permission()
        if not ok:
            return False, err

        try:
            if ensure_only and any(x.id == 101 for x in await self.notifications.get_pending()):
                return True, ""
            title, body = self._build_content(links, with_phrase=with_phrase)
            if self.page.platform not in (ft.PagePlatform.ANDROID, ft.PagePlatform.IOS, ft.PagePlatform.MACOS):
                await self.notifications.schedule(id=101, when=timedelta(hours=hours_delay),
                                                  title=title, body=body, payload="daily_sprint")
                return True, "На этой платформе запланировано одно напоминание."
            await self.notifications.periodically_show(
                id=101, repeat_interval=ft.Duration(hours=hours_delay),
                title=title, body=body, payload="daily_sprint",
            )
            return True, ""
        except Exception as ex:
            err_low = str(ex).lower()
            if "exact_alarm" in err_low or "permitted" in err_low:
                return False, "EXACT_ALARM_DENIED"
            return False, f"Не удалось запланировать: {ex}"

    async def send_test_notification(
        self,
        links: list[SituationPhraseLink],
        with_phrase: bool = False,
    ) -> tuple[bool, str]:
        ok, err = await self._ensure_permission()
        if not ok:
            return False, err

        try:
            title, body = self._build_content(links, with_phrase=with_phrase, is_test=True)
            await self.notifications.show(
                id=102,
                title=title,
                body=body,
                payload="instant_sprint",
            )
            return True, ""
        except Exception as ex:
            return False, f"Ошибка отправки: {ex}"

    async def disable_reminders(self):
        try:
            await self.notifications.cancel(id=101)
        except Exception:
            pass

import asyncio
import json
import unittest
from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import flet as ft

from core.ai_service import GeminiService
from core.game_engine import GameEngine
from core.notification_service import NotificationService
from models.link_model import SituationPhraseLink
from Storage.repository import LinkRepository
from UI.database_view import DatabaseView
from UI.stats_view import StatsView
from UI.trainer_view import TrainerView


class FakePrefs:
    def __init__(self):
        self.store: dict[str, str] = {}

    async def get(self, key: str):
        return self.store.get(key)

    async def set(self, key: str, value: str):
        self.store[key] = value


def make_mock_page() -> MagicMock:
    page = MagicMock(spec=ft.Page)
    page.platform = ft.PagePlatform.ANDROID
    page.update = MagicMock()
    page.show_dialog = MagicMock()
    page.pop_dialog = MagicMock()
    page.launch_url = AsyncMock()

    def run_task_side_effect(coro_fn, *args, **kwargs):
        coro = coro_fn(*args, **kwargs)
        try:
            loop = asyncio.get_running_loop()
            return loop.create_task(coro)
        except RuntimeError:
            coro.close()
            return MagicMock()

    page.run_task = MagicMock(side_effect=run_task_side_effect)
    return page


class TestModelsAndRepository(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.repo = LinkRepository()
        self.repo.prefs = FakePrefs()
        self.repo.links = []

    async def test_model_serialization_and_kind_detection(self):
        quote = SituationPhraseLink.from_dict({"phrase": "Тише едешь — дальше будешь", "tags": ["#мудрость"]})
        self.assertEqual(quote.kind, "quote")
        self.assertEqual(quote.tags, ["мудрость"])

        qa = SituationPhraseLink(situation="Как дела?", phrase="Лучше всех!", kind="qa", is_reference=True)
        restored = SituationPhraseLink.from_dict(qa.to_dict())
        self.assertEqual(restored.kind, "qa")
        self.assertTrue(restored.is_reference)

    async def test_add_update_duplicate_and_restore(self):
        ok1 = await self.repo.add_link("В лифте", "Привет!", tags="смолток, #Лифт", kind="link")
        self.assertTrue(ok1)
        self.assertEqual(self.repo.links[0].tags, ["смолток", "Лифт"])

        # Дубликат того же типа отклоняется
        ok_dup = await self.repo.add_link("в лифте", "привет!", kind="link")
        self.assertFalse(ok_dup)

        # Тот же текст, но другой kind ('qa') разрешён
        ok_qa = await self.repo.add_link("В лифте", "Привет!", kind="qa")
        self.assertTrue(ok_qa)

        target = self.repo.links[0]
        idx = await self.repo.remove_link(target)
        self.assertEqual(idx, 0)
        self.assertEqual(len(self.repo.links), 1)

        restored = await self.repo.restore_link(target, idx)
        self.assertTrue(restored)
        self.assertEqual(len(self.repo.links), 2)

    async def test_adjust_weight_respects_kind_and_tag_filter(self):
        await self.repo.add_link("Спор", "Вариант А", tags=["работа"], kind="link")
        await self.repo.add_link("Спор", "Вариант Б", tags=["юмор"], kind="link")
        await self.repo.add_link("Спор", "Вопрос Спор", tags=["работа"], kind="qa")

        await self.repo.adjust_weight("sit_to_phr", "Спор", delta=-2, kind_filter="link", tag_filter="работа")

        by_phrase = {x.phrase: x for x in self.repo.links}
        self.assertEqual(by_phrase["Вариант А"].weight, 4)
        self.assertEqual(by_phrase["Вариант А"].practiced_count, 1)
        # Вариант Б с другим тегом не затронут
        self.assertEqual(by_phrase["Вариант Б"].weight, 6)
        self.assertEqual(by_phrase["Вариант Б"].practiced_count, 0)
        # Карточка другого типа ('qa') не затронута
        self.assertEqual(by_phrase["Вопрос Спор"].weight, 6)

    async def test_streak_and_export_import_json(self):
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        await self.repo.prefs.set("stat_last_date", yesterday)
        await self.repo.prefs.set("stat_streak", "4")
        await self.repo.prefs.set("stat_best_score", "120")
        await self.repo.prefs.set("stat_today_count", "9")

        stats = await self.repo.record_practice(current_session_score=150)
        self.assertEqual(stats["streak"], 5)
        self.assertEqual(stats["today_count"], 1)
        self.assertEqual(stats["best_score"], 150)

        await self.repo.add_link("Ситуация 1", "Фраза 1", tags=["тест"], is_reference=True)
        exported = await self.repo.export_to_json()
        parsed = json.loads(exported)
        self.assertEqual(parsed["stats"]["streak"], 5)

        repo2 = LinkRepository()
        repo2.prefs = FakePrefs()
        ok, msg = await repo2.import_from_json(exported)
        self.assertTrue(ok, msg)
        self.assertEqual(len(repo2.links), 1)
        act2 = await repo2.get_activity_stats()
        self.assertEqual(act2["streak"], 5)
        self.assertEqual(act2["best_score"], 150)


class TestGameEngine(unittest.TestCase):
    def setUp(self):
        self.repo = LinkRepository()
        self.repo.links = [
            SituationPhraseLink("Ситуация 1", "Фраза 1", weight=8, practiced_count=1, tags=["юмор"], is_reference=True, kind="link"),
            SituationPhraseLink("Ситуация 1", "Фраза 2", weight=5, practiced_count=0, tags=["работа"], is_reference=False, kind="link"),
            SituationPhraseLink("Вопрос 1", "Ответ 1", weight=6, practiced_count=2, tags=["юмор"], kind="qa"),
            SituationPhraseLink("", "Цитата 1", weight=5, practiced_count=0, tags=["мысли"], kind="quote"),
        ]
        self.engine = GameEngine(self.repo)

    def test_quote_excluded_in_sit_to_phr(self):
        self.engine.set_mode("sit_to_phr")
        self.engine.set_kind_filter("quote")
        self.assertIsNone(self.engine.next_round())

        self.engine.set_mode("phr_to_sit")
        prompt = self.engine.next_round()
        self.assertEqual(prompt, "Цитата 1")
        self.assertEqual(self.engine.get_current_kind(), "quote")

    def test_tag_filter_scopes_variants(self):
        self.engine.set_mode("sit_to_phr")
        self.engine.set_tag("юмор")
        self.engine.set_kind_filter("link")
        prompt = self.engine.next_round()
        self.assertEqual(prompt, "Ситуация 1")

        refs, customs = self.engine.get_categorized_variants()
        self.assertEqual(refs, ["Фраза 1"])
        self.assertEqual(customs, [])


class TestServicesAndViews(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.page = make_mock_page()
        self.repo = LinkRepository()
        self.repo.prefs = FakePrefs()
        self.repo.links = []
        self.ai = GeminiService(api_key="test_key")

    async def test_ai_service_evaluate_and_generate(self):
        mock_eval_resp = {
            "score": 9,
            "verdict": "Отличный панчлайн",
            "feedback": "Хорошая самоирония.",
            "suggested_phrases": ["Вариант 1", "Вариант 2", "Вариант 3"],
        }
        with patch.object(self.ai, "_post_json_sync", return_value=mock_eval_resp):
            res = await self.ai.evaluate_answer(
                prompt_text="Почему опоздал?",
                user_answer="Пробки даже в коридоре.",
                tags=["юмор"],
                build_on_user_answer=True,
            )
            self.assertEqual(res["score"], 9)
            self.assertTrue(res["humor_mode"])
            self.assertEqual(len(res["suggested_phrases"]), 3)

        mock_cards_resp = {
            "cards": [
                {"situation": "Игнорируют", "phrase": "Цитата", "tags": ["жизнь"]},
            ]
        }
        with patch.object(self.ai, "_post_json_sync", return_value=mock_cards_resp):
            quotes = await self.ai.generate_cards("Мотивация", count=1, card_kind="quote")
            self.assertEqual(len(quotes), 1)
            self.assertEqual(quotes[0]["situation"], "")
            self.assertEqual(quotes[0]["kind"], "quote")

    async def test_notification_service_schedule_and_test(self):
        notifier = NotificationService(self.page)
        notifier.notifications.request_permissions = AsyncMock(return_value=True)
        notifier.notifications.cancel = AsyncMock()
        notifier.notifications.schedule = AsyncMock()
        notifier.notifications.show = AsyncMock()

        card = SituationPhraseLink("", "Действуй!", kind="quote")
        ok, err = await notifier.enable_daily_reminder([card], hours_delay=12, with_phrase=True)
        self.assertTrue(ok, err)
        notifier.notifications.schedule.assert_awaited_once()

        ok_test, err_test = await notifier.send_test_notification([card], with_phrase=True)
        self.assertTrue(ok_test, err_test)
        notifier.notifications.show.assert_awaited_once()

    async def test_database_view_group_pagination_no_split(self):
        # Создаём 45 карточек с одной и той же ситуацией (больше PAGE_SIZE = 40)
        for i in range(45):
            await self.repo.add_link("Общая ситуация", f"Фраза #{i}", kind="link")

        db_view = DatabaseView(self.page, self.repo, self.ai)
        db_view.render(reset_limit=True)

        # Вся группа из 45 карточек должна отрисоваться целиком в 1 контейнере без кнопки «Показать ещё»
        self.assertEqual(len(db_view.db_list_view.controls), 1)

    async def test_stats_view_pagination_and_counters(self):
        for i in range(55):
            await self.repo.add_link(f"Сит {i}", f"Фраза {i}", kind="link")
        stats_view = StatsView(self.page, self.repo)
        await stats_view.render(reset_limit=True)

        # 50 карточек + 1 кнопка «Показать ещё»
        self.assertEqual(len(stats_view.detailed_list.controls), 51)
        self.assertEqual(stats_view.kinds_breakdown_text.value, "📍 Связок: 55  •  ❓ Вопросов: 0  •  📜 Цитат: 0")

    async def test_trainer_view_double_finish_guard_and_use_tags(self):
        await self.repo.add_link("Опоздал на встречу", "Время — понятие относительное.", tags=["работа"], kind="link")
        engine = GameEngine(self.repo)
        engine.set_tag("юмор")
        self.repo.links[0].tags.append("юмор")

        trainer = TrainerView(self.page, engine, self.repo, self.ai)
        trainer.round_duration = 0
        await trainer.start_round()
        self.assertTrue(trainer.running)

        trainer.answer_input.value = "Мой ответ"
        # Двойной вызов _finish_round должен начислить очки только один раз
        await trainer._finish_round(timed_out=False)
        await trainer._finish_round(timed_out=False)

        self.assertEqual(engine.score, 10)
        act = await self.repo.get_activity_stats()
        self.assertEqual(act["today_count"], 1)

        # Проверяем, что при ai.use_tags = False выбранный в тренажёре тег не подмешивается в evaluate_answer
        self.ai.use_tags = False
        captured_tags = []

        async def fake_eval(**kwargs):
            captured_tags.extend(kwargs.get("tags", []))
            return {"score": 8, "verdict": "Ок", "feedback": "Норм", "suggested_phrases": [], "humor_mode": False}

        with patch.object(self.ai, "evaluate_answer", side_effect=fake_eval):
            container = ft.Container()
            await trainer._load_ai_feedback(container, "Мой ответ")
            self.assertEqual(sorted(captured_tags), ["работа", "юмор"])


if __name__ == "__main__":
    unittest.main()

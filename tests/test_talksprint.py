import json
import unittest
import urllib.error
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from models.link_model import SituationPhraseLink
from Storage.repository import LinkRepository
from core.game_engine import GameEngine
from core.ai_service import GeminiService
from core.notification_service import NotificationService
from UI import theme
from UI.database_view import DatabaseView
from UI.stats_view import StatsView


class FakeSharedPreferences:
    """In-memory замена ft.SharedPreferences для изолированных тестов."""

    def __init__(self):
        self._store: dict[str, str] = {}

    async def get(self, key: str):
        return self._store.get(key)

    async def set(self, key: str, value: str):
        self._store[key] = value


class TestLinkModel(unittest.TestCase):
    def test_serialization_and_migration(self):
        link = SituationPhraseLink(
            situation="Спор на встрече",
            phrase="Давайте сверим факты",
            weight=7,
            practiced_count=3,
            tags=["переговоры", "работа"],
            is_ai=True,
            is_reference=True,
            kind="link",
        )
        restored = SituationPhraseLink.from_dict(link.to_dict())
        self.assertEqual(link, restored)
        self.assertEqual(restored.tags, ["переговоры", "работа"])
        self.assertTrue(restored.is_ai)
        self.assertTrue(restored.is_reference)

    def test_legacy_dict_migration(self):
        old_data = {
            "situation": "Очередь",
            "phrase": "Ничего страшного",
            "tag": "#смолток",
        }
        migrated = SituationPhraseLink.from_dict(old_data)
        self.assertEqual(migrated.kind, "link")
        self.assertEqual(migrated.tags, ["смолток"])

        old_quote = {"situation": "", "phrase": "Знание — сила"}
        migrated_q = SituationPhraseLink.from_dict(old_quote)
        self.assertEqual(migrated_q.kind, "quote")


class TestRepository(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.repo = LinkRepository()
        self.repo.prefs = FakeSharedPreferences()
        self.repo.links = []

    async def test_add_all_three_kinds_and_prevent_duplicates(self):
        ok_link = await self.repo.add_link("Встреча", "Рад видеть", tags="#привет, #привет, смолток", kind="link")
        self.assertTrue(ok_link)
        self.assertEqual(self.repo.links[0].tags, ["привет", "смолток"])

        dup_link = await self.repo.add_link("встреча", "рад видеть", kind="link")
        self.assertFalse(dup_link)

        ok_qa = await self.repo.add_link("Встреча", "Рад видеть", kind="qa")
        self.assertTrue(ok_qa)

        ok_quote = await self.repo.add_link("", "Дорогу осилит идущий", tags="мудрость", kind="quote")
        self.assertTrue(ok_quote)
        self.assertEqual(self.repo.links[0].situation, "")
        self.assertEqual(self.repo.links[0].kind, "quote")

        bad_link = await self.repo.add_link("", "Фраза без ситуации", kind="link")
        self.assertFalse(bad_link)

    async def test_update_and_quote_to_link_conversion(self):
        await self.repo.add_link("", "Цитата без контекста", kind="quote")
        quote_item = self.repo.links[0]

        updated = await self.repo.update_link(quote_item, "Когда трудно начать", "Цитата без контекста", "мотивация", True)
        self.assertTrue(updated)
        self.assertEqual(quote_item.kind, "link")
        self.assertEqual(quote_item.situation, "Когда трудно начать")
        self.assertTrue(quote_item.is_reference)

    async def test_rename_situation_merges_duplicates(self):
        await self.repo.add_link("Старая ситуация", "Фраза 1", tags="тег1", kind="link")
        await self.repo.add_link("Новая ситуация", "Фраза 1", tags="тег2", is_reference=True, kind="link")
        self.repo.links[1].practiced_count = 4

        await self.repo.rename_situation("Старая ситуация", "Новая ситуация", kind="link")
        self.assertEqual(len(self.repo.links), 1)
        merged = self.repo.links[0]
        self.assertEqual(merged.situation, "Новая ситуация")
        self.assertEqual(merged.practiced_count, 4)
        self.assertTrue(merged.is_reference)
        self.assertEqual(set(merged.tags), {"тег1", "тег2"})

    async def test_remove_and_restore(self):
        await self.repo.add_link("Сит 1", "Фр 1")
        await self.repo.add_link("Сит 2", "Фр 2")
        target = self.repo.links[1]

        idx = await self.repo.remove_link(target)
        self.assertEqual(idx, 1)
        self.assertEqual(len(self.repo.links), 1)

        restored = await self.repo.restore_link(target, idx)
        self.assertTrue(restored)
        self.assertEqual(len(self.repo.links), 2)
        self.assertIs(self.repo.links[1], target)

    async def test_export_and_import_v3(self):
        await self.repo.add_link("Сит А", "Фр А", tags="работа", is_reference=True, kind="link")
        await self.repo.add_link("Вопрос Б?", "Ответ Б", tags="интервью", kind="qa")
        await self.repo.add_link("", "Цитата В", tags="Сенека", kind="quote")
        await self.repo.record_practice(current_session_score=45)

        exported_json = await self.repo.export_to_json()
        payload = json.loads(exported_json)
        self.assertEqual(payload["version"], 3)
        self.assertEqual(len(payload["links"]), 3)

        repo2 = LinkRepository()
        repo2.prefs = FakeSharedPreferences()
        ok, msg = await repo2.import_from_json(exported_json)
        self.assertTrue(ok)
        self.assertIn("Добавлено новых: 3", msg)
        self.assertEqual(len(repo2.links), 3)

        act2 = await repo2.get_activity_stats()
        self.assertEqual(act2["best_score"], 45)
        self.assertEqual(act2["streak"], 1)

        ok_again, msg_again = await repo2.import_from_json(exported_json)
        self.assertTrue(ok_again)
        self.assertIn("Добавлено новых: 0, обновлено: 3", msg_again)
        self.assertEqual(len(repo2.links), 3)

    async def test_streak_logic(self):
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        await self.repo.prefs.set("stat_last_date", yesterday)
        await self.repo.prefs.set("stat_streak", "5")
        await self.repo.prefs.set("stat_today_count", "8")

        act = await self.repo.get_activity_stats()
        self.assertEqual(act["streak"], 5)
        self.assertEqual(act["today_count"], 0)

        updated = await self.repo.record_practice(current_session_score=20)
        self.assertEqual(updated["streak"], 6)
        self.assertEqual(updated["today_count"], 1)
        self.assertEqual(updated["best_score"], 20)


class TestGameEngine(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.repo = LinkRepository()
        self.repo.prefs = FakeSharedPreferences()
        self.repo.links = [
            SituationPhraseLink("Ситуация 1", "Фраза 1", weight=8, practiced_count=1, tags=["смолток"], is_reference=True, kind="link"),
            SituationPhraseLink("Ситуация 1", "Фраза 1 запасная", weight=5, practiced_count=0, tags=["смолток"], is_reference=False, kind="link"),
            SituationPhraseLink("Какой твой главный навык?", "Системное мышление", weight=6, practiced_count=0, tags=["работа"], kind="qa"),
            SituationPhraseLink("", "Мы есть то, что делаем постоянно", weight=7, practiced_count=0, tags=["Аристотель"], kind="quote"),
        ]
        self.engine = GameEngine(self.repo)

    async def test_quotes_excluded_in_sit_to_phr_mode(self):
        self.engine.set_mode("sit_to_phr")
        for _ in range(25):
            prompt = self.engine.next_round()
            self.assertIsNotNone(prompt)
            self.assertNotEqual(prompt, "")
            self.assertNotEqual(self.engine.get_current_kind(), "quote")

    async def test_quotes_included_in_phr_to_sit_mode(self):
        self.engine.set_mode("phr_to_sit")
        self.engine.set_kind_filter("quote")
        prompt = self.engine.next_round()
        self.assertEqual(prompt, "Мы есть то, что делаем постоянно")
        self.assertEqual(self.engine.get_current_kind(), "quote")

    async def test_qa_mode_and_variants(self):
        self.engine.set_mode("sit_to_phr")
        self.engine.set_kind_filter("qa")
        prompt = self.engine.next_round()
        self.assertEqual(prompt, "Какой твой главный навык?")
        self.assertEqual(self.engine.get_current_kind(), "qa")
        self.assertEqual(self.engine.get_matching_variants(), ["Системное мышление"])

    async def test_no_consecutive_repeats(self):
        self.engine.set_mode("sit_to_phr")
        self.engine.set_kind_filter("all")
        prev = self.engine.next_round()
        for _ in range(15):
            nxt = self.engine.next_round()
            self.assertNotEqual(nxt, prev)
            prev = nxt

    async def test_points_and_weight_updates(self):
        self.engine.set_duration(15)
        pts_fast = self.engine.calculate_points(time_left=12, timed_out=False)
        self.assertEqual(pts_fast, 22)

        pts_timeout = self.engine.calculate_points(time_left=0, timed_out=True)
        self.assertEqual(pts_timeout, 10)
        self.assertEqual(self.engine.score, 32)

        await self.repo.adjust_weight("sit_to_phr", "Ситуация 1", +3)
        self.assertEqual(self.repo.links[0].weight, 10)
        self.assertEqual(theme.get_status_code(self.repo.links[0].weight), "hard")


class TestNotificationAndAIService(unittest.IsolatedAsyncioTestCase):
    def test_notification_content_for_all_kinds(self):
        fake_page = MagicMock()
        svc = NotificationService(fake_page)

        q_item = [SituationPhraseLink("", "Краткость — сестра таланта", kind="quote")]
        title_q, body_q = svc._build_content(q_item, with_phrase=True, is_test=True)
        self.assertIn("Цитата", title_q)
        self.assertEqual(body_q, "«Краткость — сестра таланта»")

        qa_item = [SituationPhraseLink("Зачем учить Python?", "Для автоматизации", kind="qa")]
        title_qa, body_qa = svc._build_content(qa_item, with_phrase=True, is_test=True)
        self.assertIn("Вопрос", title_qa)
        self.assertIn("Вопрос: «Зачем учить Python?»", body_qa)

    async def test_ai_service_evaluate_and_generate_mocked(self):
        ai = GeminiService()
        ai.configure(api_key="AIzaSyFakeKeyForUnitTest12345", suggestions_count=2)
        self.assertTrue(ai.is_configured)

        fake_eval_json = json.dumps({
            "feedback": "Отличная подача и уверенный тон.",
            "suggestions": ["Вариант раз", "Вариант два", "Лишний третий"],
        }, ensure_ascii=False)

        with patch.object(ai, "_post_sync", return_value=fake_eval_json) as mock_post:
            res = await ai.evaluate_answer(
                mode="sit_to_phr",
                prompt_text="Сложный вопрос на интервью",
                user_answer="Мой ответ",
                reference_variants=["Эталон"],
                tags=["работа"],
                card_kind="qa",
            )
            self.assertEqual(res["feedback"], "Отличная подача и уверенный тон.")
            self.assertEqual(res["suggestions"], ["Вариант раз", "Вариант два"])
            called_prompt = mock_post.call_args[0][0]
            self.assertIn("ВОПРОС — ОТВЕТ", called_prompt)
            self.assertIn("Эталон", called_prompt)
            self.assertIn("#работа", called_prompt)

        fake_gen_json = json.dumps([
            {"situation": "", "phrase": "Спеши медленно", "tags": ["Август"]}
        ], ensure_ascii=False)

        with patch.object(ai, "_post_sync", return_value=fake_gen_json):
            cards = await ai.generate_cards("Античность", count=1, card_kind="quote")
            self.assertEqual(len(cards), 1)
            self.assertEqual(cards[0]["phrase"], "Спеши медленно")


class TestEdgeCasesRepository(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.repo = LinkRepository()
        self.repo.prefs = FakeSharedPreferences()
        self.repo.links = []

    async def test_corrupted_storage_falls_back_to_defaults(self):
        await self.repo.prefs.set("my_links", "{not valid json!!!")
        await self.repo.load()
        self.assertGreater(len(self.repo.links), 0)

    async def test_import_invalid_and_legacy_json(self):
        ok_empty, _ = await self.repo.import_from_json("   ")
        self.assertFalse(ok_empty)

        ok_bad, _ = await self.repo.import_from_json("[]invalid")
        self.assertFalse(ok_bad)

        legacy_list = json.dumps([
            {"situation": "Старая ситуация", "phrase": "Старая фраза", "tag": "книга1"},
            {"situation": "", "phrase": "Старая цитата без типа"},
        ], ensure_ascii=False)
        ok_leg, msg = await self.repo.import_from_json(legacy_list)
        self.assertTrue(ok_leg)
        self.assertIn("Добавлено новых: 2", msg)
        kinds = {item.phrase: item.kind for item in self.repo.links}
        self.assertEqual(kinds["Старая фраза"], "link")
        self.assertEqual(kinds["Старая цитата без типа"], "quote")

    async def test_streak_resets_after_missed_day(self):
        two_days_ago = (date.today() - timedelta(days=2)).isoformat()
        await self.repo.prefs.set("stat_last_date", two_days_ago)
        await self.repo.prefs.set("stat_streak", "12")
        await self.repo.prefs.set("stat_today_count", "5")

        act = await self.repo.get_activity_stats()
        self.assertEqual(act["streak"], 0)
        self.assertEqual(act["today_count"], 0)

    async def test_convert_link_to_quote_clears_situation(self):
        await self.repo.add_link("Временная ситуация", "Сильная мысль", kind="link")
        item = self.repo.links[0]

        ok = await self.repo.update_link(item, "Временная ситуация", "Сильная мысль", new_kind="quote")
        self.assertTrue(ok)
        self.assertEqual(item.kind, "quote")
        self.assertEqual(item.situation, "")

    async def test_weight_adjustment_for_quote_in_reverse_mode(self):
        await self.repo.add_link("", "Цитата для тренировки", kind="quote")
        q_item = self.repo.links[0]
        start_weight = q_item.weight

        await self.repo.adjust_weight("sit_to_phr", "", +3)
        self.assertEqual(q_item.weight, start_weight)

        await self.repo.adjust_weight("phr_to_sit", "Цитата для тренировки", -2)
        self.assertEqual(q_item.weight, start_weight - 2)
        self.assertEqual(q_item.practiced_count, 1)


class TestEdgeCasesGameEngine(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.repo = LinkRepository()
        self.repo.prefs = FakeSharedPreferences()
        self.repo.links = [
            SituationPhraseLink("Сит 1", "Фр эталон", weight=5, practiced_count=1, tags=["тема1"], is_reference=True, kind="link"),
            SituationPhraseLink("Сит 1", "Фр своя", weight=5, practiced_count=0, tags=["тема1"], is_reference=False, kind="link"),
            SituationPhraseLink("", "Одинокая цитата", weight=5, practiced_count=0, tags=["тема2"], kind="quote"),
        ]
        self.engine = GameEngine(self.repo)

    async def test_empty_pool_returns_none(self):
        self.engine.set_tag("несуществующий_тег")
        self.assertIsNone(self.engine.next_round())

    async def test_categorized_variants_separation(self):
        self.engine.set_mode("sit_to_phr")
        self.engine.current_prompt = "Сит 1"
        refs, customs = self.engine.get_categorized_variants()
        self.assertEqual(refs, ["Фр эталон"])
        self.assertEqual(customs, ["Фр своя"])

    async def test_infinite_timer_gives_fixed_10_points(self):
        self.engine.set_duration(0)
        pts = self.engine.calculate_points(time_left=0, timed_out=False)
        self.assertEqual(pts, 10)


class TestEdgeCasesAIAndUI(unittest.IsolatedAsyncioTestCase):
    async def test_ai_sparring_and_error_handling(self):
        ai = GeminiService()
        ai.configure(api_key="AIzaSyFakeKeyForUnitTest12345", coach_style="strict", custom_prompt="Без воды")

        with patch.object(ai, "_post_sync", return_value="Звучит неубедительно, докажи.") as mock_chat:
            reply = await ai.continue_sparring(
                situation="Просишь повышение",
                persona_name="😒 Скептик",
                persona_desc="сомневается",
                history=[("user", "Я хочу обсудить зарплату")],
                is_final_turn=False,
            )
            self.assertEqual(reply, "Звучит неубедительно, докажи.")
            self.assertIn("Без воды", mock_chat.call_args[0][0])

        verdict_json = json.dumps({
            "verdict": "Удержал позицию.",
            "new_situation": "Собеседник говорит: докажи",
            "best_phrase": "Вот три конкретных результата за квартал",
        }, ensure_ascii=False)
        with patch.object(ai, "_post_sync", return_value=verdict_json):
            verdict = await ai.evaluate_sparring("Просишь повышение", "😒 Скептик", [("user", "Привет"), ("bot", "Ну?")])
            self.assertEqual(verdict["best_phrase"], "Вот три конкретных результата за квартал")

        http_403 = urllib.error.HTTPError(
            url="https://example.com", code=403, msg="Forbidden", hdrs=None, fp=MagicMock(read=lambda: b"denied")
        )
        with patch.object(ai, "_send_to_model", side_effect=http_403):
            ok, msg = await ai.test_connection()
            self.assertFalse(ok)
            self.assertIn("API-ключ", msg)

    async def test_database_and_stats_pagination_by_card_count(self):
        repo = LinkRepository()
        repo.prefs = FakeSharedPreferences()
        repo.links = [
            SituationPhraseLink("", f"Цитата №{i}", tags=["философия" if i % 2 == 0 else "юмор"], kind="quote")
            for i in range(46)
        ]
        fake_page = MagicMock()
        ai = GeminiService()

        db_view = DatabaseView(fake_page, repo, ai)
        db_view.render(reset_limit=True)
        self.assertEqual(db_view.results_count_text.value, "Найдено карточек: 46 из 46")
        self.assertEqual(len(db_view.db_list_view.controls), 2)

        db_view.kind_filter = "quote"
        db_view.tag_filter = "философия"
        db_view.render(reset_limit=True)
        self.assertEqual(db_view.results_count_text.value, "Найдено карточек: 23 из 46")
        self.assertEqual(len(db_view.db_list_view.controls), 1)

        db_view.tag_input.value = "юмор, фил"
        db_view._rebuild_tag_suggestions()
        self.assertTrue(db_view.quick_tags_row.visible)
        self.assertEqual(len(db_view.quick_tags_row.controls), 1)
        self.assertEqual(db_view.quick_tags_row.controls[0].content, "+ #философия")

        repo.links.extend([SituationPhraseLink("Сит", f"Фр {i}", kind="link") for i in range(9)])
        stats_view = StatsView(fake_page, repo)
        await stats_view.render(reset_limit=True)
        self.assertIn("📜 Цитат: 46", stats_view.kinds_breakdown_text.value)
        self.assertIn("📍 Связок: 9", stats_view.kinds_breakdown_text.value)
        self.assertEqual(len(stats_view.detailed_list.controls), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)

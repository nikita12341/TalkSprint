import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.error import HTTPError

from test_talksprint import FakePrefs, make_mock_page
from core.ai_service import GeminiService
from core.game_engine import GameEngine
from core.notification_service import NotificationService
from models.link_model import SituationPhraseLink as Link
from Storage.repository import LinkRepository
from UI.database_view import DatabaseView
from UI.review_dialog import review_dialog, save_variant
from UI.settings_view import SettingsView
from UI.tag_picker_dialog import multi_picker, tag_groups
from UI.trainer_view import TrainerView


class UpgradeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.page = make_mock_page()
        self.repo = LinkRepository()
        self.repo.prefs = FakePrefs()
        self.ai = GeminiService(api_key="secret")
        self.engine = GameEngine(self.repo)
        self.trainer = TrainerView(self.page, self.engine, self.repo, self.ai)
        self.trainer.round_duration = 0

    async def test_migration_and_backup(self):
        legacy = json.dumps([{"situation": "контекст", "phrase": "фраза", "tag": "#тема"}])
        await self.repo.prefs.set("my_links", legacy)
        await self.repo.load()
        self.assertEqual(await self.repo.prefs.get("links_before_v4"), legacy)
        await self.trainer.start_round()
        await self.repo.defer(self.trainer.snapshot("позже"))
        await self.repo.add_link("вопрос", "", kind="qa")
        backup = await self.repo.export_to_json()
        self.assertNotIn("secret", backup)
        await self.repo.load()
        self.assertTrue(self.repo.links[0].is_draft)
        self.assertEqual(self.repo.pending[0]["ids"], [self.repo.links[1].id])
        dest = LinkRepository()
        dest.prefs = FakePrefs()
        for _ in range(2):
            self.assertTrue((await dest.import_from_json(backup))[0])
        self.assertEqual(len(dest.pending), 1)
        self.assertEqual(dest.links[0].kind, "qa")
        await dest.resolve(dest.pending[0]["id"])
        await dest.load()
        self.assertFalse(dest.pending)

    async def test_corruption_and_atomic_validation(self):
        await self.repo.prefs.set("my_links", "{")
        await self.repo.load()
        self.assertTrue(self.repo.load_error)
        self.assertFalse(self.repo.links)
        raw = json.dumps({"stats": {"streak": 123}, "links": [{"phrase": "ok"}, {"phrase": "bad", "weight": "x"}]})
        self.assertFalse((await self.repo.import_from_json(raw))[0])
        self.assertEqual(self.repo.prefs.store, {"my_links": "{"})
        self.assertTrue((await self.repo.import_from_json('[{"phrase":"ok"}]'))[0])
        self.assertEqual(self.repo.prefs.store["damaged_links"], "{")

    async def test_drafts_both_directions_and_quotes(self):
        await self.repo.add_link("", "ответ", kind="qa")
        await self.repo.add_link("контекст", "")
        self.engine.set_mode("both")
        self.assertIsNone(self.engine.next_round())
        await self.repo.add_link("", "цитата", kind="quote")
        self.assertEqual(self.engine.next_round(), "цитата")
        review = self.trainer.snapshot("случай")
        await save_variant(self.repo, review, "случай", [], False)
        self.assertEqual([(x.kind, x.situation) for x in self.repo.links[:2]], [("link", "случай"), ("quote", "")])
        await self.repo.add_link("контекст", "цитата 2", kind="quote")
        self.assertEqual(self.repo.links[0].kind, "link")
        await self.repo.update_link(self.repo.links[-1], "вопрос", "ответ")
        self.assertFalse(self.repo.links[-1].is_draft)
        self.engine.set_kind_filter("qa")
        for direction in ("sit_to_phr", "phr_to_sit"):
            with patch("core.game_engine.random.choice", return_value=direction):
                self.engine.next_round()
                self.assertEqual(self.engine.mode, direction)
                self.assertEqual(self.engine.direction, "both")

    async def test_new_scope_and_rating(self):
        self.repo.links = [Link("A", "B"), Link("A", "C", practiced_count=4), Link("A", "D", kind="qa")]
        self.engine.set_kind_filter("link")
        self.engine.set_status_filter("new")
        await self.trainer.start_round()
        await self.trainer._on_skip_click(None)
        self.assertEqual(self.repo.links[0].practiced_count, 0)
        self.assertEqual(self.engine.get_matching_variants(), ["B"])
        await self.trainer._finish_round(True)
        await self.repo.update_round({self.repo.links[0].id}, -1)
        self.assertEqual([x.practiced_count for x in self.repo.links], [1, 4, 0])
        self.assertIsNone(self.engine.next_round())

    async def test_tag_union_and_last_choice(self):
        self.repo.links = [Link("A", "1", tags=["Юмор"]), Link("A", "2", tags=["волейбол"]),
                           Link("", "q1", tags=["юмор"], kind="quote"), Link("", "q2", tags=["волейбол"], kind="quote")]
        selected = {"юмор", "волейбол"}
        self.assertEqual(sum(selected <= g for g in tag_groups(self.repo.links).values()), 1)
        db = DatabaseView(self.page, self.repo, self.ai)
        db._select_tag_filter(selected)
        self.assertEqual(len(db.db_list_view.controls), 1)
        db._quick_fill_situation("A")
        self.assertEqual(db.tag_input.value, "Юмор, волейбол")
        db._quick_fill_situation("B")
        self.assertEqual(db.tag_input.value, "")
        db._quick_fill_quote()
        self.assertEqual(db.tag_input.value, "Юмор")
        result = set()
        dlg = multi_picker(self.page, self.repo, {"юмор"}, result.update)
        rows = dlg.content.content.controls[-1]
        for tile in rows.controls[:-1]:
            if "волейбол" in tile.title.value:
                tile.on_click(None)
        dlg.actions[-1].on_click(None)
        self.assertEqual(result, selected)

    async def test_large_database(self):
        self.repo.links = [Link(str(n // 2), str(n), tags=[str(n % 2)]) for n in range(10000)]
        self.assertEqual(len(tag_groups(self.repo.links)), 5000)
        db = DatabaseView(self.page, self.repo, self.ai)
        db._select_tag_filter({"0", "1"})
        self.assertEqual(len(db.db_list_view.controls), db.PAGE_SIZE // 2 + 1)
        self.assertIn("Показать ещё", db.db_list_view.controls[-1].content)
        self.assertIsNotNone(self.engine.next_round())

    async def test_sparring_history_and_scratch(self):
        history = [("Ты", f"реплика-{n}!") for n in range(20)]
        with patch.object(self.ai, "_post_json_sync", return_value={"prompt": "новое"}) as post:
            await self.ai.generate_sparring_prompt(previous_dialogue=history)
            for _, line in history:
                self.assertIn(line, post.call_args.args[0])
        self.trainer.practice_mode = "sparring"
        self.trainer.sparring_prompt = "новое"
        self.trainer.sparring_dialogue = history + [("ИИ", "новое"), ("Ты", "НЕ_ПОСЫЛАТЬ")]
        review = self.trainer.snapshot("НЕ_ПОСЫЛАТЬ")
        request = self.ai.prepare_review(**review)
        self.assertNotIn("НЕ_ПОСЫЛАТЬ", request.prompt)
        self.assertIn("реплика-0!", request.prompt)
        self.assertNotIn("score", request.schema["properties"])
        self.assertIn("НЕ_ПОСЫЛАТЬ", self.ai.prepare_review(**review, build_on_user_answer=True).prompt)

    async def test_provider_wire_formats_and_quota(self):
        for provider, model in (("gemini", "gemini-3.1-flash-lite"), ("groq", "openai/gpt-oss-20b")):
            self.ai.configure(provider=provider, model=model)
            req = self.ai.prepare_review(prompt_text="Тема", user_answer="лишнее", tags=["космос"], context="Игра")
            wire = req.wire()
            self.assertNotIn("secret", req.preview() + wire.full_url)
            self.assertNotIn("лишнее", wire.data.decode())
            body = json.loads(wire.data)
            if provider == "gemini":
                self.assertTrue(wire.full_url.endswith("/v1beta/models/gemini-3.1-flash-lite:generateContent"))
                prompt = body["contents"][0]["parts"][0]["text"]
            else:
                self.assertEqual(body["model"], model)
                prompt = body["messages"][0]["content"]
            self.assertEqual(prompt, req.prompt)
            self.assertIn("космос", prompt)
            self.assertIn("Игра", prompt)
            with patch("urllib.request.urlopen", side_effect=HTTPError("", 429, "", {}, io.BytesIO())) as post:
                with self.assertRaisesRegex(RuntimeError, "лимит"):
                    req.send()
                self.assertEqual(post.call_count, 1)

    async def test_review_dialog_regeneration(self):
        self.repo.links = [Link("A", "B")]
        await self.trainer.start_round()
        review = self.trainer.snapshot("текст")
        await self.repo.defer(review)
        review_dialog(self.trainer, review)
        dialog = self.page.show_dialog.call_args.args[0]
        form, status, remove, *_ = dialog.content.content.controls
        with patch.object(self.ai, "_post_json_sync", return_value={"suggested_phrases": ["Вариант"]}) as post:
            for context in ("сначала", "затем"):
                form.controls[6].value = context
                await dialog.actions[-1].on_click(None)
                self.assertIn(context, post.call_args.args[0].prompt)
                self.assertTrue(remove.visible, status.value)
        self.assertTrue(self.repo.pending)
        await remove.on_click(SimpleNamespace(control=remove))
        self.assertFalse(self.repo.pending)

    async def test_settings_and_minute(self):
        notifier = NotificationService(self.page)
        notifier.notifications.request_permissions = AsyncMock(return_value=True)
        notifier.notifications.schedule = AsyncMock()
        notifier.notifications.cancel = AsyncMock()
        await self.repo.save_notification_settings(False, 12, False)
        settings = SettingsView(self.page, self.repo, notifier, self.ai)
        await settings.load_and_apply()
        settings.api_key_input.value = "google"
        for provider, expected in [("groq", ""), ("gemini", "google"), ("groq", "groq-key")]:
            settings.provider_dropdown.value = provider
            await settings._change_provider(SimpleNamespace(control=settings.provider_dropdown))
            self.assertEqual(self.ai.api_key, expected)
            if provider == "groq":
                settings.api_key_input.value = "groq-key"
        ok, _ = await notifier.test_in_minute([], False)
        self.assertTrue(ok)
        self.assertEqual(notifier.notifications.schedule.call_args.kwargs["when"].total_seconds(), 60)
        self.assertEqual(await self.repo.get_notification_settings(), (False, 12, False))
        notifier.notifications.request_permissions.return_value = False
        self.assertEqual(await notifier.test_in_minute([], False), (False, "PERMISSION_DENIED"))

    async def test_successful_provider_responses(self):
        for provider, model in [("gemini", "gemini-3.1-flash-lite"), ("groq", "openai/gpt-oss-120b")]:
            self.ai.configure(provider=provider, model=model)
            req = self.ai.prepare_review(prompt_text="привет")
            for answer in ({"suggested_phrases": ["ответ"]}, {"unexpected": 0}):
                content = json.dumps(answer)
                response = ({"candidates": [{"content": {"parts": [{"text": content}]}}]}
                            if provider == "gemini" else {"choices": [{"message": {"content": content}}]})
                with patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(response).encode())):
                    if "unexpected" in answer:
                        with self.assertRaisesRegex(RuntimeError, "неполный"):
                            req.send()
                    else:
                        self.assertEqual(req.send(), answer)

    async def test_deferred_dialogue_after_reload(self):
        self.trainer.practice_mode = "sparring"
        self.trainer.sparring_prompt = "текущий вопрос"
        self.trainer.sparring_dialogue = [("ИИ", "вопрос"), ("Ты", "прошлый ответ"),
                                          ("ИИ", "текущий вопрос"), ("Ты", "новый ответ")]
        review = self.trainer.snapshot("новый ответ")
        review.update(selected_tags=["юмор"], context="На встрече")
        await self.repo.defer(review)
        await self.repo.load()
        restored = self.repo.pending[0]
        request = self.ai.prepare_review(**restored)
        self.assertIn("прошлый ответ", request.prompt)
        self.assertNotIn("новый ответ", request.prompt)
        self.assertIn("На встрече", request.prompt)
        db = DatabaseView(self.page, self.repo, self.ai)
        db._select_special_filter("pending")
        self.assertEqual(len(db.db_list_view.controls), 1)
        review_dialog(db, restored)
        dialog = self.page.show_dialog.call_args.args[0]
        with patch.object(self.ai, "_post_json_sync", side_effect=RuntimeError("Нет сети")) as post:
            await dialog.actions[-1].on_click(None)
            self.assertIn("Теги: юмор", post.call_args.args[0].prompt)
            self.assertFalse(dialog.content.content.controls[2].visible)
            self.assertTrue(self.repo.pending)

    async def test_permission_shortcut_and_no_reschedule(self):
        notifier = NotificationService(self.page)
        service = notifier.notifications
        service.request_permissions = AsyncMock(return_value=True)
        service.get_pending = AsyncMock(return_value=[SimpleNamespace(id=101)])
        service.periodically_show = AsyncMock()
        service.open_settings = AsyncMock()
        service.request_exact_alarm_permission = AsyncMock()
        await notifier.open_settings()
        await notifier.open_settings(exact=True)
        service.open_settings.assert_awaited_once()
        service.request_exact_alarm_permission.assert_awaited_once()
        self.assertEqual(await notifier.enable_daily_reminder([], ensure_only=True), (True, ""))
        service.periodically_show.assert_not_awaited()
        self.assertEqual(await notifier.enable_daily_reminder([], hours_delay=48), (True, ""))
        self.assertEqual(service.periodically_show.call_args.kwargs["repeat_interval"].hours, 48)

    async def test_late_response_after_stop(self):
        import asyncio
        started, finish = asyncio.Event(), asyncio.Event()

        async def generate(**kwargs):
            started.set()
            await finish.wait()
            return {"prompt": "запоздалый ответ"}

        self.trainer.practice_mode = "sparring"
        with patch.object(self.ai, "generate_sparring_prompt", side_effect=generate):
            task = asyncio.create_task(self.trainer.start_round())
            await asyncio.wait_for(started.wait(), timeout=2)
            self.trainer._reset_round_ui()
            finish.set()
            await task
        self.assertFalse(self.trainer.sparring_dialogue)
        self.assertFalse(self.trainer.running)
        self.assertFalse(self.trainer.primary_btn.disabled)

    async def test_card_scoped_rating_does_not_repeat(self):
        self.repo.links = [Link("вопрос", "ответ", kind="qa")]
        self.engine.set_kind_filter("qa")
        await self.trainer.start_round()
        self.trainer.answer_input.value = "мой ответ"
        await self.trainer._finish_round()
        buttons = self.trainer.review_container.controls[-3].controls
        await buttons[0].on_click(None)
        await buttons[0].on_click(None)
        self.assertEqual(self.repo.links[0].weight, 6)
        self.assertEqual(self.repo.links[0].practiced_count, 1)

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.ai_service import GeminiService
from core.game_engine import GameEngine
from models.link_model import SituationPhraseLink as Link
from Storage.repository import LinkRepository
from UI.database_view import DatabaseView
from UI.tag_editor import TagEditor
from UI.trainer_view import TrainerView
from test_talksprint import FakePrefs, make_mock_page


class UIWorkflows(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.page = make_mock_page()
        self.repo = LinkRepository()
        self.repo.prefs = FakePrefs()
        self.repo.links = [
            Link("Вопрос", "Ответ", tags=["спорт"], is_ai=True, is_reference=True),
            Link("Вопрос", "Второй", tags=["юмор"]),
            Link("Ещё", "Пример", tags=["работа"]),
        ]
        self.ai = GeminiService(api_key="test")
        self.view = DatabaseView(self.page, self.repo, self.ai)
        self.trainer = TrainerView(self.page, GameEngine(self.repo), self.repo, self.ai)

    def dialog(self):
        return self.page.show_dialog.call_args.args[0]

    async def test_switch_tag_after_selecting_each_mode(self):
        for index, mode in enumerate(["base", "sparring", "association"]):
            self.trainer._open_round_settings(None)
            settings = self.dialog()
            modes, hint, filters, tag_row, technique, timer_row = settings.content.content.controls
            modes.controls[index].on_click(None)
            self.assertEqual(filters.visible, mode == "base")
            timer_row.controls[0].value = "30"
            technique.value = True
            tag_row.controls[0].on_click(None)
            picker = self.dialog()
            rows = picker.content.content.controls[-1]
            self.assertEqual(rows.controls[0].title.value, "Все темы")
            rows.controls[-2].on_click(None)
            tag_row.controls[0].on_click(None)
            self.dialog().actions[0].on_click(None)
            await settings.actions[-1].on_click(None)
            self.assertEqual(self.trainer.practice_mode, mode)
            self.assertEqual(self.trainer.round_duration, 30)
            self.assertTrue(self.trainer.use_random_technique)
            self.assertEqual(self.trainer.engine.selected_tag, self.repo.get_all_tags()[-1])

    async def test_modal_creation_and_tag_defaults(self):
        self.view._open_blank_card()
        self.assertTrue(self.dialog().modal)
        editor = self.view.tag_input
        self.assertEqual(len(editor.options.controls), 3)
        self.view.sit_input.value = "Вопрос"
        self.view.sit_input.on_change(None)
        self.assertEqual(editor.value, "спорт, юмор")
        editor.options.controls[0].on_click(None)
        editor.selected.controls[1].on_delete(None)
        editor.entry.value = "новый, #Спорт"
        self.view.phr_input.value = "Третий"
        await self.dialog().actions[-1].on_click(None)
        self.assertEqual(self.repo.links[0].tags, ["спорт", "работа", "новый"])
        self.view._open_blank_card()
        self.assertEqual(self.view.tag_input.value, "")
        self.view._quick_fill_quote()
        self.assertEqual(self.view.tag_input.value, "спорт, работа, новый")

    def test_search_and_new_tag_without_replacing_previous(self):
        editor = TagEditor(self.page, [f"тег {n}" for n in range(20)], ["первый"])
        self.assertTrue(editor.more.visible)
        editor.entry.value = "другой, тег 19"
        editor.entry.on_change(None)
        editor.options.controls[0].on_click(None)
        editor.entry.value = "свой"
        editor.add.on_click(None)
        self.assertEqual(editor.value, "первый, другой, тег 19, свой")

    async def test_ai_save_uses_sent_tags_and_updates_individual_and_batch_states(self):
        self.view._open_card_ai_variants_dialog("Вопрос")
        request = self.dialog()
        form, status, _, _, results, _ = request.content.content.controls
        editor = form.controls[4]
        self.assertEqual(editor.value, "спорт, юмор")
        editor.value = ["работа"]
        with patch.object(self.ai, "_post_json_sync", return_value={"suggested_phrases": ["Раз", "Два"]}):
            await request.actions[-1].on_click(None)
        editor.value = ["после запроса"]
        first, second, save_all = results.controls
        _, button, label = first.content.controls
        button.on_click(None)
        save = self.dialog()
        saved_tags = save.content.content.controls[1]
        self.assertEqual(saved_tags.value, "работа")
        saved_tags.entry.value = "ещё"
        await save.actions[-1].on_click(None)
        self.assertEqual(self.repo.links[0].tags, ["работа", "ещё"])
        self.assertFalse(button.visible)
        self.assertTrue(label.visible)
        self.assertTrue(second.content.controls[1].visible)
        self.assertIn("Сохранено", status.value)
        save_all.on_click(None)
        await self.dialog().actions[-1].on_click(None)
        self.assertFalse(save_all.visible)
        self.assertEqual(self.repo.links[0].tags, ["работа"])
        self.assertTrue(second.content.controls[2].visible)

    async def test_unmark_in_database_and_undo_offline(self):
        self.trainer.engine.round_items = self.repo.links[:1]
        self.trainer.engine.current_prompt = "Вопрос"
        review = self.trainer.snapshot("Отложенный ответ")
        await self.repo.defer(review)
        self.view._select_special_filter("pending")
        remove = self.view.db_list_view.controls[0].content.controls[-1].controls[-1]
        await remove.on_click(SimpleNamespace(control=remove))
        self.assertFalse(self.repo.pending)
        self.assertEqual(len(self.repo.links), 3)
        await self.dialog().on_action(None)
        self.assertEqual(self.repo.pending, [review])

    def test_metadata_in_reverse_direction(self):
        variant = self.trainer._variant_list(self.repo.links[:1], "phr_to_sit")
        badges, value, tags = variant.content.controls[1].controls[0].controls
        self.assertEqual(value.value, "Вопрос")
        self.assertIn("#спорт", tags.value)
        self.assertEqual([b.content.value for b in badges.controls], ["🤖 ИИ", "⭐ Эталон"])

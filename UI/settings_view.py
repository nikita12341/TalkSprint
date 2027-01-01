import flet as ft
from Storage.repository import LinkRepository
from core.notification_service import NotificationService
from core.providers import MODELS
from core.ai_service import GeminiService
from UI import theme
from UI.guide_dialog import build_user_guide_dialog


class SettingsView(ft.Column):
    def __init__(
        self,
        page: ft.Page,
        repo: LinkRepository,
        notifier: NotificationService,
        ai_service: GeminiService,
        on_db_updated=None,
    ):
        super().__init__(visible=False, spacing=14, scroll=ft.ScrollMode.AUTO, expand=True)
        self._page = page
        self.repo = repo
        self.notifier = notifier
        self.ai = ai_service
        self.on_db_updated = on_db_updated
        self.clipboard = ft.Clipboard()

        # --- Карточка руководства ---
        guide_card = ft.Container(
            padding=16,
            bgcolor=theme.CARD_BG,
            border_radius=12,
            content=ft.Row([
                ft.Icon(ft.Icons.MENU_BOOK, color=theme.ACCENT_AMBER),
                ft.Column([
                    ft.Text("Подробное руководство", size=15, weight=ft.FontWeight.BOLD),
                    ft.Text("Все правила очков, ⭐ эталонов, #тегов, спарринга и бэкапа", size=12, color=ft.Colors.GREY_400),
                ], spacing=2, expand=True),
                ft.FilledTonalButton(content="Открыть", on_click=self._open_guide_dialog),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        )

        # --- Блок Google Gemini ИИ ---
        self.api_key_input = ft.TextField(
            label="API-ключ провайдера",
            hint_text="Вставьте ключ выбранного сервиса",
            password=True,
            can_reveal_password=True,
            dense=True,
            on_blur=self._on_save_ai,
        )

        self.provider = "gemini"
        self.provider_dropdown = ft.Dropdown(label="Провайдер ИИ", value=self.provider,
            options=[ft.dropdown.Option("gemini", "Google Gemini"), ft.dropdown.Option("groq", "Groq")],
            on_select=self._change_provider)
        self.model_dropdown = ft.Dropdown(label="Модель", dense=True, expand=True, on_select=self._on_save_ai)

        self.suggestions_count_dropdown = ft.Dropdown(
            label="Вариантов-советов при оценке",
            value="3",
            dense=True,
            expand=True,
            on_select=self._on_save_ai,
            options=[
                ft.dropdown.Option(key="1", text="1 вариант"),
                ft.dropdown.Option(key="2", text="2 варианта"),
                ft.dropdown.Option(key="3", text="3 варианта (оптимально)"),
                ft.dropdown.Option(key="4", text="4 варианта"),
                ft.dropdown.Option(key="5", text="5 вариантов"),
            ],
        )

        self.coach_style_dropdown = ft.Dropdown(
            label="Манера и строгость тренера",
            value="balanced",
            dense=True,
            expand=True,
            on_select=self._on_save_ai,
            options=[
                ft.dropdown.Option(key="balanced", text="⚖️ Сбалансированный (плюсы + рост)"),
                ft.dropdown.Option(key="soft", text="🤝 Мягкий наставник (поддержка)"),
                ft.dropdown.Option(key="strict", text="🔥 Жёсткий переговорщик (без воды)"),
                ft.dropdown.Option(key="humor", text="😎 С юмором и лёгкостью"),
            ],
        )

        self.sparring_persona_dropdown = ft.Dropdown(
            label="Характер собеседника в спарринге",
            value="random",
            dense=True,
            expand=True,
            on_select=self._on_save_ai,
            options=[
                ft.dropdown.Option(key="random", text="🎲 Случайный каждый раз"),
                ft.dropdown.Option(key="skeptic", text="😒 Скептик (недоверие, возражения)"),
                ft.dropdown.Option(key="busy", text="⚡ Спешит / занят (коротко)"),
                ft.dropdown.Option(key="reserved", text="😐 Сдержанный (закрытый)"),
                ft.dropdown.Option(key="debater", text="🤔 Любит поспорить"),
                ft.dropdown.Option(key="friendly", text="🙂 Открытый (ждёт инициативы)"),
            ],
        )

        self.gen_complexity_dropdown = ft.Dropdown(
            label="Уровень простоты и фантазии ИИ",
            value="simple",
            dense=True,
            expand=True,
            on_select=self._on_save_ai,
            options=[
                ft.dropdown.Option(key="simple", text="🏠 Простой и бытовой (частые слова и понятные советы)"),
                ft.dropdown.Option(key="balanced", text="⚖️ Сбалансированный (живой разговор и яркие идеи)"),
                ft.dropdown.Option(key="creative", text="🎨 Максимальная фантазия (смелые образы и ходы)"),
            ],
        )

        self.gen_topics_input = ft.TextField(
            label="Сферы и рамки для генерации (необязательно)",
            hint_text="Например: Работа, быт, друзья, транспорт; без редких слов и терминов",
            multiline=True,
            min_lines=1,
            max_lines=3,
            text_size=13,
            on_blur=self._on_save_ai,
        )

        self.custom_prompt_input = ft.TextField(
            label="Личные правила для ИИ (необязательно)",
            hint_text="Например: Отвечай коротко, избегай канцеляризмов, упор на деловой этикет",
            multiline=True,
            min_lines=2,
            max_lines=4,
            text_size=13,
            on_blur=self._on_save_ai,
        )

        self.use_reference_switch = ft.Switch(
            value=True,
            active_color=theme.ACCENT_AMBER,
            on_change=self._on_save_ai,
        )

        self.use_tags_switch = ft.Switch(
            value=True,
            active_color=theme.ACCENT_CYAN,
            on_change=self._on_save_ai,
        )

        self.ai_status_banner = ft.Container(
            visible=False,
            padding=10,
            border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            content=ft.Text("", size=13),
        )

        ai_card = ft.Container(
            padding=16,
            bgcolor=theme.CARD_BG,
            border_radius=12,
            content=ft.Column([
                ft.Row([
                    ft.Icon(ft.Icons.AUTO_AWESOME, color=theme.ACCENT_CYAN),
                    ft.Text("ИИ-тренер", size=16, weight=ft.FontWeight.BOLD, expand=True),
                ]),
                ft.Text(
                    "Тонкая настройка разбора ответов, характера собеседника в спарринге и генерации заданий.",
                    size=13,
                    color=ft.Colors.GREY_400,
                ),
                self.provider_dropdown,
                self.api_key_input,
                ft.Row([self.model_dropdown]),
                ft.ExpansionTile(title=ft.Text("Настройки генерации"), controls=[
                ft.Row([self.suggestions_count_dropdown]),
                ft.Divider(height=4),
                ft.Text("🎭 Поведение и стиль ИИ", size=14, weight=ft.FontWeight.BOLD, color=theme.ACCENT_BLUE),
                ft.Row([self.coach_style_dropdown]),
                ft.Row([self.sparring_persona_dropdown]),
                ft.Row([self.gen_complexity_dropdown]),
                self.gen_topics_input,
                ft.Text(
                    "• Манера тренера — определяет, насколько строго ИИ критикует твой ответ.\n"
                    "• Характер в спарринге — позволяет тренировать случайных людей или конкретный сложный тип.\n"
                    "• Уровень простоты и фантазии — регулирует понятность слов в заданиях и смелость советов.",
                    size=12,
                    color=ft.Colors.GREY_400,
                ),
                self.custom_prompt_input,
                ft.Divider(height=4),
                ft.Row([
                    ft.Column([
                        ft.Text("Опираться на ⭐ эталонные варианты", size=14, weight=ft.FontWeight.W_500),
                        ft.Text(
                            "Когда включено — ИИ при оценке сравнивает твой ответ с вариантами, отмеченными звёздочкой ⭐ в базе. "
                            "Если выключено — ИИ оценивает ответ свободно, без привязки к эталонам.",
                            size=12,
                            color=ft.Colors.GREY_400,
                        ),
                    ], spacing=3, expand=True),
                    self.use_reference_switch,
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Divider(height=4),
                ft.Row([
                    ft.Column([
                        ft.Text("Подставлять теги", size=14, weight=ft.FontWeight.W_500),
                        ft.Text(
                            "Подставлять теги карточки при разборе. Перед отправкой выбор можно изменить.",
                            size=12,
                            color=ft.Colors.GREY_400,
                        ),
                    ], spacing=3, expand=True),
                    self.use_tags_switch,
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ]),
                ft.Row([
                    ft.FilledButton(content="💾 Сохранить", on_click=self._on_save_ai, expand=True),
                    ft.OutlinedButton(content="🧪 Проверить", on_click=self._on_test_ai, expand=True),
                ], spacing=8),
                self.ai_status_banner,
            ], spacing=10),
        )

        # --- Блок уведомлений ---
        self.enabled_switch = ft.Switch(
            value=True,
            active_color=theme.ACCENT_GREEN,
            on_change=self._on_settings_change,
        )

        self.with_phrase_switch = ft.Switch(
            value=False,
            active_color=theme.ACCENT_CYAN,
            on_change=self._on_settings_change,
        )

        self.frequency_dropdown = ft.Dropdown(
            label="Частота напоминаний",
            value="24",
            expand=True,
            options=[
                ft.dropdown.Option(key="test", text="Через 1 минуту (тест)"),
                ft.dropdown.Option(key="4", text="Каждые 4 часа"),
                ft.dropdown.Option(key="8", text="Каждые 8 часов"),
                ft.dropdown.Option(key="12", text="Каждые 12 часов"),
                ft.dropdown.Option(key="24", text="Раз в день (24 ч)"),
                ft.dropdown.Option(key="48", text="Раз в 2 дня (48 ч)"),
            ],
            on_select=self._on_settings_change,
        )

        self.status_banner = ft.Container(
            visible=False,
            padding=10,
            border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            content=ft.Text("", size=13),
        )

        self.open_perm_btn = ft.OutlinedButton(
            content="⚙️ Разрешить в настройках телефона",
            visible=False,
            on_click=self._on_open_perm_settings,
            expand=True,
        )

        self.test_btn = ft.FilledTonalButton(
            content="🔔 Проверить уведомление сейчас",
            on_click=self._on_test_click,
            expand=True,
        )

        notif_card = ft.Container(
            padding=16,
            bgcolor=theme.CARD_BG,
            border_radius=12,
            content=ft.Column([
                ft.Row([
                    ft.Icon(ft.Icons.NOTIFICATIONS_ACTIVE, color=theme.ACCENT_BLUE),
                    ft.Text("Уведомления и напоминания", size=16, weight=ft.FontWeight.BOLD, expand=True),
                    self.enabled_switch,
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Text(
                    "Регулярные напоминания помогут не забывать про практику.",
                    size=13,
                    color=ft.Colors.GREY_400,
                ),
                ft.Divider(height=6),
                ft.Row([
                    ft.Column([
                        ft.Text("Подставлять фразы из базы", size=14, weight=ft.FontWeight.W_500),
                        ft.Text(
                            "Если выключено — приходит обычное напоминание",
                            size=12,
                            color=ft.Colors.GREY_400,
                        ),
                    ], spacing=2, expand=True),
                    self.with_phrase_switch,
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Divider(height=6),
                ft.Row([self.frequency_dropdown]),
                ft.Row([self.test_btn]),
                self.status_banner,
                ft.Row([self.open_perm_btn]),
            ], spacing=12),
        )

        # --- Блок резервного копирования ---
        self.backup_status_banner = ft.Container(
            visible=False,
            padding=10,
            border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            content=ft.Text("", size=13),
        )

        backup_card = ft.Container(
            padding=16,
            bgcolor=theme.CARD_BG,
            border_radius=12,
            content=ft.Column([
                ft.Row([
                    ft.Icon(ft.Icons.BACKUP, color=theme.ACCENT_CYAN),
                    ft.Text("Резервное копирование базы", size=16, weight=ft.FontWeight.BOLD, expand=True),
                ]),
                ft.Text(
                    "Экспорт в буфер обмена включает базу, прогресс и отложенные ответы с историей диалогов. API-ключи в копию не входят.",
                    size=13,
                    color=ft.Colors.GREY_400,
                ),
                ft.Row([
                    ft.FilledButton(
                        content="📋 Экспорт (JSON)",
                        on_click=self._on_export_click,
                        expand=True,
                    ),
                    ft.OutlinedButton(
                        content="📥 Импорт",
                        on_click=self._on_open_import_dialog,
                        expand=True,
                    ),
                ], spacing=8),
                self.backup_status_banner,
            ], spacing=10),
        )

        self.controls = [
            guide_card,
            ai_card,
            notif_card,
            backup_card,
        ]

    def _open_guide_dialog(self, e):
        dlg = build_user_guide_dialog(self._page)
        self._page.show_dialog(dlg)

    async def _on_open_perm_settings(self, e):
        try:
            await self.notifier.open_settings(self.open_perm_btn.data == "EXACT_ALARM_DENIED")
        except Exception:
            self._set_status("Открой системные настройки → Приложения → TalkSprint → Уведомления.", theme.ACCENT_AMBER)
            self._page.update()

    async def on_resume(self, e):
        if self.open_perm_btn.visible and e.state == ft.AppLifecycleState.RESUME:
            if self.open_perm_btn.data == "EXACT_ALARM_DENIED":
                allowed = await self.notifier.notifications.can_schedule_exact_alarms()
            else:
                allowed = await self.notifier.notifications.are_notifications_enabled()
            if allowed:
                await self._on_settings_change(None)

    def _select_provider(self, provider, model, key):
        self.provider = self.provider_dropdown.value = provider
        self.model_dropdown.options = [ft.dropdown.Option(m, m) for m in dict.fromkeys([*MODELS[provider], model])]
        self.model_dropdown.value = model
        self.api_key_input.value = key

    async def _change_provider(self, e):
        provider = e.control.value
        await self.repo.save_ai_settings(self._collect_ai_dict())
        model = await self.repo.prefs.get(provider + "_model") or MODELS[provider][0]
        key = await self.repo.prefs.get(provider + "_api_key") or ""
        self._select_provider(provider, model, key)
        await self._on_save_ai()

    @staticmethod
    def _complexity_to_temp(complexity: str) -> float:
        if complexity == "simple":
            return 0.65
        if complexity == "creative":
            return 0.95
        return 0.8

    def _collect_ai_dict(self) -> dict:
        complexity = self.gen_complexity_dropdown.value or "simple"
        return {
            "api_key": (self.api_key_input.value or "").strip(),
            "model": self.model_dropdown.value or MODELS[self.provider][0],
            "provider": self.provider,
            "suggestions_count": int(self.suggestions_count_dropdown.value or 3),
            "use_reference": bool(self.use_reference_switch.value),
            "use_tags": bool(self.use_tags_switch.value),
            "coach_style": self.coach_style_dropdown.value or "balanced",
            "sparring_persona": self.sparring_persona_dropdown.value or "random",
            "temperature": self._complexity_to_temp(complexity),
            "gen_complexity": complexity,
            "gen_topics_hint": (self.gen_topics_input.value or "").strip(),
            "custom_prompt": (self.custom_prompt_input.value or "").strip(),
        }

    def _apply_ai_to_service(self, cfg: dict):
        complexity = cfg.get("gen_complexity", "simple")
        self.ai.configure(
            provider=cfg["provider"],
            api_key=cfg["api_key"],
            model=cfg["model"],
            suggestions_count=cfg["suggestions_count"],
            use_reference=cfg["use_reference"],
            use_tags=cfg["use_tags"],
            coach_style=cfg["coach_style"],
            sparring_persona=cfg["sparring_persona"],
            temperature=self._complexity_to_temp(complexity),
            gen_complexity=complexity,
            gen_topics_hint=cfg.get("gen_topics_hint", ""),
            custom_prompt=cfg["custom_prompt"],
        )

    def _set_ai_status(self, text: str, color: str):
        self.ai_status_banner.content.value = text
        self.ai_status_banner.content.color = color
        self.ai_status_banner.visible = True

    def _set_status(self, text: str, color: str):
        self.open_perm_btn.data = text
        show_perm_btn = False
        if text == "PERMISSION_DENIED":
            text = "⚠️ Система заблокировала уведомления. Нажми кнопку ниже и включи «Уведомления»."
            show_perm_btn = True
        elif text == "EXACT_ALARM_DENIED":
            text = "⚠️ Нужен доступ к будильникам. Нажми кнопку ниже → «Будильники и напоминания» → Вкл."
            show_perm_btn = True

        self.status_banner.content.value = text
        self.status_banner.content.color = color
        self.status_banner.visible = True
        self.open_perm_btn.visible = show_perm_btn

    def _set_backup_status(self, text: str, color: str):
        self.backup_status_banner.content.value = text
        self.backup_status_banner.content.color = color
        self.backup_status_banner.visible = True

    async def _on_save_ai(self, e=None):
        cfg = self._collect_ai_dict()
        await self.repo.save_ai_settings(cfg)
        self._apply_ai_to_service(cfg)
        if self.ai.is_configured:
            self._set_ai_status(
                f"✅ Настройки ИИ-тренера сохранены (советов: {cfg['suggestions_count']}).",
                theme.ACCENT_GREEN,
            )
        else:
            self._set_ai_status("ℹ️ Настройки сохранены. Укажи API-ключ, чтобы включить ИИ.", ft.Colors.GREY_400)
        self._page.update()

    async def _on_test_ai(self, e):
        if e.control.disabled:
            return
        e.control.disabled = True
        cfg = self._collect_ai_dict()
        self._apply_ai_to_service(cfg)
        self._set_ai_status("⏳ Проверяю подключение к ИИ...", theme.ACCENT_AMBER)
        self._page.update()

        ok, msg = await self.ai.test_connection()
        e.control.disabled = False
        if self._collect_ai_dict() != cfg:
            self._page.update()
            return
        if ok:
            await self.repo.save_ai_settings(cfg)
            self._set_ai_status(f"✅ {msg}", theme.ACCENT_GREEN)
        else:
            self._set_ai_status(f"⚠️ {msg}", theme.ACCENT_RED)
        self._page.update()

    async def _on_export_click(self, e):
        json_text = await self.repo.export_to_json()
        total = len(self.repo.get_all())
        try:
            await self.clipboard.set(json_text)
            self._set_backup_status(
                f"✅ Скопировано {total} связей, рекорд и серия дней в буфер обмена!",
                theme.ACCENT_GREEN,
            )
        except Exception as ex:
            self._set_backup_status(f"⚠️ Не удалось скопировать: {ex}", theme.ACCENT_RED)
        self._page.update()

    async def _on_open_import_dialog(self, e):
        clip_text = ""
        try:
            clip_text = (await self.clipboard.get()) or ""
        except Exception:
            clip_text = ""

        json_field = ft.TextField(
            label="Вставь JSON резервной копии",
            value=clip_text,
            multiline=True,
            min_lines=5,
            max_lines=8,
            text_size=12,
        )
        dialog_err = ft.Text("", size=12, color=theme.ACCENT_RED, visible=False)

        async def handle_import(ev):
            ok, msg = await self.repo.import_from_json(json_field.value or "")
            if ok:
                self._page.pop_dialog()
                self._set_backup_status(f"✅ Импорт завершён! {msg}", theme.ACCENT_GREEN)
                if self.enabled_switch.value and self.with_phrase_switch.value:
                    await self.notifier.enable_daily_reminder(
                        self.repo.get_all(),
                        hours_delay=int(self.frequency_dropdown.value or 24),
                        with_phrase=True,
                    )
                if self.on_db_updated is not None:
                    await self.on_db_updated()
                self._page.update()
            else:
                dialog_err.value = f"⚠️ {msg}"
                dialog_err.visible = True
                self._page.update()

        def handle_cancel(ev):
            self._page.pop_dialog()

        dlg = ft.AlertDialog(
            title=ft.Text("Импорт базы из JSON", size=18, weight=ft.FontWeight.BOLD),
            content=ft.Column([
                ft.Text(
                    "Существующие карточки не удалятся — добавятся новые и обновится прогресс.",
                    size=12,
                    color=ft.Colors.GREY_400,
                ),
                json_field,
                dialog_err,
            ], tight=True, spacing=8),
            actions=[
                ft.TextButton(content="Отмена", on_click=handle_cancel),
                ft.FilledButton(content="Загрузить", on_click=handle_import),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._page.show_dialog(dlg)

    async def load_and_apply(self):
        cfg = await self.repo.get_ai_settings()
        self._select_provider(cfg["provider"], cfg["model"], cfg["api_key"])
        self.suggestions_count_dropdown.value = str(cfg["suggestions_count"])
        self.use_reference_switch.value = cfg["use_reference"]
        self.use_tags_switch.value = cfg["use_tags"]
        self.coach_style_dropdown.value = cfg["coach_style"]
        self.sparring_persona_dropdown.value = cfg["sparring_persona"]
        self.gen_complexity_dropdown.value = cfg.get("gen_complexity", "simple")
        self.gen_topics_input.value = cfg.get("gen_topics_hint", "")
        self.custom_prompt_input.value = cfg["custom_prompt"]
        self._apply_ai_to_service(cfg)

        enabled, hours, with_phrase = await self.repo.get_notification_settings()
        self.enabled_switch.value = enabled
        self.with_phrase_switch.value = with_phrase
        self.with_phrase_switch.disabled = not enabled
        self.frequency_dropdown.value = str(hours)
        self.frequency_dropdown.disabled = False

        if enabled:
            ok, err = await self.notifier.enable_daily_reminder(
                self.repo.get_all(),
                hours_delay=hours,
                with_phrase=with_phrase, ensure_only=await self.repo.prefs.get("periodic_v1") == "true",
            )
            if ok:
                await self.repo.prefs.set("periodic_v1", "true")
            if err:
                self._set_status(err, theme.ACCENT_AMBER)
        else:
            await self.notifier.disable_reminders()

    async def _on_settings_change(self, e):
        enabled = bool(self.enabled_switch.value)
        with_phrase = bool(self.with_phrase_switch.value)
        if self.frequency_dropdown.value == "test":
            _, hours, _ = await self.repo.get_notification_settings()
            self.frequency_dropdown.value = str(hours)
            ok, err = await self.notifier.test_in_minute(self.repo.get_all(), with_phrase)
            self._set_status("Тест через минуту. ОС может задержать доставку." if ok else err,
                             theme.ACCENT_GREEN if ok else theme.ACCENT_RED)
            self._page.update()
            return
        hours = int(self.frequency_dropdown.value or 24)
        if e is not None and e.control is self.frequency_dropdown:
            enabled = self.enabled_switch.value = True

        self.with_phrase_switch.disabled = not enabled
        self.frequency_dropdown.disabled = False

        await self.repo.save_notification_settings(enabled, hours, with_phrase)

        if enabled:
            ok, err = await self.notifier.enable_daily_reminder(
                self.repo.get_all(),
                hours_delay=hours,
                with_phrase=with_phrase,
            )
            if ok:
                await self.repo.prefs.set("periodic_v1", "true")
                mode_label = "с карточкой из базы" if with_phrase else "обычное"
                self._set_status(err or f"✅ Запланировано ({mode_label}, через {hours} ч).", theme.ACCENT_GREEN)
            else:
                self._set_status(err, theme.ACCENT_RED)
        else:
            await self.notifier.disable_reminders()
            self._set_status("🔕 Напоминания отключены.", ft.Colors.GREY_400)

        self._page.update()

    async def _on_test_click(self, e):
        with_phrase = bool(self.with_phrase_switch.value)
        ok, err = await self.notifier.send_test_notification(
            self.repo.get_all(),
            with_phrase=with_phrase,
        )
        if ok:
            self._set_status("✅ Тестовое уведомление отправлено! Проверь шторку.", theme.ACCENT_GREEN)
        else:
            self._set_status(err, theme.ACCENT_RED)
        self._page.update()

import asyncio
from core.providers import MODELS, Request

DEFAULT_GEMINI_MODEL = MODELS["gemini"][0]


class GeminiService:
    def __init__(
        self,
        api_key: str = "",
        model: str = DEFAULT_GEMINI_MODEL,
        temperature: float = 0.85,
        suggestions_count: int = 3,
        coach_style: str = "balanced",
        sparring_persona: str = "friendly",
        gen_complexity: str = "simple",
        gen_topics_hint: str = "",
        custom_prompt: str = "",
        use_reference: bool = True,
        use_tags: bool = True,
        provider: str = "gemini",
    ):
        self.provider = provider
        self.last_request = ""
        self.api_key = (api_key or "").strip()
        self.model = (model or DEFAULT_GEMINI_MODEL).strip()
        self.temperature = max(0.0, min(1.5, float(temperature if temperature is not None else 0.85)))
        self.suggestions_count = max(1, min(6, int(suggestions_count or 3)))
        self.coach_style = (coach_style or "balanced").strip()
        self.sparring_persona = (sparring_persona or "friendly").strip()
        self.gen_complexity = (gen_complexity or "simple").strip()
        self.gen_topics_hint = (gen_topics_hint or "").strip()
        self.custom_prompt = (custom_prompt or "").strip()
        self.use_reference = bool(use_reference)
        self.use_tags = bool(use_tags)

    def configure(
        self,
        api_key: str | None = None,
        model: str | None = None,
        temperature: float | None = None,
        suggestions_count: int | None = None,
        coach_style: str | None = None,
        sparring_persona: str | None = None,
        gen_complexity: str | None = None,
        gen_topics_hint: str | None = None,
        custom_prompt: str | None = None,
        use_reference: bool | None = None,
        use_tags: bool | None = None,
        provider: str | None = None,
    ):
        if provider:
            self.provider = provider
        if api_key is not None:
            self.api_key = api_key.strip()
        if model is not None and model.strip():
            self.model = model.strip()
        if temperature is not None:
            self.temperature = max(0.0, min(1.5, float(temperature)))
        if suggestions_count is not None:
            self.suggestions_count = max(1, min(6, int(suggestions_count)))
        if coach_style is not None:
            self.coach_style = coach_style.strip()
        if sparring_persona is not None:
            self.sparring_persona = sparring_persona.strip()
        if gen_complexity is not None:
            self.gen_complexity = gen_complexity.strip()
        if gen_topics_hint is not None:
            self.gen_topics_hint = gen_topics_hint.strip()
        if custom_prompt is not None:
            self.custom_prompt = custom_prompt.strip()
        if use_reference is not None:
            self.use_reference = bool(use_reference)
        if use_tags is not None:
            self.use_tags = bool(use_tags)

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _style_instruction(self) -> str:
        styles = {
            "balanced": "Дружелюбный, конструктивный и мотивирующий тренер по коммуникации.",
            "soft": "Поддерживающий наставник. Сначала отметь сильные стороны, затем предложи одно улучшение.",
            "strict": "Строгий и требовательный тренер. Оценивай критично, сразу указывай на воду, штампы и неуверенность.",
            "humor": "Остроумный комедийный тренер и мастер импровизации. Оценивай панчлайн, иронию, эффект неожиданности и предлагай смешные, живые реплики.",
            "business": "Деловой переговорщик и эксперт по бизнес-этикету. Делай акцент на дипломатичности, статусе, ясности и аргументации.",
        }
        return styles.get(self.coach_style, styles["balanced"])

    def _persona_instruction(self) -> str:
        personas = {
            "skeptic": "Скептик. Сомневайся и проси убедительные доводы.",
            "busy": "Спешащий собеседник. Говори коротко и требуй ответа по существу.",
            "reserved": "Сдержанный человек. Отвечай немногословно, не проявляй инициативу.",
            "debater": "Спорщик. Возражай и предлагай контраргументы.",
            "random": "При первом ходе выбери случайный характер и придерживайся его до конца разговора.",
            "friendly": "Дружелюбный приятель или коллега, который любит лёгкий дружеский стёб без злобы.",
            "sarcastic": "Саркастичный и язвительный собеседник с острым языком, которого сложно переиграть.",
            "boss": "Требовательный руководитель или скептичный клиент, проверяющий собеседника на стрессоустойчивость.",
            "party": "Душа компании на вечеринке или свидании — провоцирует на остроумный флирт, абсурд или самоиронию.",
        }
        return personas.get(self.sparring_persona, personas["friendly"])

    def _generation_constraints_block(self) -> str:
        complexity_rules = {
            "simple": (
                "УРОВЕНЬ СЛОЖНОСТИ СЛОВ: Максимально простые, разговорные, бытовые слова (уровень повседневной речи). "
                "Категорически избегай редких терминов, книжного пафоса, канцелярита, сложных метафор и узкоспециальной лексики."
            ),
            "balanced": (
                "УРОВЕНЬ СЛОЖНОСТИ СЛОВ: Живой, естественный и образный русский язык без заумных терминов и тяжёлых конструкций."
            ),
            "creative": (
                "УРОВЕНЬ СЛОЖНОСТИ СЛОВ: Выразительный и богатый словарный запас, допускаются яркие метафоры, ирония и нестандартные образы."
            ),
        }
        complexity = {"medium": "balanced", "rich": "creative"}.get(self.gen_complexity, self.gen_complexity)
        parts = [complexity_rules.get(complexity, complexity_rules["simple"])]
        if self.gen_topics_hint:
            parts.append(
                f"РАМКИ И ОРИЕНТИРЫ ТЕМ ОТ ПОЛЬЗОВАТЕЛЯ (обязательно учитывай при выборе примеров и слов): {self.gen_topics_hint}"
            )
        if self.custom_prompt:
            parts.append(f"ЛИЧНЫЕ ПРАВИЛА ПОЛЬЗОВАТЕЛЯ: {self.custom_prompt}")
        return "\n".join(parts)

    def _is_humor_context(self, tags: list[str] | None = None, is_sparring: bool = False, card_kind: str = "link") -> bool:
        if is_sparring or card_kind == "association" or self.coach_style == "humor":
            return True
        if not tags:
            return False
        humor_keywords = {
            "юмор", "шутка", "шутки", "ирония", "самоирония", "сарказм",
            "подкол", "гипербола", "абсурд", "импровизация", "панчлайн", "каламбур",
        }
        normalized = {t.strip().lstrip("#").lower() for t in tags if t}
        return bool(normalized & humor_keywords)

    def prepare(self, prompt, schema):
        return Request(self.provider, self.model, self.api_key, prompt, schema, self.temperature)

    def _post_json_sync(self, prompt, response_schema=None):
        request = prompt if isinstance(prompt, Request) else self.prepare(prompt, response_schema)
        self.last_request = request.preview()
        return request.send()

    async def test_connection(self) -> tuple[bool, str]:
        schema = {
            "type": "OBJECT",
            "properties": {"ok": {"type": "BOOLEAN"}, "reply": {"type": "STRING"}},
            "required": ["ok", "reply"],
        }
        try:
            res = await asyncio.to_thread(
                self._post_json_sync,
                'Ответь строго JSON: {"ok": true, "reply": "Связь с ИИ установлена!"}',
                schema,
            )
            return True, str(res.get("reply") or f"Модель {self.model} готова к работе!")
        except Exception as e:
            return False, str(e)

    async def generate_comedy_technique(self, context_hint: str = "") -> dict[str, str]:
        schema = {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING"},
                "hint": {"type": "STRING"},
            },
            "required": ["name", "hint"],
        }
        prompt = (
            "Ты — тренер по комедийной импровизации и стендапу.\n"
            f"{self._generation_constraints_block()}\n"
            "Выбери ОДИН случайный комедийный приём (например: Самоирония, Гипербола, Буквальное восприятие, "
            "Ложное согласие, Абсурдное сравнение, Перевод стрелок, Эффект обманутого ожидания).\n"
            f"Контекст раунда (если есть): {context_hint or 'любая бытовая ситуация'}.\n"
            "Верни JSON с полями:\n"
            "- name: короткое название приёма (1–3 слова);\n"
            "- hint: очень простая инструкция в 1 короткое предложение (до 12 слов), как применить этот приём прямо сейчас."
        )
        data = await asyncio.to_thread(self._post_json_sync, prompt, schema)
        return {
            "name": str(data.get("name", "Самоирония")).strip(),
            "hint": str(data.get("hint", "Согласись с подколом и преувеличь его до абсурда.")).strip(),
        }

    async def generate_association_pair(
        self,
        topic: str = "",
        with_technique: bool = False,
        exclude_words: list[str] | None = None,
    ) -> dict[str, Any]:
        schema = {
            "type": "OBJECT",
            "properties": {
                "word1": {"type": "STRING"},
                "word2": {"type": "STRING"},
                "technique_name": {"type": "STRING"},
                "technique_hint": {"type": "STRING"},
            },
            "required": ["word1", "word2", "technique_name", "technique_hint"],
        }
        topic_line = (
            f"Первое понятие возьми из темы «#{topic}», а второе — из совершенно другой бытовой сферы, чтобы получился смешной контраст."
            if topic and topic != "all"
            else "Возьми два максимально далёких друг от друга, но простых и знакомых каждому понятия (например: «Понедельник» и «Кактус», «Зарплата» и «Снежинка», «Начальник» и «Чайник»)."
        )
        exclude_line = ""
        if exclude_words:
            recent = ", ".join(f"«{w}»" for w in exclude_words[-25:])
            exclude_line = f"ЗАПРЕЩЕНО использовать слова из этого списка недавних раундов: {recent}.\n"

        tech_line = (
            "Также подбери 1 случайный приём юмора (Самоирония, Гипербола, Абсурдное сравнение и т.д.) и короткую подсказку."
            if with_technique
            else "Поля technique_name и technique_hint оставь пустыми строками."
        )
        prompt = (
            "Ты — тренер по импровизации и стендап-разминке «Ассоциации».\n"
            f"{self._generation_constraints_block()}\n"
            "Придумай пару из 2 простых существительных или словосочетаний для упражнения «Свяжи два слова в шутку».\n"
            f"{topic_line}\n"
            f"{exclude_line}"
            f"{tech_line}\n"
            "Верни JSON."
        )
        data = await asyncio.to_thread(self._post_json_sync, prompt, schema)
        res: dict[str, Any] = {
            "word1": str(data.get("word1", "Понедельник")).strip(),
            "word2": str(data.get("word2", "Кактус")).strip(),
            "technique": None,
        }
        if with_technique and data.get("technique_name"):
            res["technique"] = {
                "name": str(data["technique_name"]).strip(),
                "hint": str(data.get("technique_hint", "")).strip(),
            }
        return res

    async def generate_sparring_prompt(
        self,
        topic: str = "",
        with_technique: bool = False,
        previous_dialogue: list[tuple[str, str]] | None = None,
    ) -> dict[str, Any]:
        schema = {
            "type": "OBJECT",
            "properties": {
                "prompt": {"type": "STRING"},
                "context_tag": {"type": "STRING"},
                "technique_name": {"type": "STRING"},
                "technique_hint": {"type": "STRING"},
            },
            "required": ["prompt", "context_tag", "technique_name", "technique_hint"],
        }
        topic_hint = f"Тематика разговора: #{topic}." if topic and topic != "all" else "Тематика: живая бытовая ситуация, работа, дружба или свидание."
        tech_hint = (
            "Также подбери 1 комедийный приём и короткую подсказку в 1 предложение, как им отбить эту реплику."
            if with_technique
            else "Поля technique_name и technique_hint оставь пустыми строками."
        )
        history_block = ""
        if previous_dialogue:
            lines = [f"- {speaker}: «{text}»" for speaker, text in previous_dialogue]
            history_block = (
                "ИСТОРИЯ ТЕКУЩЕГО ДИАЛОГА (продолжи именно этот разговор, органично реагируя на последнюю реплику игрока):\n"
                + "\n".join(lines)
                + "\n"
            )
        prompt = (
            "Ты участвуешь в тренажёре остроумия «ИИ-спарринг».\n"
            f"Твоя роль собеседника: {self._persona_instruction()}\n"
            f"{self._generation_constraints_block()}\n"
            f"{topic_hint}\n"
            f"{history_block}"
            "Напиши ОДНУ короткую, живую разговорную реплику, провокацию, подкол или неожиданный вопрос (1–2 предложения) на русском языке, "
            "на который игроку нужно остроумно ответить с ходу.\n"
            f"{tech_hint}\n"
            "В context_tag укажи 1 слово-тег (например: подкол, свидание, офис, самоирония)."
        )
        data = await asyncio.to_thread(self._post_json_sync, prompt, schema)
        res: dict[str, Any] = {
            "prompt": str(data.get("prompt", "О, какие люди! Опять спасаешь мир или просто мимо проходил?")).strip(),
            "context_tag": str(data.get("context_tag", "")).strip().lstrip("#"),
            "technique": None,
        }
        if with_technique and data.get("technique_name"):
            res["technique"] = {
                "name": str(data["technique_name"]).strip(),
                "hint": str(data.get("technique_hint", "")).strip(),
            }
        return res

    def prepare_review(self, *, prompt_text, user_answer="", reference_answers=None,
                       mode="sit_to_phr", card_kind="link", tags=None, technique="",
                       is_sparring=False, build_on_user_answer=False, context="",
                       history=(), count=None, **_):
        """History ends before the current user turn. Never serialize the whole review."""
        count = count or self.suggestions_count
        based = build_on_user_answer and bool(user_answer.strip())
        fields = {"suggested_phrases": {"type": "ARRAY", "items": {"type": "STRING"}}}
        if based:
            fields.update(score={"type": "INTEGER"}, verdict={"type": "STRING"}, feedback={"type": "STRING"})
        schema = {"type": "OBJECT", "properties": fields, "required": list(fields)}
        if is_sparring:
            task = "Остроумно ответь собеседнику с учётом всего разговора."
        elif card_kind == "association":
            task = "Свяжи слова неожиданным сравнением или шуткой."
        elif card_kind == "quote" or mode == "phr_to_sit":
            task = "Подбери вопрос к ответу." if card_kind == "qa" else "Предложи контекст применения фразы."
        elif card_kind == "qa":
            task = "Ответь на вопрос или реплику."
        else:
            task = "Предложи естественную фразу для этого контекста."
        parts = [self._style_instruction(), self._generation_constraints_block(), task]
        parts.extend(f"{role}: {value}" for role, value in history)
        parts.append(f"Задание: {prompt_text}")
        if tags:
            parts.append("Теги: " + ", ".join(tags))
        if context:
            parts.append("Контекст: " + context)
        if technique:
            parts.append("Используй приём: " + technique)
        if self._is_humor_context(tags, is_sparring, card_kind):
            parts.append("Используй живой юмор, игру слов, неожиданные повороты без клише.")
        if based:
            parts.extend([f"Мой ответ: {user_answer}", "Улучши мой ответ. Дай score от 1 до 10, короткий verdict "
                          "и feedback из 2–3 предложений. Оцени использование приёма, если он задан."])
            if self.use_reference and reference_answers:
                parts.append("Эталоны:\n" + "\n".join(reference_answers[:5]))
        else:
            parts.append("Придумай независимые варианты с нуля без оценки.")
        parts.append(f"Ответь по-русски в JSON. В suggested_phrases дай ровно {count} разных вариантов.")
        return self.prepare("\n".join(filter(None, parts)), schema)

    async def evaluate_answer(self, prompt_text, user_answer, reference_answers=None,
                              mode="sit_to_phr", card_kind="link", tags=None, technique="",
                              is_sparring=False, build_on_user_answer=False, **options):
        request = self.prepare_review(prompt_text=prompt_text, user_answer=user_answer,
                                      reference_answers=reference_answers, mode=mode,
                                      card_kind=card_kind, tags=tags, technique=technique,
                                      is_sparring=is_sparring, build_on_user_answer=build_on_user_answer,
                                      **options)
        result = await asyncio.to_thread(self._post_json_sync, request)
        result["humor_mode"] = self._is_humor_context(tags, is_sparring, card_kind)
        return result

    async def generate_cards(self, topic: str, count: int = 5, card_kind: str = "link") -> list[dict[str, Any]]:
        schema = {
            "type": "OBJECT",
            "properties": {
                "cards": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "situation": {"type": "STRING"},
                            "phrase": {"type": "STRING"},
                            "tags": {"type": "ARRAY", "items": {"type": "STRING"}},
                        },
                        "required": ["situation", "phrase", "tags"],
                    },
                }
            },
            "required": ["cards"],
        }

        if card_kind == "qa":
            kind_instruction = (
                f"Сгенерируй ровно {count} реалистичных карточек формата «Вопрос / Реплика -> Остроумный или точный ответ» по теме «{topic}».\n"
                "В поле situation запиши сам вопрос или провокационную реплику собеседника, в phrase — сильный разговорный ответ."
            )
        elif card_kind == "quote":
            kind_instruction = (
                f"Сгенерируй ровно {count} ярких, метких и простых для запоминания цитат, афоризмов или крылатых мыслей по теме/автору «{topic}».\n"
                "Поле situation оставь пустой строкой \"\", а в phrase запиши саму цитату (при необходимости с указанием автора в конце через тире)."
            )
        else:
            kind_instruction = (
                f"Сгенерируй ровно {count} практичных карточек формата «Жизненная ситуация -> Сильная разговорная фраза» по теме «{topic}».\n"
                "Фразы должны звучать как живая устная речь, а не как канцелярит или учебник."
            )

        prompt = (
            f"Ты — эксперт по коммуникации, находчивости и юмору. Роль: {self._style_instruction()}\n"
            f"{self._generation_constraints_block()}\n"
            f"{kind_instruction}\n"
            "Для каждой карточки добавь 1–2 коротких тега на русском языке без символа # (например: ['юмор', 'работа'])."
        )

        data = await asyncio.to_thread(self._post_json_sync, prompt, schema)
        result: list[dict[str, Any]] = []
        for item in data.get("cards", []):
            sit = "" if card_kind == "quote" else str(item.get("situation", "")).strip()
            phr = str(item.get("phrase", "")).strip()
            tags = [str(t).strip().lstrip("#").lower() for t in item.get("tags", []) if str(t).strip()]
            if card_kind == "quote" and phr:
                result.append({"situation": "", "phrase": phr, "tags": tags[:2], "kind": "quote"})
            elif card_kind != "quote" and sit and phr:
                result.append({"situation": sit, "phrase": phr, "tags": tags[:2], "kind": card_kind})
        return result

    async def generate_variants_for_card(
        self,
        situation: str,
        phrase: str = "",
        card_kind: str = "link",
        existing_variants: list[str] | None = None,
        count: int = 4,
    ) -> list[str]:
        """Генерирует новые варианты ответов (или ситуаций для цитаты) для конкретной карточки из Базы."""
        schema = {
            "type": "OBJECT",
            "properties": {
                "variants": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                }
            },
            "required": ["variants"],
        }

        existing_block = ""
        clean_existing = [v.strip() for v in (existing_variants or []) if v and v.strip()]
        if clean_existing:
            listed = "\n".join(f"- {v}" for v in clean_existing[:15])
            existing_block = (
                "\nУЖЕ ЕСТЬ В БАЗЕ ПОЛЬЗОВАТЕЛЯ (категорически НЕ повторяй их и не перефразируй близко к тексту, "
                "учитывай их как ориентир по теме и тону):\n"
                f"{listed}\n"
            )

        if card_kind == "quote":
            task_block = (
                f"Дана цитата: «{phrase}».\n"
                f"Придумай ровно {count} конкретных, живых жизненных ситуаций или поводов (по 1 короткому предложению), "
                "в которых эту цитату уместно и красиво ввернуть в разговоре."
            )
        elif card_kind == "qa":
            task_block = (
                f"Дан вопрос / реплика собеседника: «{situation}».\n"
                f"Придумай ровно {count} новых, сильных и живых разговорных ответов на этот вопрос."
            )
        else:
            task_block = (
                f"Дана жизненная ситуация: «{situation}».\n"
                f"Придумай ровно {count} новых, ярких и естественных разговорных фраз, которые можно сказать в этой ситуации."
            )

        prompt = (
            f"Ты — тренер по коммуникации, находчивости и юмору. Роль: {self._style_instruction()}\n"
            f"{self._generation_constraints_block()}\n"
            f"{task_block}\n"
            f"{existing_block}"
            "Отвечай строго на русском языке в формате JSON со списком variants."
        )

        data = await asyncio.to_thread(self._post_json_sync, prompt, schema)
        existing_lower = {v.lower() for v in clean_existing}
        out: list[str] = []
        for raw_item in data.get("variants", []):
            txt = str(raw_item).strip()
            if txt and txt.lower() not in existing_lower and txt not in out:
                out.append(txt)
        return out

import asyncio
import json
import random
import time
import urllib.request
import urllib.error


class GeminiService:
    HOST = "generativelanguage." + "googleapis.com"
    BASE_URL = f"https://{HOST}/v1beta/models"
    FALLBACK_MODELS = [
        "gemini-3-flash-preview",
        "gemini-3.1-flash-lite-preview",
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
    ]

    COACH_STYLES = {
        "balanced": "Сбалансированный тренер: отметь, что сработало хорошо, и конструктивно подскажи, как усилить фразу.",
        "soft": "Мягкий поддерживающий наставник: хвали за смелость и живую подачу, замечания давай максимально деликатно.",
        "strict": "Жёсткий переговорщик: оценивай строго, без лести и воды; сразу вскрывай слабость позиции, неуверенность и штампы.",
        "humor": "Остроумный коуч: делай акцент на лёгкость, самоиронию, живость речи и умение разрядить обстановку.",
    }

    PERSONAS_MAP = {
        "skeptic": ("😒 Скептик", "отвечает с лёгким недоверием, сомневается в словах, может мягко возразить или подколоть"),
        "busy": ("⚡ Спешит / занят", "торопится, отвечает коротко и по делу, не любит воду и длинные вступления"),
        "reserved": ("😐 Сдержанный", "вежливый, но закрытый и сухой; чтобы его разговорить, нужен точный вопрос или интересный заход"),
        "debater": ("🤔 Любит поспорить", "цепляется за детали, задаёт неудобный уточняющий вопрос или выдвигает контр-аргумент"),
        "friendly": ("🙂 Открытый", "настроен доброжелательно, но ждёт инициативы от пользователя, чтобы разговор не заглох"),
    }

    def __init__(self):
        self.api_key = ""
        self.model = "gemini-3-flash-preview"
        self.suggestions_count = 3
        self.use_reference = True
        self.use_tags = True
        self.coach_style = "balanced"
        self.sparring_persona = "random"
        self.temperature = 0.75
        self.custom_prompt = ""

    def configure(
        self,
        api_key: str,
        model: str = "gemini-3-flash-preview",
        suggestions_count: int = 3,
        use_reference: bool = True,
        use_tags: bool = True,
        coach_style: str = "balanced",
        sparring_persona: str = "random",
        temperature: float = 0.75,
        custom_prompt: str = "",
    ):
        clean_key = "".join((api_key or "").split()).strip("\"'")
        self.api_key = clean_key
        m = (model or "gemini-3-flash-preview").strip()
        if m == "gemini-2.5-flash":
            m = "gemini-3-flash-preview"
        self.model = m
        self.suggestions_count = max(1, min(5, int(suggestions_count)))
        self.use_reference = bool(use_reference)
        self.use_tags = bool(use_tags)
        self.coach_style = coach_style if coach_style in self.COACH_STYLES else "balanced"
        self.sparring_persona = (
            sparring_persona
            if (sparring_persona == "random" or sparring_persona in self.PERSONAS_MAP)
            else "random"
        )
        self.temperature = max(0.1, min(1.2, float(temperature)))
        self.custom_prompt = (custom_prompt or "").strip()

    @property
    def is_configured(self) -> bool:
        return len(self.api_key) > 10

    def pick_random_persona(self) -> tuple[str, str]:
        if self.sparring_persona != "random" and self.sparring_persona in self.PERSONAS_MAP:
            return self.PERSONAS_MAP[self.sparring_persona]
        return random.choice(list(self.PERSONAS_MAP.values()))

    def _apply_custom_rules(self, base_instruction: str) -> str:
        if not self.custom_prompt:
            return base_instruction
        return f"{base_instruction}\n\nДополнительные личные пожелания пользователя:\n{self.custom_prompt}"

    @staticmethod
    def _parse_json_safe(raw_text: str):
        text = (raw_text or "").strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError as ex:
            raise RuntimeError(f"ИИ вернул некорректный формат данных. Попробуй ещё раз ({ex.msg}).")

    def _send_to_model(self, model_name: str, prompt: str, json_mode: bool) -> str:
        url = f"{self.BASE_URL}/{model_name}:generateContent"
        gen_config: dict = {"temperature": self.temperature}
        if json_mode:
            gen_config["responseMimeType"] = "application/json"

        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": gen_config,
        }

        req = urllib.request.Request(
            url=url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )

        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            data = json.loads(raw)

        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            if not text:
                raise RuntimeError("Gemini вернул пустой ответ.")
            return text
        except (KeyError, IndexError):
            raise RuntimeError("Gemini вернул пустой ответ.")

    def _post_sync(self, prompt: str, json_mode: bool = False) -> str:
        if not self.is_configured:
            raise RuntimeError("Сначала добавь бесплатный ключ Gemini API во вкладке «Настройки».")

        candidates = [self.model] + [m for m in self.FALLBACK_MODELS if m != self.model]
        last_temp_err = ""

        for m in candidates:
            try:
                return self._send_to_model(m, prompt, json_mode)
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="ignore")
                if e.code in (404, 429, 503):
                    if e.code == 404:
                        last_temp_err = f"Модель «{m}» недоступна (404)."
                    elif e.code == 429:
                        last_temp_err = "Превышен бесплатный лимит запросов Gemini (429). Подожди 20–30 секунд."
                    else:
                        last_temp_err = "Серверы Gemini временно перегружены (503). Попробуй через несколько секунд."
                    time.sleep(0.3)
                    continue
                if e.code in (400, 403):
                    raise RuntimeError("Неверный API-ключ или доступ ограничен (проверь ключ / VPN).")
                raise RuntimeError(f"Ошибка Gemini API ({e.code}): {err_body[:150]}")
            except RuntimeError:
                raise
            except Exception as e:
                raise RuntimeError(f"Нет связи с Gemini API (проверь интернет или VPN): {e}")

        raise RuntimeError(last_temp_err or "Не удалось получить ответ от Gemini. Попробуй ещё раз.")

    async def test_connection(self) -> tuple[bool, str]:
        try:
            reply = await asyncio.to_thread(
                self._post_sync,
                "Ответь одним коротким предложением на русском: связь с тренажёром речи установлена!",
                False,
            )
            return True, reply
        except Exception as ex:
            return False, str(ex)

    async def evaluate_answer(
        self,
        mode: str,
        prompt_text: str,
        user_answer: str,
        reference_variants: list[str] | None = None,
        custom_variants: list[str] | None = None,
        tags: list[str] | None = None,
        card_kind: str = "link",
    ) -> dict:
        cnt = self.suggestions_count
        style_desc = self.COACH_STYLES.get(self.coach_style, self.COACH_STYLES["balanced"])
        context_lines: list[str] = []
        rules: list[str] = [f"- Твоя роль и манера разбора: {style_desc}"]

        if self.use_reference and reference_variants:
            joined_ref = "; ".join(f"«{v}»" for v in reference_variants[:5])
            context_lines.append(
                f"⭐ ЭТАЛОННЫЕ ВАРИАНТЫ (целевые примеры удачного ответа): {joined_ref}."
            )
            rules.append(
                "- Опирайся на ⭐ эталонные варианты: оцени, насколько пользователю удалось передать "
                "заложенный в них смысл, речевой приём и точность формулировки (не требуй дословного совпадения, сравни по сути и подаче)."
            )
        else:
            rules.append(
                "- Эталонных ограничений нет: оценивай ответ свободно по тому, насколько живо, точно и убедительно он звучит."
            )

        if self.use_tags and tags:
            joined_tags = ", ".join(f"#{t}" for t in tags)
            context_lines.append(
                f"🏷️ ВЫБРАННАЯ ТЕМА / ТЕГ В ТРЕНАЖЁРЕ: {joined_tags}."
            )
            rules.append(
                "- Обязательно учитывай 🏷️ выбранную тему/тег: оцени, соответствует ли тон ответа заданной теме, и подбирай новые советы в этом же ключе."
            )

        if custom_variants:
            joined_cust = "; ".join(f"«{v}»" for v in custom_variants[:5])
            context_lines.append(
                f"Собственные прошлые заготовки пользователя по этой карточке: {joined_cust}."
            )

        rules.append(
            "- В новых советах не дублируй дословно ни текущий ответ пользователя, ни уже сохранённые варианты из базы."
        )

        extra_context = ("\n".join(context_lines) + "\n") if context_lines else ""
        rules_block = "\n".join(rules)

        if card_kind == "qa":
            if mode == "sit_to_phr":
                task_desc = (
                    f"Тип карточки: ВОПРОС — ОТВЕТ.\n"
                    f"Заданный вопрос: «{prompt_text}».\n"
                    f"{extra_context}"
                    f"Ответ пользователя: «{user_answer}»."
                )
                item_type = "новых сильных, чётких и живых вариантов ответа на этот вопрос"
            else:
                task_desc = (
                    f"Тип карточки: ВОПРОС — ОТВЕТ (обратный режим: дан ответ, нужно сформулировать исходный вопрос).\n"
                    f"Исходный ответ: «{prompt_text}».\n"
                    f"{extra_context}"
                    f"Вопрос, который предложил пользователь: «{user_answer}»."
                )
                item_type = "новых точных формулировок вопроса, к которым подходит этот ответ"
        elif card_kind == "quote":
            task_desc = (
                f"Тип карточки: ЦИТАТА / АФОРИЗМ.\n"
                f"Цитата: «{prompt_text}».\n"
                f"{extra_context}"
                f"Жизненная ситуация или контекст применения, предложенный пользователем: «{user_answer}»."
            )
            item_type = "новых конкретных жизненных ситуаций, где эту цитату уместно привести"
        else:
            if mode == "sit_to_phr":
                task_desc = (
                    f"Ситуация: «{prompt_text}».\n"
                    f"{extra_context}"
                    f"Текущий ответ пользователя (фраза): «{user_answer}»."
                )
                item_type = "новых живых вариантов фразы для этой ситуации"
            else:
                task_desc = (
                    f"Исходная фраза: «{prompt_text}».\n"
                    f"{extra_context}"
                    f"Ситуация, которую предложил пользователь: «{user_answer}»."
                )
                item_type = "новых конкретных жизненных ситуаций, где эта фраза будет звучать уместно"

        instruction = self._apply_custom_rules(
            "Ты тренер по живой коммуникации, мышлению и красноречию. Оцени ответ пользователя.\n"
            f"{task_desc}\n\n"
            "Правила оценки:\n"
            f"{rules_block}\n\n"
            "Верни строго JSON-объект с двумя полями на русском языке:\n"
            '1) "feedback": краткий разбор (2 предложения: что хорошо и как улучшить подачу).\n'
            f'2) "suggestions": массив ровно из {cnt} {item_type} '
            "(разных по подаче: например, мягче, увереннее, с лёгким юмором), без кавычек и нумерации, "
            "чтобы их можно было сразу сохранить как новые карточки."
        )
        raw = await asyncio.to_thread(self._post_sync, instruction, True)
        parsed = self._parse_json_safe(raw)

        raw_list = parsed.get("suggestions", [])
        if not isinstance(raw_list, list):
            single = str(parsed.get("improved", "")).strip()
            raw_list = [single] if single else []

        suggestions = [str(x).strip() for x in raw_list if str(x).strip()][:cnt]
        return {
            "feedback": str(parsed.get("feedback", "")).strip(),
            "suggestions": suggestions,
        }

    # --- 3-шаговый чат-спарринг с живым характером ---

    async def continue_sparring(
        self,
        situation: str,
        persona_name: str,
        persona_desc: str,
        history: list[tuple[str, str]],
        is_final_turn: bool = False,
    ) -> str:
        transcript_lines = []
        for role, msg in history:
            speaker = "Пользователь" if role == "user" else "Собеседник"
            transcript_lines.append(f"- {speaker}: «{msg}»")
        transcript = "\n".join(transcript_lines)

        ending_rule = (
            "Это финальная реплика диалога (3-й обмен): логично и естественно подведи черту под мини-разговором "
            "(например, согласись, улыбнись, коротко попрощайся или закрой тему в рамках своего характера, без новых вопросов)."
            if is_final_turn
            else "Отреагируй на последнюю фразу пользователя в своём характере (1–2 коротких живых предложения) и "
            "дай зацепку, возражение или встречный вопрос, чтобы пользователь мог сделать следующий ход."
        )

        instruction = self._apply_custom_rules(
            "Ты участвуешь в тренажёре живой речи. Отыграй роль реального собеседника.\n"
            f"Исходная ситуация или вопрос: «{situation}».\n"
            f"Твой характер в этой сцене: {persona_name} ({persona_desc}).\n\n"
            f"Ход разговора:\n{transcript}\n\n"
            "Правила:\n"
            "- Пиши строго от первого лица как живой человек в быту (без канцелярита и искусственной лести).\n"
            f"- {ending_rule}\n"
            "- Верни только саму реплику собеседника на русском языке (без кавычек и пояснений)."
        )
        return await asyncio.to_thread(self._post_sync, instruction, False)

    async def evaluate_sparring(
        self,
        situation: str,
        persona_name: str,
        history: list[tuple[str, str]],
    ) -> dict[str, str]:
        style_desc = self.COACH_STYLES.get(self.coach_style, self.COACH_STYLES["balanced"])
        transcript_lines = []
        for role, msg in history:
            speaker = "Пользователь" if role == "user" else f"Собеседник ({persona_name})"
            transcript_lines.append(f"- {speaker}: «{msg}»")
        transcript = "\n".join(transcript_lines)

        instruction = self._apply_custom_rules(
            "Ты тренер по живой коммуникации. Разбери завершённый мини-спарринг пользователя.\n"
            f"Манера разбора: {style_desc}\n"
            f"Исходная ситуация: «{situation}».\n"
            f"Характер собеседника: {persona_name}.\n\n"
            f"Диалог:\n{transcript}\n\n"
            "Верни строго JSON-объект с тремя строковыми полями на русском языке:\n"
            '1) "verdict": короткий разбор всего диалога (2–3 предложения: где пользователь удержал инициативу, '
            "как справился с характером собеседника и что можно было сказать точнее).\n"
            '2) "new_situation": одна яркая микро-ситуация из этого диалога (например, реплика-возражение собеседника), '
            "которую полезно сохранить как новую тренировочную карточку (если диалог был слишком коротким — пустая строка).\n"
            '3) "best_phrase": сильная, живая ответная фраза на эту микро-ситуацию (без кавычек).'
        )
        raw = await asyncio.to_thread(self._post_sync, instruction, True)
        parsed = self._parse_json_safe(raw)
        return {
            "verdict": str(parsed.get("verdict", "")).strip(),
            "new_situation": str(parsed.get("new_situation", "")).strip(),
            "best_phrase": str(parsed.get("best_phrase", "")).strip(),
        }

    async def generate_cards(self, topic: str, count: int = 5, card_kind: str = "link") -> list[dict]:
        if card_kind == "qa":
            schema_desc = (
                f"Сгенерируй {count} практичных карточек формата «Вопрос — Ответ» по теме/книге: «{topic}».\n"
                "Верни строго JSON-массив объектов на русском языке. Каждый объект должен содержать:\n"
                '- "situation": чёткий, жизненный вопрос (1 короткое предложение);\n'
                '- "phrase": сильный, лаконичный и убедительный ответ на этот вопрос;\n'
                '- "tags": массив из 1–2 коротких тегов на русском без символа #.'
            )
        elif card_kind == "quote":
            schema_desc = (
                f"Сгенерируй {count} ярких, ёмких цитат или афоризмов по теме/книге/автору: «{topic}».\n"
                "Верни строго JSON-массив объектов на русском языке. Каждый объект должен содержать:\n"
                '- "situation": "";\n'
                '- "phrase": сама цитата или афоризм (без лишних кавычек);\n'
                '- "tags": массив из 1–2 коротких тегов (например, фамилия автора или тема) без символа #.'
            )
        else:
            schema_desc = (
                f"Сгенерируй {count} практичных карточек для тренажёра живого общения по теме/книге: «{topic}».\n"
                "Верни строго JSON-массив объектов на русском языке. Каждый объект должен содержать:\n"
                '- "situation": конкретная жизненная ситуация (1 короткое предложение);\n'
                '- "phrase": естественная, сильная фраза для этой ситуации (без клише);\n'
                '- "tags": массив из 1–2 коротких тегов на русском без символа #.'
            )

        instruction = self._apply_custom_rules(schema_desc)
        raw = await asyncio.to_thread(self._post_sync, instruction, True)
        parsed = self._parse_json_safe(raw)
        if isinstance(parsed, dict) and isinstance(parsed.get("cards"), list):
            return parsed["cards"]
        if isinstance(parsed, list):
            return parsed
        return []

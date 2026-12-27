import asyncio
import json
import os
import random
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

HUMOR_TAGS = {
    "юмор",
    "шутка",
    "шутки",
    "ирония",
    "самоирония",
    "сарказм",
    "подкол",
    "подколы",
    "гипербола",
    "абсурд",
    "импровизация",
    "панчлайн",
    "каламбур",
    "остроумие",
}


def _is_humor_context(
    tags: list[str] | None = None,
    prompt_text: str = "",
    technique: str = "",
    coach_style: str = "",
) -> bool:
    if coach_style == "humor" or technique:
        return True
    if tags:
        normalized = {t.strip().lstrip("#").lower() for t in tags if t}
        if normalized & HUMOR_TAGS:
            return True
    return False


class GeminiService:
    def __init__(self, api_key: str = "", model: str = "gemini-3-flash-preview"):
        self.api_key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
        self.model = (model or "gemini-3-flash-preview").strip()
        self.suggestions_count = 3
        self.use_reference = True
        self.use_tags = True
        self.coach_style = "balanced"
        self.sparring_persona = "random"
        self.temperature = 0.75
        self.gen_complexity = "simple"
        self.gen_topics_hint = ""
        self.custom_prompt = ""

    def configure(self, settings: dict | None = None, **kwargs):
        data = dict(settings or {})
        data.update(kwargs)
        if "api_key" in data:
            self.api_key = str(data["api_key"] or "").strip()
        if data.get("model"):
            self.model = str(data["model"]).strip()
        if "suggestions_count" in data:
            self.suggestions_count = max(1, min(5, int(data["suggestions_count"])))
        if "use_reference" in data:
            self.use_reference = bool(data["use_reference"])
        if "use_tags" in data:
            self.use_tags = bool(data["use_tags"])
        if "coach_style" in data:
            self.coach_style = str(data["coach_style"] or "balanced")
        if "sparring_persona" in data:
            self.sparring_persona = str(data["sparring_persona"] or "random")
        if "temperature" in data:
            self.temperature = float(data["temperature"])
        if "gen_complexity" in data:
            self.gen_complexity = str(data["gen_complexity"] or "simple")
        if "gen_topics_hint" in data:
            self.gen_topics_hint = str(data["gen_topics_hint"] or "").strip()
        if "custom_prompt" in data:
            self.custom_prompt = str(data["custom_prompt"] or "").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _build_generation_rules(self) -> str:
        complexity_map = {
            "simple": (
                "УРОВЕНЬ ПРОСТОТЫ И ФАНТАЗИИ — ПРОСТОЙ И БЫТОВОЙ:\n"
                "- Используй ТОЛЬКО самые частые, повседневные, всем знакомые слова и жизненные ситуации "
                "(работа, дом, еда, транспорт, друзья, магазин, отдых).\n"
                "- СТРОГО ЗАПРЕЩЕНЫ редкие слова, научные термины, книжная лексика, абстрактные понятия и вычурные образы."
            ),
            "balanced": (
                "УРОВЕНЬ ПРОСТОТЫ И ФАНТАЗИИ — СБАЛАНСИРОВАННЫЙ:\n"
                "- Используй понятные современные слова и узнаваемые жизненные ситуации с яркими, но естественными образами."
            ),
            "creative": (
                "УРОВЕНЬ ПРОСТОТЫ И ФАНТАЗИИ — МАКСИМАЛЬНАЯ ФАНТАЗИЯ:\n"
                "- Допускаются неожиданные контрасты, смелые сравнения и нестандартные ходы, но слова должны оставаться понятными без словаря."
            ),
        }
        rules = [complexity_map.get(self.gen_complexity, complexity_map["simple"])]
        if self.gen_topics_hint:
            rules.append(f"Ориентиры и рамки от пользователя: {self.gen_topics_hint}.")
        if self.custom_prompt:
            rules.append(f"Доп. правила пользователя: {self.custom_prompt}.")
        return "\n".join(rules)

    def _generation_temp(self) -> float:
        if self.gen_complexity == "simple":
            return 0.65
        if self.gen_complexity == "balanced":
            return 0.8
        return 0.95

    def _build_endpoint_url(self, model_name: str | None = None) -> str:
        target_model = (model_name or self.model).strip()
        safe_model = urllib.parse.quote(target_model, safe="")
        safe_key = urllib.parse.quote(self.api_key.strip(), safe="")
        host = "".join(["https://", "generativelanguage.", "googleapis.com"])
        return f"{host}/v1beta/models/{safe_model}:generateContent?key={safe_key}"

    def _post_json_sync(self, prompt: str, temperature: float | None = None) -> dict[str, Any]:
        if not self.api_key:
            raise ValueError("API-ключ Gemini не указан. Добавь его в Настройках.")

        temp = self.temperature if temperature is None else float(temperature)
        models_to_try = [self.model]
        if self.model != "gemini-3.1-flash-lite-preview":
            models_to_try.append("gemini-3.1-flash-lite-preview")

        last_err: Exception | None = None
        for current_model in models_to_try:
            url = self._build_endpoint_url(current_model)
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": temp,
                    "responseMimeType": "application/json",
                },
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                text = raw["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text)
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    last_err = RuntimeError(
                        "Исчерпан бесплатный лимит запросов Gemini (429). Подожди 1 минуту или переключи модель на Flash-Lite в Настройках."
                    )
                    continue
                err_body = e.read().decode("utf-8", errors="ignore")
                raise RuntimeError(f"Ошибка Gemini API ({e.code}): {err_body[:180]}") from e
            except Exception as e:
                raise RuntimeError(f"Сетевая ошибка при обращении к Gemini: {e}") from e

        raise last_err or RuntimeError("Не удалось получить ответ от Gemini.")

    async def test_connection(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "API-ключ пустой. Вставь ключ Gemini."
        try:
            data = await asyncio.to_thread(
                self._post_json_sync,
                'Ответь строго JSON: {"status": "ok"}',
                0.1,
            )
            if isinstance(data, dict):
                return True, f"Подключено к {self.model}!"
            return False, "Неожиданный ответ от сервера Gemini."
        except Exception as ex:
            return False, str(ex)

    async def generate_comedy_technique(self, context_hint: str = "") -> dict[str, str]:
        ctx = f"Контекст задания: {context_hint}." if context_hint else ""
        gen_rules = self._build_generation_rules()
        seed = random.randint(1, 100000)
        prompt = f"""Придумай ОДИН понятный комедийный или импровизационный приём для ответа в разговоре (seed: {seed}).
{ctx}
{gen_rules}
Это может быть самоирония, гипербола, правило «Да, и...», перевёртыш, буквальное восприятие метафоры, ложный пафос или смена масштаба.
Дай короткое название приёма (2-4 слова) и 1 простое предложение-подсказку, как его применить прямо сейчас.

Верни строго JSON:
{{
  "name": "<название приёма>",
  "hint": "<короткая понятная инструкция 1 предложение>"
}}"""
        data = await asyncio.to_thread(self._post_json_sync, prompt, self._generation_temp())
        name = str(data.get("name", "")).strip()
        hint = str(data.get("hint", "")).strip()
        if not name or not hint:
            raise RuntimeError("ИИ не вернул описание приёма. Нажми «Повторить».")
        return {"name": name, "hint": hint}

    async def generate_association_pair(
        self,
        topic: str = "",
        with_technique: bool = False,
        exclude_words: list[str] | None = None,
    ) -> dict[str, Any]:
        rare_starts = {"Ё", "Й", "Ц", "Щ", "Ъ", "Ы", "Ь", "Э", "Ю", "Я"}
        letters = [chr(code) for code in range(ord("А"), ord("Я") + 1) if chr(code) not in rare_starts]
        start_letter = random.choice(letters)

        topic_hint = (
            f"Первое понятие возьми из темы «#{topic}» (желательно на букву «{start_letter}»), а второе подбери из повседневной жизни так, чтобы их было легко и смешно сравнить."
            if topic and topic != "all"
            else f"Первое понятие должно начинаться на букву «{start_letter}» (жизненная ситуация, роль, место или привычка), а второе подбери из другой сферы жизни так, чтобы между ними была явная скрытая связь."
        )
        banned = [w.strip() for w in (exclude_words or []) if w and w.strip()]
        banned_rule = (
            f"\nСТРОГО ЗАПРЕЩЕНО повторять эти слова (они уже выпадали): {', '.join(banned[-24:])}."
            if banned
            else ""
        )
        tech_field = (
            ',\n  "technique_name": "<название комедийного приёма>",\n  "technique_hint": "<подсказка 1 предложение как связать слова этим приёмом>"'
            if with_technique
            else ""
        )
        gen_rules = self._build_generation_rules()
        seed = random.randint(1, 1000000)
        prompt = f"""Придумай пару из ДВУХ простых, понятных понятий (по 1-2 слова каждое) для стендап-разминки по формуле «X — это как Y, только...» (seed: {seed}).
{topic_hint}
{gen_rules}{banned_rule}

Главное правило осмысленности:
- Не бери два случайных предмета без связи.
- У пары ОБЯЗАТЕЛЬНО должна быть общая точка опоры (общая эмоция, проблема, ожидание, спешка или поведение), чтобы человек за 10 секунд мог придумать меткое жизненное сравнение или шутку.
- Первое слово — жизненная ситуация или роль, второе — яркий бытовой образ или явление с похожим характером.

Верни строго JSON:
{{
  "word1": "<первое понятие>",
  "word2": "<второе понятие>"{tech_field}
}}"""
        temp = max(0.82, self._generation_temp())
        data = await asyncio.to_thread(self._post_json_sync, prompt, temp)
        w1 = str(data.get("word1", "")).strip()
        w2 = str(data.get("word2", "")).strip()
        if not w1 or not w2:
            raise RuntimeError("ИИ не сгенерировал пару слов. Нажми «Повторить».")
        res: dict[str, Any] = {"word1": w1, "word2": w2}
        if with_technique:
            t_name = str(data.get("technique_name", "")).strip()
            t_hint = str(data.get("technique_hint", "")).strip()
            if t_name and t_hint:
                res["technique"] = {"name": t_name, "hint": t_hint}
        return res

    async def generate_sparring_prompt(
        self,
        topic: str = "",
        with_technique: bool = False,
        previous_dialogue: list[tuple[str, str]] | None = None,
    ) -> dict[str, Any]:
        persona_map = {
            "skeptic": "скептик (выражает недоверие, ловит на слове, подкалывает)",
            "busy": "вечно спешащий человек (отвечает резко, коротко, нетерпеливо)",
            "reserved": "сдержанный, закрытый собеседник (малоэмоциональный, сухой)",
            "debater": "любитель поспорить и подвергнуть всё сомнению",
            "friendly": "открытый дружелюбный собеседник, который ждёт инициативы и шутки",
            "random": "случайный жизненный собеседник (друг, коллега, бариста, попутчик или знакомый)",
        }
        persona_desc = persona_map.get(self.sparring_persona, persona_map["random"])
        topic_hint = (
            f"Тематика/контекст: #{topic}."
            if topic and topic != "all"
            else "Тематика: повседневное общение, работа, друзья, свидания, неловкие ситуации."
        )
        tech_field = (
            ',\n  "technique_name": "<название комедийного приёма для ответа>",\n  "technique_hint": "<подсказка 1 предложение как отбить эту реплику>"'
            if with_technique
            else ""
        )
        gen_rules = self._build_generation_rules()
        seed = random.randint(1, 100000)

        if previous_dialogue:
            history_block = "\n".join(f"{speaker}: {msg}" for speaker, msg in previous_dialogue[-4:])
            prompt = f"""Ты — остроумный спарринг-партнёр ({persona_desc}) для тренировки импровизации и юмора (seed: {seed}).
Идёт живой диалог:
{history_block}

{gen_rules}
Придумай короткую, живую ответную реплику собеседника (1-2 предложения), которая развивает диалог и подкидывает пользователю новый повод для шутки или контр-ответа. Не закрывай диалог, оставь зацепку.

Верни строго JSON:
{{
  "prompt": "<новая реплика собеседника>",
  "context_tag": "<короткий тег темы одним словом>"{tech_field}
}}"""
        else:
            prompt = f"""Ты — спарринг-партнёр ({persona_desc}) для тренировки остроумия, быстрой реакции и юмора (seed: {seed}).
Придумай ОДНУ свежую, жизненную провокационную реплику собеседника, лёгкий подкол или неловкую ситуацию (1-2 предложения), на которую нужно быстро и смешно ответить.
{topic_hint}
{gen_rules}
Избегай грубых оскорблений и банальных анекдотов. Реплика должна звучать как живая речь.

Верни строго JSON:
{{
  "prompt": "<реплика собеседника или описание неловкой ситуации>",
  "context_tag": "<короткий тег темы одним словом>"{tech_field}
}}"""

        data = await asyncio.to_thread(self._post_json_sync, prompt, max(0.8, self._generation_temp()))
        prompt_val = str(data.get("prompt", "")).strip()
        if not prompt_val:
            raise RuntimeError("ИИ не вернул реплику собеседника. Нажми «Повторить».")

        res: dict[str, Any] = {
            "prompt": prompt_val,
            "context_tag": str(data.get("context_tag", "юмор")).strip().lstrip("#").lower() or "юмор",
        }
        if with_technique:
            t_name = str(data.get("technique_name", "")).strip()
            t_hint = str(data.get("technique_hint", "")).strip()
            if t_name and t_hint:
                res["technique"] = {"name": t_name, "hint": t_hint}
        return res

    async def evaluate_answer(
        self,
        prompt_text: str,
        user_answer: str,
        reference_answers: list[str] | None = None,
        mode: str = "sit_to_phr",
        card_kind: str = "link",
        tags: list[str] | None = None,
        technique: str = "",
        is_sparring: bool = False,
        build_on_user_answer: bool = False,
    ) -> dict[str, Any]:
        refs = [r.strip() for r in (reference_answers or []) if r and r.strip()] if self.use_reference else []
        refs_block = "\n".join(f"- {r}" for r in refs) if refs else "Нет эталонов."
        active_tags = [f"#{t.lstrip('#')}" for t in (tags or []) if t] if self.use_tags else []
        tags_str = ", ".join(active_tags) if active_tags else "без тегов"

        humor_mode = (
            is_sparring
            or card_kind == "association"
            or _is_humor_context(
                tags=active_tags if self.use_tags else [],
                prompt_text=prompt_text,
                technique=technique,
                coach_style=self.coach_style,
            )
        )
        has_user_answer = bool((user_answer or "").strip())
        n_sug = self.suggestions_count
        gen_rules = self._build_generation_rules()

        if card_kind == "association":
            task_desc = "Разминка ассоциаций: пользователь связывает два понятия в одну короткую шутку или сравнение."
        elif is_sparring:
            task_desc = "ИИ-спарринг: пользователь с ходу отвечает на неожиданный подкол или неловкую ситуацию."
        elif card_kind == "qa":
            task_desc = "Пользователь отвечает на реплику или вопрос собеседника."
        elif card_kind == "quote":
            task_desc = "Пользователь работает с цитатой/афоризмом."
        else:
            task_desc = (
                "Пользователь подбирает реплику под ситуацию."
                if mode == "sit_to_phr"
                else "Пользователь придумывает ситуацию под заданную фразу."
            )

        style_map = {
            "soft": "Тон разбора: максимально поддерживающий и мягкий.",
            "strict": "Тон разбора: жёсткий переговорщик, требовательный и честный, без воды.",
            "humor": "Тон разбора: лёгкий, живой и с юмором.",
            "balanced": "Тон разбора: дружелюбный, конструктивный и по делу.",
        }
        coach_tone = style_map.get(self.coach_style, style_map["balanced"])
        tech_rule = (
            f"\nОБЯЗАТЕЛЬНОЕ УСЛОВИЕ РАУНДА: пользователь должен был использовать приём «{technique}». "
            f"Проверь попадание в этот приём и отметь это в feedback."
            if technique
            else ""
        )

        if has_user_answer and build_on_user_answer:
            sug_origin_rule = (
                "\nВАЖНО ПО ВАРИАНТАМ (suggested_phrases): опирайся на идею и заход из ответа пользователя — "
                "докрути, усиль и отшлифуй его мысль в более яркой или точной форме."
            )
        else:
            sug_origin_rule = (
                "\nВАЖНО ПО ВАРИАНТАМ (suggested_phrases): придумывай варианты ПОЛНОСТЬЮ С НУЛЯ, "
                "не опираясь на ответ пользователя и не перефразируя его слова — дай свежие, самостоятельные идеи."
            )

        if humor_mode:
            role_instruction = (
                "Ты — опытный комедийный автор и тренер по импровизации и остроумию.\n"
                "РЕЖИМ ЮМОРА АКТИВЕН.\n"
                f"{coach_tone}\n"
                f"{gen_rules}\n"
                "Правила:\n"
                "1. НЕ снижай оценку за абсурд, преувеличение, нелогичность или сарказм — в юморе это плюс.\n"
                "2. Оценивай неожиданность поворота (панчлайн), образность, самоиронию и лёгкость подачи.\n"
                "3. Если пользователь не успел ответить (пустой ответ), поставь score = 0, поддержи в feedback и сразу дай крутые добивки.\n"
                f"4. В поле suggested_phrases ВСЕГДА предложи ровно {n_sug} яркие, готовые к использованию добивки "
                "в разных комедийных приёмах. Пиши только сами реплики без пояснений в скобках."
                f"{tech_rule}{sug_origin_rule}"
            )
            temp = max(0.8, self._generation_temp())
        else:
            role_instruction = (
                "Ты — тренер по живой разговорной речи и коммуникации.\n"
                f"{coach_tone}\n"
                f"{gen_rules}\n"
                "Правила:\n"
                "1. Оцени естественность, точность попадания в контекст и выразительность ответа.\n"
                "2. Если ответ пустой, поставь score = 0 и предложи естественные варианты ответа.\n"
                f"3. В поле suggested_phrases предложи ровно {n_sug} живых варианта ответа без пояснений."
                f"{tech_rule}{sug_origin_rule}"
            )
            temp = self._generation_temp()

        user_ans_display = user_answer.strip() if has_user_answer else "[Пользователь не успел ввести ответ]"

        prompt = f"""{role_instruction}

Тип задания: {task_desc}
Теги карточки: {tags_str}
Задание: {prompt_text}
Ответ пользователя: {user_ans_display}
Эталоны из базы пользователя:
{refs_block}

Верни строго JSON:
{{
  "score": <целое число от 0 до 10, где 0 если ответ пустой>,
  "verdict": "<короткий вердикт 3-6 слов>",
  "feedback": "<1-2 конкретных предложения разбора: что сработало и как усилить>",
  "suggested_phrases": ["<вариант 1>", "<вариант 2>"]
}}"""

        data = await asyncio.to_thread(self._post_json_sync, prompt, temp)
        raw_score = int(data.get("score", 7 if has_user_answer else 0))
        score = 0 if not has_user_answer else max(1, min(10, raw_score))
        verdict = str(data.get("verdict", "Хорошая попытка" if has_user_answer else "Время вышло — держи варианты")).strip()
        feedback = str(data.get("feedback", "")).strip()
        suggestions = [
            str(s).strip()
            for s in data.get("suggested_phrases", [])
            if str(s).strip()
        ][:n_sug]

        return {
            "score": score,
            "verdict": verdict,
            "feedback": feedback,
            "suggested_phrases": suggestions,
            "humor_mode": humor_mode,
        }

    async def generate_cards(
        self,
        topic: str,
        count: int = 5,
        card_kind: str = "link",
        tags: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        count = max(1, min(15, int(count)))
        humor_mode = _is_humor_context(
            tags=tags,
            prompt_text=topic,
            coach_style=self.coach_style,
        )
        style_hint = (
            "Используй приёмы комедии: самоиронию, гиперболу, неожиданный перевёртыш и лёгкий абсурд. "
            "Избегай банальных анекдотов и шаблонных фраз."
            if humor_mode
            else "Фразы должны звучать как живая современная разговорная речь без канцелярита."
        )
        gen_rules = self._build_generation_rules()

        prompt = f"""Сгенерируй {count} карточек для тренажёра разговорной речи.
Тема/запрос: {topic}
Тип карточек: {card_kind} ("link" — ситуация и фраза; "qa" — реплика/вопрос собеседника и ответ; "quote" — меткая цитата/афоризм, поле situation оставь пустым "").
{style_hint}
{gen_rules}

Верни строго JSON:
{{
  "cards": [
    {{
      "situation": "<ситуация или реплика собеседника (пусто для quote)>",
      "phrase": "<ответная реплика или цитата>",
      "tags": ["<тег1>", "<тег2>"]
    }}
  ]
}}"""

        data = await asyncio.to_thread(
            self._post_json_sync,
            prompt,
            max(0.8, self._generation_temp()) if humor_mode else self._generation_temp(),
        )
        result = []
        for item in data.get("cards", []):
            phrase = str(item.get("phrase", "")).strip()
            situation = "" if card_kind == "quote" else str(item.get("situation", "")).strip()
            if not phrase:
                continue
            if card_kind != "quote" and not situation:
                continue
            raw_tags = [str(t).strip().lstrip("#").lower() for t in item.get("tags", []) if str(t).strip()]
            if humor_mode and "юмор" not in raw_tags:
                raw_tags.insert(0, "юмор")
            result.append(
                {
                    "kind": card_kind,
                    "situation": situation,
                    "phrase": phrase,
                    "tags": raw_tags[:5],
                }
            )
        return result


GeminiAIService = GeminiService

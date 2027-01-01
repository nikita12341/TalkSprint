import json
from uuid import uuid4
from core.providers import MODELS
from datetime import date, timedelta
import flet as ft
from models.link_model import SituationPhraseLink, parse_tags
from core.defaults import DEFAULT_LINKS


class LinkRepository:
    VALID_KINDS = ("link", "qa", "quote")

    def __init__(self):
        self.prefs = ft.SharedPreferences()
        self.pending = []
        self.load_error = ""
        self.links: list[SituationPhraseLink] = []

    @classmethod
    def normalize_kind(cls, kind: str | None, situation: str = "") -> str:
        k = (kind or "").strip().lower()
        if k in cls.VALID_KINDS:
            return k
        return "quote" if not situation.strip() else "link"

    parse_tags = staticmethod(parse_tags)

    def card_tags(self, kind, context):
        return parse_tags([t for item in self.links
                           if item.kind == kind and item.situation.casefold() == context.strip().casefold()
                           for t in item.tags]) if context.strip() else []

    @staticmethod
    def _decode(data):
        if isinstance(data, list):
            data = {"links": data}
        if not isinstance(data, dict) or not isinstance(data.get("links"), list):
            raise ValueError("Нет списка карточек")
        if int(data.get("version", 3)) > 4:
            raise ValueError("Обновите приложение для этой версии базы")
        links = [SituationPhraseLink.from_dict(row) for row in data["links"]]
        if len({x.id for x in links}) != len(links):
            raise ValueError("Повторяются идентификаторы записей")
        pending = data.get("pending", [])
        if not isinstance(pending, list):
            raise ValueError("Ошибка списка разборов")
        for review in pending:
            if not isinstance(review, dict) or not all(isinstance(review.get(k), str)
                    for k in ("id", "prompt_text", "user_answer", "card_kind", "mode")):
                raise ValueError("Ошибка отложенного разбора")
            if (not review["id"] or not review["prompt_text"].strip()
                    or review["card_kind"] not in ("link", "qa", "quote", "association")
                    or review["mode"] not in ("sit_to_phr", "phr_to_sit")
                    or any(not isinstance(review.get(k, ""), str) for k in ("technique", "context"))
                    or any(not isinstance(review.get(k, False), bool) for k in ("is_sparring", "build_on_user_answer"))):
                raise ValueError("Неверные параметры разбора")
            for key in ("tags", "selected_tags", "reference_answers", "ids"):
                seq = review.get(key, [])
                if not isinstance(seq, list) or not all(isinstance(v, str) for v in seq):
                    raise ValueError("Ошибка полей разбора")
            history = review.get("history", [])
            if not isinstance(history, list) or not all(isinstance(turn, list) and len(turn) == 2
                    and all(isinstance(v, str) for v in turn) for turn in history):
                raise ValueError("Ошибка истории")
        if len({r["id"] for r in pending}) != len(pending):
            raise ValueError("Повторяются отложенные разборы")
        return links, pending

    async def load(self):
        raw = await self.prefs.get("my_links")
        if raw is None:
            self.links = [SituationPhraseLink.from_dict(x.to_dict()) for x in DEFAULT_LINKS]
            await self.save()
            return
        try:
            data = json.loads(raw) if isinstance(raw, str) else raw
            self.links, self.pending = self._decode(data)
        except (ValueError, TypeError, OverflowError) as error:
            self.load_error = f"База не открылась. Исходные данные сохранены. {error}"
            return
        if isinstance(data, list):
            await self.prefs.set("links_before_v4", raw)
            await self.save()

    def _data(self):
        return {"version": 4, "links": [x.to_dict() for x in self.links], "pending": self.pending}

    async def save(self):
        if self.load_error:
            raise ValueError(self.load_error)
        await self.prefs.set("my_links", json.dumps(self._data(), ensure_ascii=False))

    async def defer(self, review):
        self.pending = [review] + [r for r in self.pending if r["id"] != review["id"]]
        await self.save()

    async def resolve(self, review_id):
        self.pending = [r for r in self.pending if r["id"] != review_id]
        await self.save()

    async def update_round(self, ids, delta=0, *, completed=False):
        for item in self.links:
            if item.id in ids and not item.is_draft:
                item.weight = min(10, max(1, item.weight + delta))
                if completed:
                    item.practiced_count += 1
        await self.save()

    # --- Экспорт и импорт базы ---

    async def export_to_json(self) -> str:
        act = await self.get_activity_stats()
        last_date = await self.prefs.get("stat_last_date") or ""
        payload = {
            "app": "TalkSprint",
            **self._data(),
            "stats": {
                "streak": act["streak"],
                "best_score": act["best_score"],
                "today_count": act["today_count"],
                "last_date": str(last_date),
            },
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    async def import_from_json(self, raw_text: str) -> tuple[bool, str]:
        text = (raw_text or "").strip()
        if not text:
            return False, "Буфер обмена пуст. Сначала скопируй резервный JSON."

        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return False, "Неверный формат JSON. Проверь, что текст скопирован полностью."

        try:
            incoming_links, pending = self._decode(parsed)
            if isinstance(parsed, dict) and "stats" in parsed:
                stats = parsed["stats"]
                if not isinstance(stats, dict):
                    raise ValueError("Ошибка статистики")
                for key in ("streak", "best_score", "today_count"):
                    if int(stats.get(key, 0)) < 0:
                        raise ValueError("Отрицательный счётчик")
                if stats.get("last_date"):
                    date.fromisoformat(stats["last_date"])
        except (ValueError, TypeError, OverflowError) as error:
            return False, f"Импорт отменён. {error}"
        if not incoming_links and not pending and not (isinstance(parsed, dict) and "stats" in parsed):
            return False, "В файле нет записей."
        if self.load_error:
            await self.prefs.set("damaged_links", await self.prefs.get("my_links"))
            self.load_error = ""
        stats_restored = False
        if isinstance(parsed, dict) and isinstance(parsed.get("stats"), dict):
            st = parsed["stats"]
            cur = await self.get_activity_stats()
            try:
                imp_streak = max(cur["streak"], int(st.get("streak", 0)))
                imp_best = max(cur["best_score"], int(st.get("best_score", 0)))
                imp_today = int(st.get("today_count", 0))
                imp_date = str(st.get("last_date", "")).strip()

                today_str = date.today().isoformat()
                cur_date = await self.prefs.get("stat_last_date") or ""

                await self.prefs.set("stat_streak", str(imp_streak))
                await self.prefs.set("stat_best_score", str(imp_best))

                if imp_date == today_str:
                    merged_today = max(cur["today_count"], imp_today)
                    await self.prefs.set("stat_today_count", str(merged_today))
                    await self.prefs.set("stat_last_date", today_str)
                elif not cur_date and imp_date:
                    await self.prefs.set("stat_today_count", str(imp_today))
                    await self.prefs.set("stat_last_date", imp_date)

                stats_restored = True
            except (ValueError, TypeError):
                pass

        existing_map: dict[tuple[str, str, str], SituationPhraseLink] = {
            (
                item.kind,
                item.situation.strip().lower(),
                item.phrase.strip().lower(),
            ): item
            for item in self.links
        }

        added_count = 0
        merged_count = 0

        occupied = {x.id for x in self.links}
        remap = {}
        additions = []
        for incoming in incoming_links:
            key = (incoming.kind, incoming.situation.lower(), incoming.phrase.lower())
            if key in existing_map:
                target = existing_map[key]
                remap[incoming.id] = target.id
                target.practiced_count = max(target.practiced_count, incoming.practiced_count)
                target.weight = incoming.weight
                target.tags = self.parse_tags(target.tags + incoming.tags)
                target.is_ai = target.is_ai or incoming.is_ai
                target.is_reference = target.is_reference or incoming.is_reference
                merged_count += 1
            else:
                if incoming.id in occupied:
                    remap[incoming.id] = incoming.id = uuid4().hex
                occupied.add(incoming.id)
                additions.append(incoming)
                existing_map[key] = incoming
                added_count += 1

        self.links[:0] = additions
        known = {r["id"] for r in self.pending}
        for review in pending:
            if review["id"] not in known:
                review["ids"] = [remap.get(i, i) for i in review.get("ids", [])]
                self.pending.append(review)
                known.add(review["id"])

        await self.save()
        extra = " Прогресс (серия и рекорд) восстановлен." if stats_restored else ""
        return True, f"Добавлено новых: {added_count}, обновлено: {merged_count}.{extra}"

    def get_all_tags(self) -> list[str]:
        return sorted(parse_tags([t for x in self.links for t in x.tags]), key=str.casefold)

    def exists(
        self,
        situation: str,
        phrase: str,
        exclude: SituationPhraseLink | None = None,
        kind: str = "link",
    ) -> bool:
        k = self.normalize_kind(kind, situation)
        s = "" if k == "quote" else situation.strip().lower()
        p = phrase.strip().lower()
        for item in self.links:
            if exclude is not None and item is exclude:
                continue
            item_s = "" if item.kind == "quote" else item.situation.strip().lower()
            if item.kind == k and item_s == s and item.phrase.strip().lower() == p:
                return True
        return False

    async def add_link(
        self,
        situation: str,
        phrase: str,
        tags: str | list[str] = "",
        is_ai: bool = False,
        is_reference: bool = False,
        kind: str = "link",
    ) -> bool:
        k = self.normalize_kind(kind, situation)
        s = situation.strip()
        if k == "quote" and s:
            k = "link"
        p = phrase.strip()
        t_list = self.parse_tags(tags)

        if not (p or s):
            return False
        if self.exists(s, p, kind=k):
            return False

        new_link = SituationPhraseLink(
            situation=s,
            phrase=p,
            weight=6,
            practiced_count=0,
            tags=t_list,
            is_ai=is_ai,
            is_reference=is_reference,
            kind=k,
        )
        self.links.insert(0, new_link)
        await self.save()
        return True

    async def restore_link(self, link: SituationPhraseLink, index: int | None = None) -> bool:
        if self.exists(link.situation, link.phrase, kind=link.kind):
            return False
        if index is not None and 0 <= index <= len(self.links):
            self.links.insert(index, link)
        else:
            self.links.append(link)
        await self.save()
        return True

    async def update_link(
        self,
        link: SituationPhraseLink,
        new_situation: str,
        new_phrase: str,
        new_tags: str | list[str] = "",
        is_reference: bool | None = None,
        new_kind: str | None = None,
    ) -> bool:
        raw_s = new_situation.strip()
        p = new_phrase.strip()
        if not (p or raw_s):
            return False

        if new_kind is not None:
            k = self.normalize_kind(new_kind, raw_s)
        elif link.kind == "quote" and raw_s:
            k = "link"
        else:
            k = self.normalize_kind(link.kind, raw_s)

        s = raw_s
        if s and k == "quote":
            k = "link"

        t_list = self.parse_tags(new_tags)
        ref_val = link.is_reference if is_reference is None else bool(is_reference)

        if (
            link.kind == k
            and link.situation == s
            and link.phrase == p
            and link.tags == t_list
            and link.is_reference == ref_val
        ):
            return True

        if self.exists(s, p, exclude=link, kind=k):
            return False

        if link.kind == "quote" and k == "link" and s:
            return await self.add_link(s, p, t_list, link.is_ai, ref_val, "link")
        link.kind = k
        link.situation = s
        link.phrase = p
        link.tags = t_list
        link.is_reference = ref_val
        await self.save()
        return True

    async def toggle_reference(self, link: SituationPhraseLink):
        link.is_reference = not link.is_reference
        await self.save()

    async def rename_situation(self, old_situation: str, new_situation: str, kind: str | None = None):
        new_s = new_situation.strip()
        if not new_s or old_situation == new_s:
            return

        target_map: dict[tuple[str, str], SituationPhraseLink] = {
            (item.kind, item.phrase.strip().lower()): item
            for item in self.links
            if item.situation.casefold() == new_s.casefold() and item.situation.casefold() != old_situation.casefold() and item.kind != "quote"
        }

        updated_links: list[SituationPhraseLink] = []
        for item in self.links:
            if item.kind != "quote" and item.situation.casefold() == old_situation.casefold() and (kind is None or item.kind == kind):
                key = (item.kind, item.phrase.strip().lower())
                if key in target_map:
                    existing = target_map[key]
                    for review in self.pending:
                        review["ids"] = list(dict.fromkeys(
                            existing.id if ref == item.id else ref for ref in review.get("ids", [])))
                    existing.practiced_count += item.practiced_count
                    existing.weight = max(existing.weight, item.weight)
                    existing.tags = self.parse_tags(existing.tags + item.tags)
                    existing.is_ai = existing.is_ai or item.is_ai
                    existing.is_reference = existing.is_reference or item.is_reference
                    continue
                item.situation = new_s
            updated_links.append(item)

        self.links = updated_links
        await self.save()

    async def remove_link(self, link: SituationPhraseLink) -> int | None:
        for idx, item in enumerate(self.links):
            if item is link:
                self.links.pop(idx)
                await self.save()
                return idx
        return None

    async def adjust_weight(
        self,
        mode: str,
        prompt: str,
        delta: int,
        kind_filter: str = "all",
        tag_filter: str = "all",
    ):
        changed = False
        for item in self.links:
            if kind_filter != "all" and item.kind != kind_filter:
                continue
            if tag_filter and tag_filter != "all" and tag_filter not in item.tags:
                continue
            if mode == "sit_to_phr":
                matched = (item.kind != "quote" and item.situation == prompt)
            else:
                matched = (item.phrase == prompt)

            if matched:
                item.weight = max(1, min(10, item.weight + delta))
                item.practiced_count += 1
                changed = True
        if changed:
            await self.save()

    def get_all(self) -> list[SituationPhraseLink]:
        return self.links

    # --- Статистика активности ---

    async def get_activity_stats(self) -> dict[str, int]:
        today_str = date.today().isoformat()
        yesterday_str = (date.today() - timedelta(days=1)).isoformat()

        last_date = await self.prefs.get("stat_last_date") or ""
        try:
            streak = int(await self.prefs.get("stat_streak") or 0)
        except ValueError:
            streak = 0
        try:
            best_score = int(await self.prefs.get("stat_best_score") or 0)
        except ValueError:
            best_score = 0
        try:
            today_count = int(await self.prefs.get("stat_today_count") or 0)
        except ValueError:
            today_count = 0

        if last_date != today_str:
            today_count = 0
            if last_date != yesterday_str:
                streak = 0

        return {
            "streak": streak,
            "best_score": best_score,
            "today_count": today_count,
        }

    async def record_practice(self, current_session_score: int = 0) -> dict[str, int]:
        today_str = date.today().isoformat()
        yesterday_str = (date.today() - timedelta(days=1)).isoformat()

        last_date = await self.prefs.get("stat_last_date") or ""
        try:
            streak = int(await self.prefs.get("stat_streak") or 0)
        except ValueError:
            streak = 0
        try:
            best_score = int(await self.prefs.get("stat_best_score") or 0)
        except ValueError:
            best_score = 0
        try:
            today_count = int(await self.prefs.get("stat_today_count") or 0)
        except ValueError:
            today_count = 0

        if last_date == today_str:
            today_count += 1
        elif last_date == yesterday_str:
            streak += 1
            today_count = 1
        else:
            streak = 1
            today_count = 1

        if current_session_score > best_score:
            best_score = current_session_score

        await self.prefs.set("stat_last_date", today_str)
        await self.prefs.set("stat_streak", str(streak))
        await self.prefs.set("stat_best_score", str(best_score))
        await self.prefs.set("stat_today_count", str(today_count))

        return {
            "streak": streak,
            "best_score": best_score,
            "today_count": today_count,
        }

    # --- Настройки уведомлений ---

    async def get_notification_settings(self) -> tuple[bool, int, bool]:
        enabled_raw = await self.prefs.get("notif_enabled")
        hours_raw = await self.prefs.get("notif_hours")
        with_phrase_raw = await self.prefs.get("notif_with_phrase")

        enabled = True if enabled_raw is None else (str(enabled_raw).lower() == "true")
        with_phrase = False if with_phrase_raw is None else (str(with_phrase_raw).lower() == "true")
        try:
            hours = int(hours_raw) if hours_raw is not None else 24
        except ValueError:
            hours = 24
        return enabled, hours, with_phrase

    async def save_notification_settings(self, enabled: bool, hours: int, with_phrase: bool):
        await self.prefs.set("notif_enabled", "true" if enabled else "false")
        await self.prefs.set("notif_hours", str(hours))
        await self.prefs.set("notif_with_phrase", "true" if with_phrase else "false")

    # --- Настройки таймера тренажёра ---

    async def get_round_duration(self) -> int:
        raw = await self.prefs.get("trainer_round_duration")
        if raw is None:
            return 15
        try:
            val = int(raw)
            return val if (val == 0 or 3 <= val <= 300) else 15
        except ValueError:
            return 15

    async def save_round_duration(self, seconds: int):
        await self.prefs.set("trainer_round_duration", str(int(seconds)))

    # --- Настройки Gemini API ---

    async def get_ai_settings(self) -> dict:
        provider = await self.prefs.get("ai_provider") or "gemini"
        if provider not in MODELS:
            provider = "gemini"
        api_key = await self.prefs.get(provider + "_api_key") or ""
        model = await self.prefs.get(provider + "_model") or MODELS[provider][0]
        use_ref_raw = await self.prefs.get("gemini_use_reference")
        use_tags_raw = await self.prefs.get("gemini_use_tags")
        use_reference = True if use_ref_raw is None else (str(use_ref_raw).lower() == "true")
        use_tags = True if use_tags_raw is None else (str(use_tags_raw).lower() == "true")

        try:
            count = int(await self.prefs.get("gemini_suggestions_count") or 3)
        except ValueError:
            count = 3
        count = max(1, min(5, count))

        coach_style = await self.prefs.get("gemini_coach_style") or "balanced"
        sparring_persona = await self.prefs.get("gemini_sparring_persona") or "random"
        try:
            temperature = float(await self.prefs.get("gemini_temperature") or 0.75)
        except ValueError:
            temperature = 0.75
        custom_prompt = await self.prefs.get("gemini_custom_prompt") or ""
        gen_complexity = await self.prefs.get("gemini_gen_complexity") or "simple"
        gen_topics_hint = await self.prefs.get("gemini_gen_topics_hint") or ""

        return {
            "provider": provider,
            "api_key": str(api_key),
            "model": str(model),
            "suggestions_count": count,
            "use_reference": use_reference,
            "use_tags": use_tags,
            "coach_style": str(coach_style),
            "sparring_persona": str(sparring_persona),
            "temperature": temperature,
            "custom_prompt": str(custom_prompt),
            "gen_complexity": str(gen_complexity),
            "gen_topics_hint": str(gen_topics_hint),
        }

    async def save_ai_settings(self, settings: dict):
        provider = settings.get("provider", "gemini")
        await self.prefs.set("ai_provider", provider)
        await self.prefs.set(provider + "_api_key", settings.get("api_key", "").strip())
        await self.prefs.set(provider + "_model", settings.get("model") or MODELS[provider][0])
        cnt = max(1, min(5, int(settings.get("suggestions_count", 3))))
        await self.prefs.set("gemini_suggestions_count", str(cnt))
        await self.prefs.set("gemini_use_reference", "true" if settings.get("use_reference", True) else "false")
        await self.prefs.set("gemini_use_tags", "true" if settings.get("use_tags", True) else "false")
        await self.prefs.set("gemini_coach_style", str(settings.get("coach_style", "balanced")))
        await self.prefs.set("gemini_sparring_persona", str(settings.get("sparring_persona", "random")))
        await self.prefs.set("gemini_temperature", str(float(settings.get("temperature", 0.75))))
        await self.prefs.set("gemini_custom_prompt", str(settings.get("custom_prompt", "")).strip())
        await self.prefs.set("gemini_gen_complexity", str(settings.get("gen_complexity", "simple")))
        await self.prefs.set("gemini_gen_topics_hint", str(settings.get("gen_topics_hint", "")).strip())

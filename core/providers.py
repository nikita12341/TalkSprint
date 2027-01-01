"""Provider-specific wire formats. Credentials never enter previews."""
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import quote

MODELS = {
    "gemini": ("gemini-3.1-flash-lite", "gemini-3-flash-preview", "gemini-3.1-flash-lite-preview",
               "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro"),
    "groq": ("openai/gpt-oss-120b", "openai/gpt-oss-20b"),
}


@dataclass(frozen=True)
class Request:
    provider: str
    model: str
    key: str = field(repr=False)
    prompt: str
    schema: dict
    temperature: float

    def preview(self):
        schema = _strict(self.schema) if self.provider == "groq" else self.schema
        return f"{self.provider} · {self.model} · T={self.temperature}\n\n{self.prompt}\n\nJSON\n" + json.dumps(
            schema, ensure_ascii=False, indent=2)

    def wire(self):
        headers = {"Content-Type": "application/json"}
        if self.provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(self.model, safe='')}:generateContent"
            headers["x-goog-api-key"] = self.key
            config = {"temperature": self.temperature, "responseMimeType": "application/json"}
            if self.schema:
                config["responseSchema"] = self.schema
            body = {"contents": [{"parts": [{"text": self.prompt}]}], "generationConfig": config}
        elif self.provider == "groq":
            url = "https://api.groq.com/openai/v1/chat/completions"
            headers["Authorization"] = "Bearer " + self.key
            body = {"model": self.model, "temperature": self.temperature,
                    "messages": [{"role": "user", "content": self.prompt}],
                    "response_format": {"type": "json_schema", "json_schema": {
                        "name": "talksprint", "strict": True, "schema": _strict(self.schema)}}}
        else:
            raise ValueError("Неизвестный провайдер")
        return urllib.request.Request(url, json.dumps(body).encode(), headers)

    def send(self):
        if not self.key:
            raise RuntimeError("Укажите API-ключ в настройках.")
        try:
            with urllib.request.urlopen(self.wire(), timeout=35) as response:
                data = json.load(response)
            if self.provider == "gemini":
                parts = data["candidates"][0]["content"]["parts"]
                content = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            else:
                content = data["choices"][0]["message"]["content"]
            result = json.loads(content)
            _validate(result, self.schema)
            return result
        except urllib.error.HTTPError as error:
            with error:
                detail = error.read(4096).decode(errors="replace").lower()
            if any(term in detail for term in ("context_length", "context window", "token limit", "too many tokens")) or error.code == 413:
                raise RuntimeError("Диалог превышает лимит модели. Начните новый спарринг или выберите другую модель.") from error
            message = {400: "Проверьте параметры запроса и модель.", 401: "Неверный API-ключ.",
                       403: "Нет доступа к API. Проверьте ключ и регион.",
                       404: "Модель недоступна. Выберите другую.",
                       429: "Превышен лимит запросов. Повторите позже."}
            raise RuntimeError(message.get(error.code, f"Ошибка сервиса ИИ ({error.code})")) from error
        except (TimeoutError, OSError) as error:
            if isinstance(getattr(error, "reason", error), TimeoutError):
                raise RuntimeError("Истекло время ожидания ответа.") from error
            raise RuntimeError("Не удалось подключиться. Проверьте интернет или отложите разбор.") from error
        except (TypeError, KeyError, IndexError, ValueError, AttributeError) as error:
            raise RuntimeError("ИИ вернул неполный или неверный ответ. Повторите запрос.") from error


def _strict(schema):
    result = dict(schema, type=schema["type"].lower())
    if "properties" in schema:
        props = {k: _strict(v) for k, v in schema["properties"].items()}
        result.update(properties=props, required=list(props), additionalProperties=False)
    if "items" in schema:
        result["items"] = _strict(schema["items"])
    return result


def _validate(data, schema):
    types = {"OBJECT": dict, "ARRAY": list, "STRING": str, "INTEGER": int, "BOOLEAN": bool}
    if type(data) is not types.get(schema.get("type", "OBJECT")):
        raise ValueError("type")
    for key in schema.get("required", []):
        _validate(data[key], schema["properties"][key])
    if "items" in schema:
        for value in data:
            _validate(value, schema["items"])

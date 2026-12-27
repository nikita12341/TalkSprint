from models.link_model import SituationPhraseLink

DEFAULT_LINKS = [
    SituationPhraseLink("Очередь за кофе, собеседник жалуется на сервис", "Кстати, это напомнило мне случай...", tags=["смолток", "истории"], is_reference=True),
    SituationPhraseLink("Очередь за кофе, собеседник жалуется на сервис", "Если смотреть на это шире, зато у нас есть лишние 5 минут проснуться.", tags=["рефрейминг", "позитив"], is_reference=True),
    SituationPhraseLink("Неловкая пауза в лифте или коридоре", "А как ты сам к этому относишься?", tags=["смолток", "вопросы"], is_reference=True),
    SituationPhraseLink("Вечеринка, мало знакомых людей", "Звучит как отличный повод познакомиться поближе.", tags=["знакомство"], is_reference=True),
    SituationPhraseLink("Спор о фильмах или книгах", "Если смотреть на это шире, у каждого жанра своя задача.", tags=["рефрейминг", "спор"], is_reference=True),
]

# Публикации «Зангар» — тестовая версия

Отдельный модуль, без подписки и без изменений текущего расписания Telegram. В main не объединять до проверки доступов. Все публикации только по явному решению редактора; сам запуск без подтверждения ничего не отправляет.

## Установка и пробный просмотр

```powershell
python -m pip install -r crosspost/requirements.txt
python crosspost/publish.py crosspost/example.json
```

Пример вымышленный, для предпросмотра. Для живой публикации создай новый JSON с уникальным ID, выбери площадки, проверь точный контент и целевой аккаунт. Не включай в JSON пароли, секреты и непубличные материалы. Медиа URL должны быть стабильны на момент подтверждения и публикации; не меняй файл по той же ссылке после согласования.

После одобрения конкретного текста, медиа и аккаунта вручную запусти **одну** площадку с SHA256 из предварительного просмотра:

```powershell
python crosspost/publish.py my-job.json --target telegram --confirm <SHA256>
```

Повтори только для других согласованных площадок. Не запускай повторно с новым ID при ошибке. Локальный журнал .crosspost-ledger резервирует ID до отправки, включая тайм-аут. Статус pending означает неопределённый результат: сначала проверь канал, затем разберись с журналом вручную. Не используй параллельно другие машины с независимыми журналами. Не добавляй журнал и секреты в Git. Отдельно нужно интегрировать долговечный журнал на сервере, если переносить запуск с одного ПК в облако.

## Что умеет прототип

| Площадка | Формат | Настройки среды |
|---|---|---|
| Telegram | Текст, одно фото или видео по прямому HTTPS URL | TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID. Использовать существующего бота; скрипт проверяет @zangar_masjid |
| VK | Текст, уже загруженные ID фото/видео | VK_ACCESS_TOKEN, VK_GROUP_ID, VK_API_VERSION |
| Instagram | Одно фото или Reels по HTTPS URL | INSTAGRAM_ACCESS_TOKEN, INSTAGRAM_ACCOUNT_ID, INSTAGRAM_API_VERSION; профессиональный аккаунт |
| YouTube | Локальный видеофайл, заголовок, описание, явная видимость, детский контент и ИИ-раскрытие | YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN, YOUTUBE_CHANNEL_ID; OAuth upload + readonly |
| MAX | Текст и фото по прямому HTTPS URL | MAX_BOT_TOKEN, MAX_CHAT_ID; верифицированный профиль и бот с правом публикации |

Официальные API:
- Telegram: https://core.telegram.org/bots/api
- VK: https://dev.vk.com/ru/method/wall.post
- Instagram: https://developers.facebook.com/documentation/instagram-platform/content-publishing/
- YouTube: https://developers.google.com/youtube/data/guides/uploading_a_video
- MAX: https://dev.max.ru/docs-api/methods/POST/messages

Отдельно предстоит авторизация каждого аккаунта и проверка реальных прав и ID. Секреты вводятся только в защищённой среде (например, GitHub Actions Secrets или локальном менеджере); не в чат, не в JSON и не в Git. Не использовать живые credentials для модульных тестов.

Instagram требует доступного Meta медиафайла, у YouTube возможны ограничения непроверенного OAuth-проекта. VK загрузка новых медиа и MAX локальное видео пока требуют отдельного адаптера. Текстовые публикации YouTube Community не поддержаны этой версией. Нет расписания и авто-публикации по коммиту; действующий автопостинг Telegram не трогать. До отдельного одобрения никакой тестовый пост не отправлять.

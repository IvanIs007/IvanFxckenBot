# IvanFxckenBot

Личный Telegram-бот для OpenRouter, развёрнутый на Render.

## Первая версия

- доступ только по `ALLOWED_TELEGRAM_ID`;
- Telegram webhook через FastAPI;
- OpenRouter API;
- меню выбора модели:
  - `openrouter/free`;
  - `openai/gpt-5.6-luna`;
  - `openai/gpt-5.6-terra`;
  - `openai/gpt-5.6-sol`;
- отдельные диалоги;
- ограниченный контекст для контроля расхода токенов;
- health endpoint для Render.

> Сейчас история диалогов хранится в RAM и сбрасывается при restart/redeploy. Следующий этап — PostgreSQL.

## Render

**Runtime:** Python 3

**Build Command**

```bash
pip install -r requirements.txt
```

**Start Command**

```bash
uvicorn main:app --host 0.0.0.0 --port $PORT
```

## Environment Variables

Обязательные:

- `TELEGRAM_BOT_TOKEN`
- `OPENROUTER_API_KEY`
- `ALLOWED_TELEGRAM_ID`
- `WEBHOOK_SECRET`

Рекомендуемые:

- `DEFAULT_MODEL=openrouter/free`
- `MAX_HISTORY_MESSAGES=24`
- `MAX_OUTPUT_TOKENS=3000`

Render автоматически предоставляет `RENDER_EXTERNAL_URL`, поэтому URL webhook вручную обычно задавать не требуется. При необходимости можно переопределить его через `WEBHOOK_BASE_URL`.

## Безопасность

Никогда не добавляй реальные токены и API-ключи в GitHub. Все секреты должны храниться в Render Environment Variables.


## Локальный сервер (ветка local-server)

Бот запускается из WSL через Docker Compose: `docker compose up -d --build isakov-bot`.
Сервисы: `isakov-bot`, `ollama`, `postgres`. Тома БД и моделей сохраняются между пересборками.

### Документы и семантический поиск

1. Установить модель: `docker compose exec ollama ollama pull qwen3-embedding:0.6b`.
2. Загрузить документ DOCX/PDF в Telegram. Текст/структурированные таблицы сохранятся в PostgreSQL, обычный поиск работает без дополнительных моделей.
3. Отправить `/index` в том же диалоге. Индексируются части последнего загруженного документа. Результат хранится в таблице `document_vectors` с расширением `pgvector`.
4. Спросить о содержимом своими словами. Бот объединяет смысловой и буквальный поиск, выдавая до трёх найденных отрывков в контекст модели.
5. `/files` показывает загруженные файлы текущего диалога.

Индексация не блокирует обработку других сообщений. Если она прервётся, повторный `/index` продолжит с ещё не проиндексированных частей. При отсутствии модели или ошибке API остаётся обычный поиск по словам.

Видеокарта с 8 ГБ VRAM может потребовать выгрузить основную Qwen при загрузке модели эмбеддингов: в Ollama `OLLAMA_MAX_LOADED_MODELS=1`. При первом вопросе после индексации возможна задержка на загрузку диалоговой модели.

**Ограничения:** пока нет OCR сканированных PDF, точных номеров страниц для DOCX, полного семантического индекса для ранее загруженных документов без запуска `/index`. Систему необходимо проверять на реальных файлах, индекс автоматически не запускается.


### Цитирование фрагментов и контекст уточнений

- Ответ по документу указывает имя документа, ID и номер фрагмента (начиная с 1).
- `/fragment 27` или «Покажи фрагмент 27 полностью» извлекает **ровно этот фрагмент** из PostgreSQL без генерации Qwen. Приоритет получает документ последнего поиска; если поиска ещё не было, последний загруженный.
- «К какой деятельности относятся эти занятия?» и похожие уточнения используют сохранённые ссылки на предыдущие результаты поиска и исходный запрос; состояние поиска хранится в PostgreSQL отдельно для каждого пользователя и диалога.
- Извлечение нерегламентированной деятельности за конкретную неделю остаётся отдельной точной операцией; вопросы о классификации занятий теперь идут через поиск по документу.
- Номера фрагментов **не являются номерами страниц**. Внешний ответ модели следует проверять по оригинальному фрагменту.


### Рабочий список занятий и история правок (local-server)

После нового поиска занятий в документе с распознанной таблицей
«Нерегламентированная деятельность» бот пытается создать **структурированный
список** из подтверждённых названий. Каждый элемент хранит название,
рубрику, цель (если она непосредственно найдена), неделю и указатель на
исходный документ/раздел. Список привязан к пользователю и текущему диалогу.

- `/work` — посмотреть активный список из PostgreSQL.
- «Какие цели у этих занятий?» — показать цели **этого же списка**.
- «К какой деятельности относятся эти занятия?» — показать рубрики.
- «Оставь в этом тексте только рубрику и цель» — скрыть прочие поля.
- «Теперь добавь названия занятий» — восстановить названия из исходных данных,
  а не угадывать их из истории чата.
- «Верни все поля» — показать также недели.
- `/undo` — отменить последнее изменение представления списка.
  Сохраняются до 20 предыдущих состояний (снимки JSONB в PostgreSQL).

Новый поиск создаёт новое рабочее состояние, если найдены подтверждённые записи
исходной таблицы. Если в ответе упоминаются занятия, отсутствующие в таблице,
они **не** добавляются как будто проверенные. Другие PDF/DOCX без указанной
структуры продолжают использовать обычный RAG без гарантии редактирования
как структурированного списка.

Этот функционал НЕ редактирует сам DOCX: меняется сохранённый рабочий результат.


### Рабочий список по документу (PostgreSQL)

В одном диалоге хранится текущий список занятий из подтверждённых колонок
оригинальной таблицы: название, рубрика, цель, неделя и ссылка на исходный
раздел Word. Выбор отображаемых полей не удаляет исходные сведения.

1. Загрузить DOCX с таблицей и запросить, например:
   «Найди занятия по безопасности дорожного движения во второй части методички».
   Бот попробует создать рабочий список из **точно найденных в таблице** названий.
2. Команда `/work` показывает текущий список с активными полями.
3. `/workstart` заново собирает список из последнего сохранённого поискового
   запроса и подтверждённых названий в недавних ответах.
4. «Какие цели у этих занятий?» показывает названия и цели.
   «К какой деятельности относятся эти занятия?» показывает названия и рубрики.
5. «Оставь только рубрику и цель» меняет только вид списка.
   «Теперь добавь названия занятий» возвращает названия **тех же** записей.
   «Верни все поля» снова отображает название, рубрику, цель и неделю.
6. `/undo` отменяет последнюю правку вида. Хранятся до 20 снимков.
   `/workhistory` показывает предыдущие операции в этом диалоге.
   `/workreset` очищает только рабочий список и историю правок, не документы.

Важно: новые поисковые запросы вида «Найди ...» не считаются правкой списка.
Если обработчик не может сопоставить названия занятий с исходной таблицей,
он не добавляет выдуманные пункты. Проверяй полноту списка через `/work`.

Для других типов документов действует прежний RAG. Текущий структурированный
режим работает прежде всего с документами, где присутствует распознаваемая
таблица «Нерегламентированная деятельность». Неподтверждённые в таблице
названия, категории и цели не добавляются. При отсутствии точной цели
показывается пометка вместо выдуманного текста.


### Фото и изоляция документной памяти

- Фото без подписи автоматически передаётся локальной vision-модели qwen3-vl:4b с вопросом «Опиши, что изображено». Фото с подписью использует формулировку пользователя.
- JPG, PNG и WEBP, включая прозрачные скриншоты, проверяются и приводятся к RGB JPEG до отправки в Ollama (Pillow входит в requirements).
- Vision-ответ не передаётся повторно в документный RAG. Ответ сохраняется в истории текущего диалога.
- /newdialog: новый чат не наследует поисковые фрагменты, рабочий список или документный режим старого чата.
- /exitdoc: выйти из режима документов в текущем чате; очищает рабочее состояние, поисковый контекст и историю контекста модели. Загруженные файлы в PostgreSQL и сообщения Telegram не удаляются.
- /usedoc: снова включить документный поиск в текущем диалоге. Загрузка PDF/DOCX включает его автоматически.
- Режимы хранятся в PostgreSQL отдельно по владельцу и имени диалога и переживают рестарт контейнера.
- Диагностика локальной модели: docker compose exec ollama ollama list
- Установка: docker compose exec ollama ollama pull qwen3-vl:4b
- Проверка конвертации изображения: python3 -m unittest -v test_attachments_vision.py


### Универсальный визуальный контекст (local-server)

- Локальная vision-модель сначала фиксирует наблюдаемые объекты, надписи и соответствующие им значения независимо от типа изображения. Никаких обязательных полей `total available`, `amount` и т.п. для всех фото нет.
- Если к фото приложен вопрос, локальная текстовая Qwen отдельно отвечает на него, пользуясь только наблюдениями и вопросом пользователя. Фото без подписи получает описание.
- Последнее наблюдение сохраняется в `visual_observations` PostgreSQL отдельно по пользователю и диалогу, без исходных байтов изображения. Для повторного использования доступны записи не старше 30 дней.
- Уточнения и исправления («нет, речь о другом», «обрати внимание на…», «пересчитай») обращаются к исходным наблюдениям, а не к прежнему ответу, который может быть неверным.
- Не относящиеся к изображению вопросы продолжают обычный маршрут; после перехода к другой теме неявные ссылки на старое фото не используются.
- `/clearimage` удаляет сохранённые наблюдения и визуальные пары вопрос–ответ из контекста модели текущего диалога. Telegram-сообщения пользователя остаются.
- `/clear` также очищает визуальный контекст. Новый диалог не наследует его от предыдущего.
- Тесты: `python3 -m unittest -v test_visual_memory.py` (зависимости не нужны), а тесты для Pillow/Ollama: `docker compose exec -T isakov-bot python - < test_attachments_vision.py`.
- Это повышение привязки к исходным фактам, а не гарантия безошибочного чтения мелкого текста или вычислений. При сомнениях нужна повторная проверка изображения.


## Ordinary DeepSeek and editing the model menu

The default ordinary chat model is DeepSeek V4.1 Flash. Its internal ID is `chat/deepseek/deepseek-v4.1-flash-1017`; OpenRouter receives `deepseek/deepseek-v4.1-flash-1017`. The `chat/` prefix separates ordinary and roleplay modes that use the same provider model. Both remain available. On a bot restart or /start, the selected model returns to the ordinary default; previous conversation history and documents are retained. For new guests the same default is applied after key activation.

To add or remove a text model, edit the `MODEL_OPTIONS` dictionary in `main.py` on `local-server`. Each entry has a unique menu key, title, model identifier, tier (cheap, medium or expensive), and input/output USD per million tokens. If the same provider model is present in `RP_MODEL_OPTIONS`, use the `chat/` prefix for the ordinary model. Verify the provider identifier and pricing in OpenRouter before deployment. Do not remove the last ordinary model. Existing activated guests automatically get access to new ordinary and roleplay entries. Media generation remains owner-only.

For Docker Compose, set `ISAKOV_START_MODEL` in the local `.env` file to change the default without editing Python, then recreate the bot container. A missing or invalid ordinary default falls back to DeepSeek if available, otherwise the first ordinary entry. For a non-Compose launch, the Python process reads `DEFAULT_MODEL` instead. Do not commit the real .env file or API keys.

After changing Python menus, pull the branch, rebuild only isakov-bot, run `python -m unittest -v test_guest_access` in the rebuilt container, then start the bot. Changing only the default via .env needs recreation, not a rebuild. Selecting an OpenRouter model sends chat content and relevant document excerpts to the cloud provider; select local Qwen before handling files that must stay local.


## Editing prompt TXT files

Edit `prompts/global_prompt.txt` for the shared system prompt. Every ordinary and roleplay model has its own optional TXT file under `prompts/models/`; the mapping is in `prompts/system_prompt.json`. Empty model files add no instructions. The ordinary DeepSeek has a separate file from roleplay DeepSeek. Character, goal, direction, roleplay scenario and personality presets have one TXT file each under their category directory. JSON stores titles and relative `prompt_file` paths; the global field is `default_file`. Existing string prompts and arrays of strings are also accepted. Use only relative ASCII TXT paths inside prompts/. Save UTF-8. TXT overrides inline text if both are provided. On demand the bot checks GitHub at most once per 60 seconds, or use the admin sync button. JSON and TXT are loaded from the same commit, and a failed sync retains the last valid resolved snapshot. Previously selected presets are saved as text in PostgreSQL; reselect a preset to apply its edited contents to an existing dialogue. Do not put secrets in this public repository. One-time Docker rebuild required for the new loader.


## Telegram prompt editor

Use /prompt to view, edit, name, save, and reuse private prompts. Character, style, goal and direction are free text, stored per dialogue; roleplay settings are shared per user. Saved libraries are private and persist in PostgreSQL. Only the owner can explicitly publish the global or current model TXT to GitHub. Set GITHUB_PROMPT_TOKEN locally in .env to a fine-grained token scoped to this repository with Contents read/write. Never commit the token. Publishing is optional and requires confirmation because the repository is public. Guests cannot publish. Personal dialogue prompts are not automatically published. If the token is absent, private editing and saving still work. Existing GitHub preset files are retained.

Owner global/model editor also supports local PostgreSQL overrides without a GitHub token. The override takes precedence over that TXT until the owner selects “Использовать версию GitHub”. Publishing requires explicit confirmation. Named library entries can be explicitly exported by the owner to prompts/saved/<category>/<id>.txt; these are public copies, not automatic shared presets. Guests cannot export. Existing personal settings are not automatically uploaded. Use python -m unittest -v test_prompt_editor test_prompt_files test_guest_access before deployment.


## Telegram navigation

The main keyboard keeps new chat, chats, model, roleplay, prompts and tools. Media generation remains owner-only in Tools. The Documents submenu provides file list, indexing, workspace, undo and document mode controls. Dialogues have paginated, token-based buttons; model selection is persisted per dialogue in PostgreSQL. Roleplay confirmation always opens a new empty dialogue. Choosing an ordinary model from RP also starts a new dialogue. Existing users retain the last model of their active dialogue on migration; other old dialogues use the default because previous versions did not record per-dialog models. /start now returns to the active chat without changing its model; new ordinary chats use the default. Deleting a dialogue after confirmation also deletes its associated files, prompts and document context; clearing history keeps files. Renaming moves file context as well. Test with python -m unittest -v test_guest_access test_prompt_files test_prompt_editor test_navigation.


Shared owner prompts (global TXT/local override and the global Isakov identity) are applied to owner and guests in normal assistant generation, including document-answer generation. The old inherit_personality flag no longer disables shared identity. Document tasks omit personal style additions and retain source-grounding instructions. Empty chats no longer default to document mode. Internal deterministic lookups, transcription, image evidence extraction and other specialized utilities do not use conversational personality. Prompt logs record presence only, never contents.


## Owner panel (new)
Open /admin in the private bot chat, then “Личность и промпты”. Both global TXT and Isakov identity have full preview, edit, save and named library. Edits apply locally immediately; use explicit upload for the global/model TXT. Model prompt selection no longer changes the active chat. Opening an editor uses local files/cache, not a blocking GitHub refresh. Templates, guest keys, emoji, sync/diagnostics and developer functions have separate screens. Run python -m unittest -v test_admin_ui test_prompt_editor test_prompt_files test_guest_access test_navigation.


## Voice replies
Choose 💬 Текст / 🎙 Голос in the main keyboard, or /text and /speak. /voice opens the mode picker. Each dialogue remembers its own format; new chats default to text. The answer is generated by the selected chat model, then synthesized via fish-audio/s3-pro:free using the existing OpenRouter key. Voice mode sends short conversational replies to the cloud TTS service even when the chat model is local. Code, tables, links, long answers and document tasks stay text. Any speech error falls back to the original text; no paid speech fallback. Optional FISH_AUDIO_VOICE in .env sets a provider-supported voice ID; no public voice list is available for this endpoint. Default voice and Russian quality must be tested live. The source text remains in dialogue history. Run python -m unittest -v test_voice_output before deployment.

Voice diagnostics: python -m voice_output runs a short standalone speech request and prints the HTTP error or audio size. The bundled default is candidate Russian conversational voice a7b8d6d0a7b84fe093822d5d2877b002 from Fish Audio's public catalogue; OpenRouter compatibility is not yet verified. Set FISH_AUDIO_VOICE to override it. The bot distinguishes TTS failure from Telegram upload failure. No paid fallback.

Voice delivery now transcodes the returned MP3 to mono OGG/Opus with FFmpeg (installed in Dockerfile.local). The diagnostic command checks synthesis and conversion. Telegram errors show the server reason to the owner; voice privacy restrictions are not bypassed. Text fallback remains enabled.


Verified owner relationship: conversational and image reasoning requests append a trusted server-generated OWNER/GUEST instruction after editable personality prompts, even if personality loading fails. The role is derived from ALLOWED_TELEGRAM_ID, not from claims in chat; actual permissions remain enforced by Python. Guests may explicitly request a fictional nickname without gaining access. Raw Telegram IDs are not sent to the model for this feature. This is a prompt-level behavior improvement, not a guarantee of perfect phrasing.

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

Бот запускается из WSL через Docker Compose: \`docker compose up -d --build isakov-bot\`.
Сервисы: \`isakov-bot\`, \`ollama\`, \`postgres\`. Тома БД и моделей сохраняются между пересборками.

### Документы и семантический поиск

1. Установить модель: \`docker compose exec ollama ollama pull qwen3-embedding:0.6b\`.
2. Загрузить документ DOCX/PDF в Telegram. Текст/структурированные таблицы сохранятся в PostgreSQL, обычный поиск работает без дополнительных моделей.
3. Отправить \`/index\` в том же диалоге. Индексируются части последнего загруженного документа. Результат хранится в таблице \`document_vectors\` с расширением \`pgvector\`.
4. Спросить о содержимом своими словами. Бот объединяет смысловой и буквальный поиск, выдавая до трёх найденных отрывков в контекст модели.
5. \`/files\` показывает загруженные файлы текущего диалога.

Индексация не блокирует обработку других сообщений. Если она прервётся, повторный \`/index\` продолжит с ещё не проиндексированных частей. При отсутствии модели или ошибке API остаётся обычный поиск по словам.

Видеокарта с 8 ГБ VRAM может потребовать выгрузить основную Qwen при загрузке модели эмбеддингов: в Ollama \`OLLAMA_MAX_LOADED_MODELS=1\`. При первом вопросе после индексации возможна задержка на загрузку диалоговой модели.

**Ограничения:** пока нет OCR сканированных PDF, точных номеров страниц для DOCX, полного семантического индекса для ранее загруженных документов без запуска \`/index\`. Систему необходимо проверять на реальных файлах, индекс автоматически не запускается.

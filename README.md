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

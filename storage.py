"""PostgreSQL persistence for local polling. No secrets are logged."""
import json
import logging
import os

import asyncpg
from aiogram import BaseMiddleware

log = logging.getLogger("isakov-storage")
pool = None

async def connect():
    global pool
    pool = await asyncpg.create_pool(
        host=os.getenv("POSTGRES_HOST", "postgres"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        user=os.getenv("POSTGRES_USER", "isakov"),
        password=os.environ["POSTGRES_PASSWORD"],
        database=os.getenv("POSTGRES_DB", "isakov_ai"),
        min_size=1, max_size=3,
    )
    async with pool.acquire() as con:
        await con.execute("""
            CREATE TABLE IF NOT EXISTS bot_user_state (
                telegram_user_id BIGINT PRIMARY KEY,
                active_dialog TEXT NOT NULL,
                selected_model TEXT NOT NULL,
                summaries JSONB NOT NULL DEFAULT '{}'::jsonb
            )
        """)

async def load(main):
    async with pool.acquire() as con:
        rows = await con.fetch("""
            SELECT c.telegram_user_id, c.dialog_key, m.role, m.content
            FROM conversations c LEFT JOIN messages m ON m.conversation_id = c.id
            ORDER BY c.id, m.id
        """)
        for r in rows:
            uid, key = r["telegram_user_id"], r["dialog_key"]
            main.dialogs.setdefault(uid, {}).setdefault(key, [])
            if r["role"] is not None:
                main.dialogs[uid][key].append({"role": r["role"], "content": r["content"]})
        for r in await con.fetch("SELECT * FROM bot_user_state"):
            uid = r["telegram_user_id"]
            if uid not in main.dialogs:
                main.dialogs[uid] = {"Диалог 1": []}
            main.active_dialog[uid] = r["active_dialog"] if r["active_dialog"] in main.dialogs[uid] else next(iter(main.dialogs[uid]))
            main.selected_model[uid] = r["selected_model"]
            main.dialog_summaries[uid] = dict(json.loads(r["summaries"]) if isinstance(r["summaries"], str) else r["summaries"])
        for uid, dialogs in main.dialogs.items():
            main.active_dialog.setdefault(uid, next(iter(dialogs)))
            main.selected_model.setdefault(uid, main.DEFAULT_MODEL)
            main.dialog_summaries.setdefault(uid, {})
            main.pending_mode[uid] = None
            main.music_downloads[uid] = {}
            main.video_drafts[uid] = {}
    log.info("Restored %d users from PostgreSQL", len(main.dialogs))

async def save(main):
    # Prototype: reconcile each user's complete current history in a transaction.
    # This preserves /clear, dialog switches and roleplay compaction.
    async with pool.acquire() as con:
        async with con.transaction():
            for uid, dialogs in main.dialogs.items():
                await con.execute("""
                    INSERT INTO bot_user_state (telegram_user_id, active_dialog, selected_model, summaries)
                    VALUES ($1,$2,$3,$4::jsonb)
                    ON CONFLICT (telegram_user_id) DO UPDATE SET
                    active_dialog=EXCLUDED.active_dialog,
                    selected_model=EXCLUDED.selected_model,
                    summaries=EXCLUDED.summaries
                """, uid, main.active_dialog[uid], main.selected_model[uid],
                    json.dumps(main.dialog_summaries.get(uid, {}), ensure_ascii=False))
                existing = await con.fetch(
                    "SELECT id, dialog_key FROM conversations WHERE telegram_user_id=$1", uid)
                existing_map = {r["dialog_key"]: r["id"] for r in existing}
                for key in set(existing_map) - set(dialogs):
                    await con.execute("DELETE FROM conversations WHERE id=$1", existing_map[key])
                for key, history in dialogs.items():
                    cid = existing_map.get(key)
                    if cid is None:
                        cid = await con.fetchval("""
                            INSERT INTO conversations (telegram_user_id, dialog_key)
                            VALUES ($1,$2) RETURNING id
                        """, uid, key)
                    current = await con.fetch(
                        "SELECT role, content FROM messages WHERE conversation_id=$1 ORDER BY id", cid)
                    wanted = [(m["role"], str(m["content"])) for m in history]
                    stored = [(m["role"], m["content"]) for m in current]
                    if wanted != stored:
                        await con.execute("DELETE FROM messages WHERE conversation_id=$1", cid)
                        if wanted:
                            await con.executemany(
                                "INSERT INTO messages (conversation_id, role, content) VALUES ($1,$2,$3)",
                                [(cid, role, content) for role, content in wanted])

async def close():
    global pool
    if pool is not None:
        await pool.close()
        pool = None

class PersistenceMiddleware(BaseMiddleware):
    def __init__(self, main):
        self.main = main

    async def __call__(self, handler, event, data):
        try:
            return await handler(event, data)
        finally:
            await save(self.main)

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
        await con.execute("""
            CREATE TABLE IF NOT EXISTS developer_proposals (
                id BIGSERIAL PRIMARY KEY,
                owner_id BIGINT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                evidence TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'approved', 'rejected')),
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await con.execute("""
            CREATE INDEX IF NOT EXISTS developer_proposals_owner_id_idx
            ON developer_proposals(owner_id, id DESC)
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS roleplay_examples (
                id BIGSERIAL PRIMARY KEY,
                owner_id BIGINT NOT NULL,
                prompt TEXT NOT NULL,
                response TEXT NOT NULL,
                source_model TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await con.execute("""
            CREATE INDEX IF NOT EXISTS roleplay_examples_owner_idx
            ON roleplay_examples(owner_id, id DESC)
        """)


async def save_roleplay_example(owner_id: int, prompt: str, response: str, source_model: str) -> None:
    """Save owner-only cloud RP examples for retrieval, not model weight training."""
    if pool is None:
        return
    async with pool.acquire() as con:
        await con.execute(
            """INSERT INTO roleplay_examples(owner_id, prompt, response, source_model)
               VALUES ($1, $2, $3, $4)""",
            owner_id, prompt[:1800], response[:3000], source_model[:120],
        )
        await con.execute(
            """DELETE FROM roleplay_examples WHERE id IN (
                 SELECT id FROM roleplay_examples WHERE owner_id=$1
                 ORDER BY id DESC OFFSET 150
               )""", owner_id,
        )


async def load_roleplay_examples(owner_id: int, limit: int = 50):
    if pool is None:
        return []
    async with pool.acquire() as con:
        return await con.fetch(
            """SELECT prompt, response, source_model FROM roleplay_examples
               WHERE owner_id=$1 ORDER BY id DESC LIMIT $2""",
            owner_id, min(limit, 100),
        )



async def create_dev_proposal(owner_id: int, title: str, content: str, evidence: str = "") -> int:
    if pool is None:
        raise RuntimeError("PostgreSQL не подключён")
    async with pool.acquire() as con:
        proposal_id = await con.fetchval(
            """INSERT INTO developer_proposals(owner_id, title, content, evidence)
               VALUES ($1, $2, $3, $4) RETURNING id""",
            owner_id, title[:180], content[:12000], evidence[:2500],
        )
        log.info("Developer proposal created: id=%s owner=%s", proposal_id, owner_id)
        return proposal_id


async def list_dev_proposals(owner_id: int, limit: int = 8):
    async with pool.acquire() as con:
        return await con.fetch(
            """SELECT id, title, status, created_at FROM developer_proposals
               WHERE owner_id=$1 ORDER BY id DESC LIMIT $2""", owner_id, min(limit, 20)
        )


async def get_dev_proposal(owner_id: int, proposal_id: int):
    async with pool.acquire() as con:
        return await con.fetchrow(
            """SELECT id, title, content, evidence, status, created_at
               FROM developer_proposals WHERE owner_id=$1 AND id=$2""",
            owner_id, proposal_id,
        )


async def set_dev_proposal_status(owner_id: int, proposal_id: int, status: str) -> bool:
    if status not in ("approved", "rejected"):
        raise ValueError("Invalid proposal status")
    async with pool.acquire() as con:
        result = await con.execute(
            """UPDATE developer_proposals SET status=$3, updated_at=NOW()
               WHERE owner_id=$1 AND id=$2 AND status='draft'""",
            owner_id, proposal_id, status,
        )
        changed = result == "UPDATE 1"
        if changed:
            log.info("Developer proposal reviewed: id=%s owner=%s status=%s",
                     proposal_id, owner_id, status)
        return changed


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

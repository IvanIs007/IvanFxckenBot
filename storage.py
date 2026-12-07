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
        await con.execute("""CREATE TABLE IF NOT EXISTS guest_keys (id BIGSERIAL PRIMARY KEY, code TEXT UNIQUE NOT NULL, redeemed_by BIGINT, revoked BOOLEAN NOT NULL DEFAULT FALSE, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""")
        await con.execute("""CREATE TABLE IF NOT EXISTS guest_welcome_claims (
            telegram_user_id BIGINT PRIMARY KEY, claimed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )""")
        await con.execute("""CREATE TABLE IF NOT EXISTS guest_welcome_state (
            id INTEGER PRIMARY KEY CHECK(id=1), file_id TEXT, attempted_at TIMESTAMPTZ
        )""")
        await con.execute("INSERT INTO guest_welcome_state(id) VALUES(1) ON CONFLICT DO NOTHING")
        await con.execute("ALTER TABLE guest_welcome_state ADD COLUMN IF NOT EXISTS audio_version INTEGER NOT NULL DEFAULT 1")
        await con.execute("UPDATE guest_welcome_state SET file_id=NULL,attempted_at=NULL,audio_version=2 WHERE id=1 AND audio_version<2")
        await con.execute("""CREATE TABLE IF NOT EXISTS telegram_profiles (
            telegram_user_id BIGINT PRIMARY KEY, first_name TEXT NOT NULL DEFAULT '',
            username TEXT, updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )""")
        await con.execute("""CREATE TABLE IF NOT EXISTS guest_starts (
            telegram_user_id BIGINT PRIMARY KEY,
            first_started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            last_started_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )""")
        await con.execute("""INSERT INTO guest_starts(telegram_user_id,first_started_at,last_started_at)
            SELECT telegram_user_id,claimed_at,claimed_at FROM guest_welcome_claims
            ON CONFLICT(telegram_user_id) DO NOTHING""")
        await con.execute("""CREATE INDEX IF NOT EXISTS guest_starts_last_idx
            ON guest_starts(last_started_at DESC,telegram_user_id DESC)""")
        await con.execute("""CREATE TABLE IF NOT EXISTS personality_settings (owner_id BIGINT NOT NULL, scope TEXT NOT NULL, key TEXT NOT NULL, value JSONB NOT NULL, PRIMARY KEY(owner_id,scope,key))""")
        await con.execute("""
            CREATE TABLE IF NOT EXISTS bot_user_state (
                telegram_user_id BIGINT PRIMARY KEY,
                active_dialog TEXT NOT NULL,
                selected_model TEXT NOT NULL,
                summaries JSONB NOT NULL DEFAULT '{}'::jsonb
            )
        """)
        await con.execute("ALTER TABLE bot_user_state ADD COLUMN IF NOT EXISTS dialog_models JSONB NOT NULL DEFAULT '{}'::jsonb")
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
        await con.execute("""
            CREATE TABLE IF NOT EXISTS user_documents (
                id BIGSERIAL PRIMARY KEY,
                owner_id BIGINT NOT NULL,
                dialog_key TEXT NOT NULL,
                filename TEXT NOT NULL,
                char_count INTEGER NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await con.execute("""
            CREATE INDEX IF NOT EXISTS user_documents_dialog_idx
            ON user_documents(owner_id, dialog_key, id DESC)
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS document_chunks (
                id BIGSERIAL PRIMARY KEY,
                document_id BIGINT NOT NULL REFERENCES user_documents(id) ON DELETE CASCADE,
                chunk_no INTEGER NOT NULL,
                start_offset INTEGER NOT NULL,
                content TEXT NOT NULL
            )
        """)
        await con.execute("""
            CREATE INDEX IF NOT EXISTS document_chunks_document_idx
            ON document_chunks(document_id, chunk_no)
        """)
        await con.execute("CREATE EXTENSION IF NOT EXISTS vector")
        await con.execute("""
            CREATE TABLE IF NOT EXISTS document_vectors (
                document_id BIGINT NOT NULL REFERENCES user_documents(id) ON DELETE CASCADE,
                chunk_no INTEGER NOT NULL,
                model TEXT NOT NULL,
                embedding vector(1024) NOT NULL,
                PRIMARY KEY (document_id, chunk_no, model)
            )
        """)
        await con.execute("""
            CREATE INDEX IF NOT EXISTS document_vectors_doc_model_idx
            ON document_vectors(document_id, model)
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS document_search_state (
                owner_id BIGINT NOT NULL,
                dialog_key TEXT NOT NULL,
                document_id BIGINT REFERENCES user_documents(id) ON DELETE CASCADE,
                chunk_numbers INTEGER[] NOT NULL DEFAULT ARRAY[]::INTEGER[],
                last_query TEXT NOT NULL DEFAULT '',
                PRIMARY KEY(owner_id, dialog_key)
            )
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS visual_observations (
                owner_id BIGINT NOT NULL,
                dialog_key TEXT NOT NULL,
                observation TEXT NOT NULL,
                original_question TEXT NOT NULL DEFAULT '',
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY(owner_id, dialog_key)
            )
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS document_mode_settings (
                owner_id BIGINT NOT NULL,
                dialog_key TEXT NOT NULL,
                enabled BOOLEAN NOT NULL DEFAULT TRUE,
                PRIMARY KEY(owner_id, dialog_key)
            )
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS document_workspaces (
                owner_id BIGINT NOT NULL,
                dialog_key TEXT NOT NULL,
                document_id BIGINT NOT NULL REFERENCES user_documents(id) ON DELETE CASCADE,
                version INTEGER NOT NULL DEFAULT 1,
                payload JSONB NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY(owner_id, dialog_key)
            )
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS document_workspace_versions (
                owner_id BIGINT NOT NULL,
                dialog_key TEXT NOT NULL,
                version INTEGER NOT NULL,
                payload JSONB NOT NULL,
                operation TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY(owner_id, dialog_key, version)
            )
        """)
        await con.execute("""
            CREATE TABLE IF NOT EXISTS document_sections (
                document_id BIGINT NOT NULL REFERENCES user_documents(id) ON DELETE CASCADE,
                section_no INTEGER NOT NULL,
                heading TEXT NOT NULL,
                content TEXT NOT NULL,
                PRIMARY KEY (document_id, section_no)
            )
        """)


async def save_document(owner_id: int, dialog_key: str, filename: str, content: str, parts: list, sections: list | None = None) -> int:
    """Atomic replacement of indexed text for a new upload."""
    if pool is None:
        raise RuntimeError("PostgreSQL не подключён")
    async with pool.acquire() as con:
        async with con.transaction():
            doc_id = await con.fetchval(
                """INSERT INTO user_documents(owner_id, dialog_key, filename, char_count)
                   VALUES ($1, $2, $3, $4) RETURNING id""",
                owner_id, dialog_key, filename[:240], len(content),
            )
            await con.executemany(
                """INSERT INTO document_chunks(document_id, chunk_no, start_offset, content)
                   VALUES ($1, $2, $3, $4)""",
                [(doc_id, i, start, chunk) for i, (start, chunk) in enumerate(parts)],
            )
            if sections:
                await con.executemany(
                    """INSERT INTO document_sections(document_id, section_no, heading, content)
                       VALUES ($1, $2, $3, $4)""",
                    [(doc_id, index, section["heading"], section["content"])
                     for index, section in enumerate(sections)],
                )
            # Cap retained documents per user; cascades to their chunks.
            await con.execute(
                """DELETE FROM user_documents WHERE id IN (
                    SELECT id FROM user_documents WHERE owner_id=$1
                    ORDER BY id DESC OFFSET 20
                )""", owner_id,
            )
    return doc_id


async def search_document_chunks(owner_id: int, dialog_key: str, limit_docs: int = 3,
                                 document_id: int | None = None):
    """Fetch chunks from recent documents in this dialog, never other users' files."""
    if pool is None:
        return []
    async with pool.acquire() as con:
        return await con.fetch(
            """SELECT c.id, c.chunk_no, c.content, d.id AS document_id, d.filename
               FROM document_chunks c JOIN user_documents d ON d.id=c.document_id
               WHERE d.owner_id=$1 AND d.dialog_key=$2
                 AND ($4::BIGINT IS NULL OR d.id=$4)
                 AND (d.id=$4 OR d.id IN (
                   SELECT id FROM user_documents
                   WHERE owner_id=$1 AND dialog_key=$2 ORDER BY id DESC LIMIT $3
                 ))
               ORDER BY c.id""",
            owner_id, dialog_key, limit_docs, document_id,
        )


async def save_visual_observation(owner_id: int, dialog_key: str,
                                  observation: str, original_question: str) -> None:
    """Save only observed text, not image bytes or a previous inferred answer."""
    if pool is None:
        raise RuntimeError("PostgreSQL не подключён")
    async with pool.acquire() as con:
        await con.execute(
            """INSERT INTO visual_observations
                   (owner_id, dialog_key, observation, original_question)
               VALUES ($1,$2,$3,$4)
               ON CONFLICT(owner_id,dialog_key) DO UPDATE SET
                 observation=EXCLUDED.observation,
                 original_question=EXCLUDED.original_question,
                 updated_at=NOW()""",
            owner_id, dialog_key, observation[:7500], original_question[:1300],
        )


async def load_visual_observation(owner_id: int, dialog_key: str):
    """Image context is isolated by user and dialog, and expires after 30 days."""
    if pool is None:
        return None
    async with pool.acquire() as con:
        return await con.fetchrow(
            """SELECT observation, original_question, updated_at
               FROM visual_observations
               WHERE owner_id=$1 AND dialog_key=$2
                 AND updated_at > NOW() - INTERVAL '30 days'""",
            owner_id, dialog_key,
        )


async def rename_visual_observation(owner_id: int, old_key: str,
                                    new_key: str) -> None:
    if pool is None or old_key == new_key:
        return
    async with pool.acquire() as con:
        async with con.transaction():
            await con.execute(
                """DELETE FROM visual_observations
                   WHERE owner_id=$1 AND dialog_key=$2""",
                owner_id, new_key,
            )
            await con.execute(
                """UPDATE visual_observations SET dialog_key=$3
                   WHERE owner_id=$1 AND dialog_key=$2""",
                owner_id, old_key, new_key,
            )


async def clear_visual_observation(owner_id: int, dialog_key: str) -> None:
    if pool is None:
        return
    async with pool.acquire() as con:
        await con.execute(
            """DELETE FROM visual_observations
               WHERE owner_id=$1 AND dialog_key=$2""",
            owner_id, dialog_key,
        )


async def document_mode_enabled(owner_id: int, dialog_key: str) -> bool:
    """Enabled by default for existing document dialogs; no cross-dialog lookup."""
    if pool is None:
        return False
    async with pool.acquire() as con:
        value = await con.fetchval(
            """SELECT enabled FROM document_mode_settings
               WHERE owner_id=$1 AND dialog_key=$2""",
            owner_id, dialog_key,
        )
        if value is not None:
            return bool(value)
        # New accounts have no explicit document setting. Existing uploaded
        # documents retain their legacy implicit mode; empty chats do not.
        return bool(await con.fetchval(
            "SELECT EXISTS(SELECT 1 FROM user_documents WHERE owner_id=$1 AND dialog_key=$2)",
            owner_id, dialog_key,
        ))


async def set_document_mode(owner_id: int, dialog_key: str, enabled: bool) -> None:
    if pool is None:
        raise RuntimeError("PostgreSQL не подключён")
    async with pool.acquire() as con:
        await con.execute(
            """INSERT INTO document_mode_settings(owner_id, dialog_key, enabled)
               VALUES ($1,$2,$3)
               ON CONFLICT(owner_id, dialog_key) DO UPDATE SET enabled=EXCLUDED.enabled""",
            owner_id, dialog_key, enabled,
        )


async def clear_document_session_context(owner_id: int, dialog_key: str) -> None:
    """Close the active document workflow without deleting uploaded files."""
    if pool is None:
        return
    async with pool.acquire() as con:
        async with con.transaction():
            await con.execute(
                """INSERT INTO document_mode_settings(owner_id, dialog_key, enabled)
                   VALUES ($1,$2,FALSE)
                   ON CONFLICT(owner_id,dialog_key) DO UPDATE SET enabled=FALSE""",
                owner_id, dialog_key,
            )
            await con.execute(
                "DELETE FROM document_search_state WHERE owner_id=$1 AND dialog_key=$2",
                owner_id, dialog_key,
            )
            await con.execute(
                "DELETE FROM document_workspaces WHERE owner_id=$1 AND dialog_key=$2",
                owner_id, dialog_key,
            )
            await con.execute(
                "DELETE FROM document_workspace_versions WHERE owner_id=$1 AND dialog_key=$2",
                owner_id, dialog_key,
            )


async def load_workspace(owner_id: int, dialog_key: str):
    """Only return a workspace if its source document still belongs to this user."""
    if pool is None:
        return None
    async with pool.acquire() as con:
        row = await con.fetchrow(
            """SELECT w.version, w.payload, w.document_id
               FROM document_workspaces w JOIN user_documents d
                 ON d.id=w.document_id
               WHERE w.owner_id=$1 AND w.dialog_key=$2
                 AND d.owner_id=$1 AND d.dialog_key=$2""",
            owner_id, dialog_key,
        )
        if not row:
            return None
        return {"version": row["version"], "document_id": row["document_id"],
                "payload": json.loads(row["payload"]) if isinstance(row["payload"], str)
                else row["payload"]}


async def replace_workspace(owner_id: int, dialog_key: str,
                            document_id: int, payload: dict):
    """New grounding resets the active view and undo log within this dialog."""
    if pool is None:
        raise RuntimeError("PostgreSQL не подключён")
    async with pool.acquire() as con:
        async with con.transaction():
            allowed = await con.fetchval(
                """SELECT EXISTS(SELECT 1 FROM user_documents WHERE id=$1
                   AND owner_id=$2 AND dialog_key=$3)""",
                document_id, owner_id, dialog_key,
            )
            if not allowed:
                raise ValueError("Исходный документ не принадлежит этому диалогу")
            await con.execute(
                """INSERT INTO document_workspaces(
                     owner_id, dialog_key, document_id, version, payload
                   ) VALUES($1,$2,$3,1,$4::jsonb)
                   ON CONFLICT(owner_id,dialog_key) DO UPDATE SET
                   document_id=EXCLUDED.document_id,
                   version=1, payload=EXCLUDED.payload, updated_at=NOW()""",
                owner_id, dialog_key, document_id, json.dumps(payload, ensure_ascii=False),
            )
            await con.execute(
                """DELETE FROM document_workspace_versions
                   WHERE owner_id=$1 AND dialog_key=$2""",
                owner_id, dialog_key,
            )


async def edit_workspace(owner_id: int, dialog_key: str, operation: str,
                         updated_payload: dict, expected_version: int) -> bool:
    """Compare-and-set with undo snapshot to prevent concurrent lost updates."""
    if pool is None:
        return False
    async with pool.acquire() as con:
        async with con.transaction():
            previous = await con.fetchrow(
                """SELECT version, payload FROM document_workspaces
                   WHERE owner_id=$1 AND dialog_key=$2 FOR UPDATE""",
                owner_id, dialog_key,
            )
            if not previous or previous["version"] != expected_version:
                return False
            await con.execute(
                """INSERT INTO document_workspace_versions(
                    owner_id, dialog_key, version, payload, operation)
                   VALUES($1,$2,$3,$4::jsonb,$5)
                   ON CONFLICT(owner_id, dialog_key, version) DO UPDATE SET
                    payload=EXCLUDED.payload, operation=EXCLUDED.operation""",
                owner_id, dialog_key, previous["version"],
                json.dumps(json.loads(previous["payload"]) if isinstance(previous["payload"], str) else previous["payload"], ensure_ascii=False), operation[:160],
            )
            await con.execute(
                """UPDATE document_workspaces SET
                     payload=$3::jsonb, version=version+1, updated_at=NOW()
                   WHERE owner_id=$1 AND dialog_key=$2""",
                owner_id, dialog_key, json.dumps(updated_payload, ensure_ascii=False),
            )
            await con.execute(
                """DELETE FROM document_workspace_versions WHERE owner_id=$1
                   AND dialog_key=$2 AND version NOT IN (
                     SELECT version FROM document_workspace_versions
                     WHERE owner_id=$1 AND dialog_key=$2
                     ORDER BY version DESC LIMIT 20
                   )""", owner_id, dialog_key,
            )
    return True


async def undo_workspace(owner_id: int, dialog_key: str):
    """Restore last snapshot and consume it; original items remain unchanged."""
    if pool is None:
        return None
    async with pool.acquire() as con:
        async with con.transaction():
            current = await con.fetchrow(
                """SELECT version FROM document_workspaces
                   WHERE owner_id=$1 AND dialog_key=$2 FOR UPDATE""",
                owner_id, dialog_key,
            )
            if not current:
                return None
            previous = await con.fetchrow(
                """SELECT version, payload FROM document_workspace_versions
                   WHERE owner_id=$1 AND dialog_key=$2
                   ORDER BY version DESC LIMIT 1 FOR UPDATE""",
                owner_id, dialog_key,
            )
            if not previous:
                return None
            await con.execute(
                """UPDATE document_workspaces SET
                   payload=$3::jsonb, version=$4, updated_at=NOW()
                   WHERE owner_id=$1 AND dialog_key=$2""",
                owner_id, dialog_key,
                json.dumps(json.loads(previous["payload"]) if isinstance(previous["payload"], str) else previous["payload"], ensure_ascii=False),
                previous["version"],
            )
            await con.execute(
                """DELETE FROM document_workspace_versions
                   WHERE owner_id=$1 AND dialog_key=$2 AND version=$3""",
                owner_id, dialog_key, previous["version"],
            )
            return json.loads(previous["payload"]) if isinstance(previous["payload"], str) else previous["payload"]


async def list_workspace_versions(owner_id: int, dialog_key: str, limit: int = 12):
    """Show bounded edit history for one user and dialog, without source contents."""
    if pool is None:
        return []
    async with pool.acquire() as con:
        return await con.fetch(
            """SELECT v.version, v.operation, v.created_at
               FROM document_workspace_versions v
               JOIN document_workspaces w
                 ON w.owner_id=v.owner_id AND w.dialog_key=v.dialog_key
               JOIN user_documents d ON d.id=w.document_id
               WHERE v.owner_id=$1 AND v.dialog_key=$2
                 AND d.owner_id=$1 AND d.dialog_key=$2
               ORDER BY v.version DESC LIMIT $3""",
            owner_id, dialog_key, max(1, min(20, limit)),
        )


async def clear_workspace(owner_id: int, dialog_key: str):
    if pool is None:
        return
    async with pool.acquire() as con:
        async with con.transaction():
            await con.execute(
                "DELETE FROM document_workspaces WHERE owner_id=$1 AND dialog_key=$2",
                owner_id, dialog_key,
            )
            await con.execute(
                "DELETE FROM document_workspace_versions WHERE owner_id=$1 AND dialog_key=$2",
                owner_id, dialog_key,
            )


async def get_document_chunk(owner_id: int, dialog_key: str, chunk_no: int,
                             document_id: int | None = None):
    """Fetch exact one-based fragment number from an authorized document."""
    if chunk_no < 1:
        return None
    async with pool.acquire() as con:
        return await con.fetchrow(
            """SELECT d.id AS document_id, d.filename, c.chunk_no,
                      c.content, c.start_offset
               FROM document_chunks c JOIN user_documents d ON d.id=c.document_id
               WHERE d.owner_id=$1 AND d.dialog_key=$2 AND c.chunk_no=$3
                 AND d.id = COALESCE($4::BIGINT, (
                    SELECT id FROM user_documents WHERE owner_id=$1 AND dialog_key=$2
                    ORDER BY id DESC LIMIT 1))
               LIMIT 1""",
            owner_id, dialog_key, chunk_no - 1, document_id,
        )


async def store_search_state(owner_id: int, dialog_key: str, document_id: int,
                             chunk_numbers: list[int], query: str):
    """Persist source pointers, not unverified generated summaries."""
    async with pool.acquire() as con:
        await con.execute(
            """INSERT INTO document_search_state(
                   owner_id, dialog_key, document_id, chunk_numbers, last_query
               ) VALUES($1,$2,$3,$4,$5)
               ON CONFLICT(owner_id, dialog_key) DO UPDATE SET
                 document_id=EXCLUDED.document_id,
                 chunk_numbers=EXCLUDED.chunk_numbers,
                 last_query=EXCLUDED.last_query""",
            owner_id, dialog_key, document_id, chunk_numbers[:6], query[:700],
        )


async def load_search_state(owner_id: int, dialog_key: str):
    async with pool.acquire() as con:
        return await con.fetchrow(
            """SELECT s.document_id, s.chunk_numbers, s.last_query
               FROM document_search_state s JOIN user_documents d
                 ON d.id=s.document_id
               WHERE s.owner_id=$1 AND s.dialog_key=$2
                 AND d.owner_id=$1 AND d.dialog_key=$2""",
            owner_id, dialog_key,
        )


async def load_search_state_chunks(owner_id: int, dialog_key: str):
    """Return stored last-search excerpts in the original retrieval order."""
    async with pool.acquire() as con:
        return await con.fetch(
            """SELECT c.id, c.chunk_no, c.content, d.id AS document_id, d.filename
               FROM document_search_state s
               JOIN user_documents d ON d.id=s.document_id
               JOIN document_chunks c ON c.document_id=d.id
               WHERE s.owner_id=$1 AND s.dialog_key=$2
                 AND d.owner_id=$1 AND d.dialog_key=$2
                 AND c.chunk_no=ANY(s.chunk_numbers)
               ORDER BY array_position(s.chunk_numbers, c.chunk_no)""",
            owner_id, dialog_key,
        )


async def get_latest_document_for_index(owner_id: int, dialog_key: str):
    async with pool.acquire() as con:
        return await con.fetchrow(
            """SELECT id, filename FROM user_documents
               WHERE owner_id=$1 AND dialog_key=$2 ORDER BY id DESC LIMIT 1""",
            owner_id, dialog_key,
        )


async def pending_document_chunks(owner_id: int, document_id: int, model: str):
    async with pool.acquire() as con:
        return await con.fetch(
            """SELECT c.chunk_no, c.content FROM document_chunks c
               JOIN user_documents d ON d.id=c.document_id
               LEFT JOIN document_vectors v ON v.document_id=c.document_id
                   AND v.chunk_no=c.chunk_no AND v.model=$3
               WHERE d.owner_id=$1 AND d.id=$2 AND v.document_id IS NULL
               ORDER BY c.chunk_no""",
            owner_id, document_id, model,
        )


async def count_document_vectors(owner_id: int, dialog_key: str, model: str):
    async with pool.acquire() as con:
        return await con.fetchval(
            """SELECT COUNT(*) FROM document_vectors v
               JOIN user_documents d ON d.id=v.document_id
               WHERE d.owner_id=$1 AND d.dialog_key=$2 AND v.model=$3""",
            owner_id, dialog_key, model,
        )


async def save_document_vectors(owner_id: int, document_id: int, model: str, vectors: list):
    """Persist a batch; safely resumable if interrupted between batches."""
    if not vectors:
        return
    async with pool.acquire() as con:
        async with con.transaction():
            exists = await con.fetchval(
                "SELECT EXISTS(SELECT 1 FROM user_documents WHERE id=$1 AND owner_id=$2)",
                document_id, owner_id,
            )
            if not exists:
                raise ValueError("Документ не найден или недоступен")
            await con.executemany(
                """INSERT INTO document_vectors(document_id, chunk_no, model, embedding)
                   VALUES ($1,$2,$3,$4::vector)
                   ON CONFLICT(document_id,chunk_no,model) DO UPDATE
                   SET embedding=EXCLUDED.embedding""",
                [(document_id, index, model, "[" + ",".join(format(float(x), ".8g") for x in vec) + "]")
                 for index, vec in vectors],
            )


async def search_document_vectors(owner_id: int, dialog_key: str, model: str,
                                  query_vector: list, limit: int = 8,
                                  document_id: int | None = None):
    vector_text = "[" + ",".join(format(float(v), ".8g") for v in query_vector) + "]"
    async with pool.acquire() as con:
        return await con.fetch(
            """SELECT c.id, c.chunk_no, c.content, d.id AS document_id, d.filename,
                      (v.embedding <=> $4::vector) AS distance
               FROM document_vectors v
               JOIN document_chunks c ON c.document_id=v.document_id AND c.chunk_no=v.chunk_no
               JOIN user_documents d ON d.id=v.document_id
               WHERE d.owner_id=$1 AND d.dialog_key=$2 AND v.model=$3
                 AND ($6::BIGINT IS NULL OR d.id=$6)
                 AND (d.id=$6 OR d.id IN (
                   SELECT id FROM user_documents WHERE owner_id=$1 AND dialog_key=$2
                   ORDER BY id DESC LIMIT 3
                 ))
               ORDER BY v.embedding <=> $4::vector LIMIT $5""",
            owner_id, dialog_key, model, vector_text, max(1, min(15, limit)),
            document_id,
        )


async def load_document_sections(owner_id: int, dialog_key: str,
                                 document_id: int | None = None):
    """Structured sections from most recently uploaded document in this dialog."""
    if pool is None:
        return []
    async with pool.acquire() as con:
        return await con.fetch(
            """SELECT s.section_no, s.heading, s.content, d.filename
               FROM document_sections s
               JOIN user_documents d ON d.id = s.document_id
               WHERE d.owner_id=$1 AND d.dialog_key=$2
                 AND d.id = COALESCE($3::BIGINT, (
                    SELECT id FROM user_documents
                    WHERE owner_id=$1 AND dialog_key=$2 ORDER BY id DESC LIMIT 1
                 ))
               ORDER BY s.section_no""",
            owner_id, dialog_key, document_id,
        )


async def list_documents(owner_id: int, dialog_key: str):
    if pool is None:
        return []
    async with pool.acquire() as con:
        return await con.fetch(
            """SELECT id, filename, char_count, created_at FROM user_documents
               WHERE owner_id=$1 AND dialog_key=$2 ORDER BY id DESC LIMIT 20""",
            owner_id, dialog_key,
        )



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
        main.guest_users.update(r["redeemed_by"] for r in await con.fetch("SELECT DISTINCT redeemed_by FROM guest_keys WHERE NOT revoked AND redeemed_by IS NOT NULL"))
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
            models=r["dialog_models"]
            main.dialog_models[uid]=dict(json.loads(models) if isinstance(models,str) else models)
            if not main.dialog_models[uid]:
                main.dialog_models[uid][main.active_dialog[uid]]=r["selected_model"]
            main.dialog_summaries[uid] = dict(json.loads(r["summaries"]) if isinstance(r["summaries"], str) else r["summaries"])
        for uid, dialogs in main.dialogs.items():
            main.active_dialog.setdefault(uid, next(iter(dialogs)))
            main.dialog_models[uid]={name:main.valid_dialog_model(uid,main.dialog_models.get(uid,{}).get(name,main.DEFAULT_MODEL)) for name in dialogs}
            main.selected_model[uid]=main.dialog_model(uid,main.active_dialog[uid])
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
                    INSERT INTO bot_user_state (telegram_user_id, active_dialog, selected_model, summaries, dialog_models)
                    VALUES ($1,$2,$3,$4::jsonb,$5::jsonb)
                    ON CONFLICT (telegram_user_id) DO UPDATE SET
                    active_dialog=EXCLUDED.active_dialog,
                    selected_model=EXCLUDED.selected_model,
                    summaries=EXCLUDED.summaries, dialog_models=EXCLUDED.dialog_models
                """, uid, main.active_dialog[uid], main.selected_model[uid],
                    json.dumps(main.dialog_summaries.get(uid, {}), ensure_ascii=False),json.dumps(main.dialog_models.get(uid,{}),ensure_ascii=False))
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
            user = data.get("event_from_user")
            if user is None:
                for kind in ("message","callback_query","edited_message"):
                    item=getattr(event,kind,None)
                    if item is not None:
                        user=getattr(item,"from_user",None)
                        break
            if user is not None and not user.is_bot and self.main.is_allowed(user.id):
                try:
                    await save_telegram_profile(user.id,user.first_name,user.username)
                except Exception:
                    log.warning("Could not update Telegram profile")
            return await handler(event, data)
        finally:
            await save(self.main)

async def create_guest_key(code):
    await pool.execute("INSERT INTO guest_keys(code) VALUES($1)",code)

async def redeem_guest_key(code, uid):
    if len(code)>150:
        return False
    return await pool.fetchval("UPDATE guest_keys SET redeemed_by=$2 WHERE code=$1 AND NOT revoked AND (redeemed_by IS NULL OR redeemed_by=$2) RETURNING id",code,uid) is not None

async def save_telegram_profile(uid,first_name,username):
    await pool.execute("""INSERT INTO telegram_profiles(telegram_user_id,first_name,username)
        VALUES($1,$2,$3) ON CONFLICT(telegram_user_id) DO UPDATE SET
        first_name=EXCLUDED.first_name,username=EXCLUDED.username,updated_at=NOW()""",
        uid,(first_name or "")[:128],(username or "")[:64] or None)

async def list_guest_keys(page=0):
    return await pool.fetch("""SELECT k.id,k.code,k.redeemed_by,k.revoked,p.first_name,p.username,p.updated_at AS profile_updated_at
        FROM guest_keys k LEFT JOIN telegram_profiles p ON p.telegram_user_id=k.redeemed_by
        ORDER BY k.id DESC LIMIT 9 OFFSET $1""",max(0,page)*8)

async def get_guest_key(key_id):
    return await pool.fetchrow("SELECT id,code,redeemed_by,revoked FROM guest_keys WHERE id=$1",key_id)

async def change_guest_key(key_id,action):
    queries={
        "revoke":"UPDATE guest_keys SET revoked=TRUE WHERE id=$1 AND NOT revoked RETURNING id,redeemed_by",
        "restore":"UPDATE guest_keys SET revoked=FALSE WHERE id=$1 AND revoked RETURNING id,redeemed_by",
        "delete":"DELETE FROM guest_keys WHERE id=$1 RETURNING id,redeemed_by",
    }
    if action not in queries:
        raise ValueError("Invalid key action")
    async with pool.acquire() as con:
        async with con.transaction():
            row=await con.fetchrow(queries[action],key_id)
            if row is None:
                return None
            uid=row["redeemed_by"]
            active=bool(uid is not None and await con.fetchval(
                "SELECT EXISTS(SELECT 1 FROM guest_keys WHERE redeemed_by=$1 AND NOT revoked)",uid))
            return {"uid":uid,"active":active}


async def revoke_guest_key(key_id):
    return await pool.fetchval("UPDATE guest_keys SET revoked=TRUE WHERE id=$1 RETURNING redeemed_by",key_id)

async def has_guest_access(uid):
    return await pool.fetchval("SELECT EXISTS(SELECT 1 FROM guest_keys WHERE redeemed_by=$1 AND NOT revoked)",uid)

async def document_dialog_names(uid):
    return [r["dialog_key"] for r in await pool.fetch("SELECT DISTINCT dialog_key FROM user_documents WHERE owner_id=$1",uid)]

# Names are user-scoped keys for file and prompt storage.
DIALOG_CONTEXT_TABLES=("user_documents","document_search_state","visual_observations","document_mode_settings","document_workspaces","document_workspace_versions")

async def rename_dialog_context(uid,old,new):
    if old==new:
        return
    async with pool.acquire() as con:
        async with con.transaction():
            for table in DIALOG_CONTEXT_TABLES:
                if await con.fetchval(f"SELECT EXISTS(SELECT 1 FROM {table} WHERE owner_id=$1 AND dialog_key=$2)",uid,new):
                    # An orphaned empty-mode flag may remain after an older deletion.
                    if table=="document_mode_settings":
                        await con.execute("DELETE FROM document_mode_settings WHERE owner_id=$1 AND dialog_key=$2",uid,new)
                    else:
                        raise ValueError("Target dialogue already has stored context")
                await con.execute(f"UPDATE {table} SET dialog_key=$3 WHERE owner_id=$1 AND dialog_key=$2",uid,old,new)
            await con.execute("UPDATE personality_settings SET scope=$3 WHERE owner_id=$1 AND scope=$2",uid,"dialog:"+old,"dialog:"+new)

async def delete_dialog_context(uid,name):
    async with pool.acquire() as con:
        async with con.transaction():
            for table in reversed(DIALOG_CONTEXT_TABLES):
                await con.execute(f"DELETE FROM {table} WHERE owner_id=$1 AND dialog_key=$2",uid,name)
            await con.execute("DELETE FROM personality_settings WHERE owner_id=$1 AND scope=$2",uid,"dialog:"+name)


async def claim_guest_welcome(uid,limit=100):
    """Atomically reserve one welcome per guest account, including existing guests."""
    if pool is None or limit<=0:
        return False
    async with pool.acquire() as con:
        async with con.transaction():
            await con.fetchval("SELECT id FROM guest_welcome_state WHERE id=1 FOR UPDATE")
            if await con.fetchval("SELECT COUNT(*) FROM guest_welcome_claims")>=limit:
                return False
            return await con.fetchval("""INSERT INTO guest_welcome_claims(telegram_user_id)
                VALUES($1) ON CONFLICT DO NOTHING RETURNING telegram_user_id""",uid) is not None

async def welcome_voice_file():
    return await pool.fetchval("SELECT file_id FROM guest_welcome_state WHERE id=1")

async def reserve_welcome_generation():
    # Bound provider calls even when the provider is broken or the bot restarts.
    return await pool.fetchval("""UPDATE guest_welcome_state SET attempted_at=NOW()
        WHERE id=1 AND file_id IS NULL AND (attempted_at IS NULL OR attempted_at<NOW()-INTERVAL '1 hour')
        RETURNING id""") is not None

async def save_welcome_voice_file(file_id):
    await pool.execute("UPDATE guest_welcome_state SET file_id=$1 WHERE id=1",file_id)



async def record_guest_start(uid,first_name,username):
    """Record a private /start independently of the voice welcome allowance."""
    async with pool.acquire() as con:
        async with con.transaction():
            await con.execute("""INSERT INTO guest_starts(telegram_user_id)
                VALUES($1) ON CONFLICT(telegram_user_id) DO UPDATE SET last_started_at=NOW()""",uid)
            await con.execute("""INSERT INTO telegram_profiles(telegram_user_id,first_name,username)
                VALUES($1,$2,$3) ON CONFLICT(telegram_user_id) DO UPDATE SET
                first_name=EXCLUDED.first_name,username=EXCLUDED.username,updated_at=NOW()""",
                uid,(first_name or "")[:128],(username or "")[:64] or None)

async def list_unkeyed_guests(owner_uid,page=0):
    """Only observed private starts, excluding the owner and active key holders."""
    where="""FROM guest_starts g
        LEFT JOIN telegram_profiles p ON p.telegram_user_id=g.telegram_user_id
        WHERE g.telegram_user_id<>$1 AND NOT EXISTS (
            SELECT 1 FROM guest_keys k WHERE k.redeemed_by=g.telegram_user_id AND NOT k.revoked)"""
    async with pool.acquire() as con:
        async with con.transaction(isolation="repeatable_read",readonly=True):
            count=await con.fetchval("SELECT COUNT(*) "+where,owner_uid)
            rows=await con.fetch("""SELECT g.telegram_user_id AS redeemed_by,g.first_started_at,g.last_started_at,
                p.first_name,p.username,p.updated_at AS profile_updated_at,
                EXISTS(SELECT 1 FROM guest_keys old WHERE old.redeemed_by=g.telegram_user_id AND old.revoked) AS has_revoked_key
                """+where+" ORDER BY g.last_started_at DESC,g.telegram_user_id DESC LIMIT 8 OFFSET $2",
                owner_uid,max(0,page)*8)
            return count,rows

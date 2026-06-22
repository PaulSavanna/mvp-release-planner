from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from app.schemas import GenerationMeta, GenerationRecord, PlanResult


def get_connection(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection



def init_db(db_path: Path) -> None:
    with get_connection(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS generations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                idea TEXT NOT NULL,
                engine TEXT NOT NULL,
                meta_json TEXT NOT NULL DEFAULT '{}',
                result_json TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(generations)").fetchall()
        }
        if "meta_json" not in columns:
            connection.execute(
                "ALTER TABLE generations ADD COLUMN meta_json TEXT NOT NULL DEFAULT '{}'"
            )
        connection.commit()



def save_generation(db_path: Path, idea: str, meta: GenerationMeta, result: PlanResult) -> int:
    with get_connection(db_path) as connection:
        cursor = connection.execute(
            "INSERT INTO generations (idea, engine, meta_json, result_json) VALUES (?, ?, ?, ?)",
            (
                idea,
                meta.engine,
                meta.model_dump_json(),
                result.model_dump_json(),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)



def list_generations(db_path: Path, limit: int = 10) -> list[GenerationRecord]:
    with get_connection(db_path) as connection:
        rows = connection.execute(
            "SELECT id, idea, engine, meta_json, result_json, created_at FROM generations ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()

    items: list[GenerationRecord] = []
    for row in rows:
        meta_payload = row["meta_json"] or json.dumps(
            {"engine": row["engine"], "provider_attempted": row["engine"] == "provider"}
        )
        items.append(
            GenerationRecord(
                id=row["id"],
                idea=row["idea"],
                meta=GenerationMeta.model_validate_json(meta_payload),
                result=PlanResult.model_validate_json(row["result_json"]),
                created_at=row["created_at"],
            )
        )
    return items

"""Persistência analítica em SQLite para snapshots de cargas e auditorias."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


def _db_path() -> Path:
    custom = os.environ.get("LOGFILTER_DB_PATH")
    p = Path(custom) if custom else Path.home() / ".logfilter" / "historico.db"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _conn() -> sqlite3.Connection:
    con = sqlite3.connect(_db_path())
    con.row_factory = sqlite3.Row
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS historico_cargas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            criado_em TEXT NOT NULL,
            rotulo TEXT NOT NULL,
            origem TEXT,
            arquivos_json TEXT NOT NULL,
            periodo_inicio TEXT,
            periodo_fim TEXT,
            total_entradas INTEGER NOT NULL,
            total_vendas INTEGER NOT NULL,
            vendas_com_alerta INTEGER NOT NULL,
            valor_pago_total REAL NOT NULL,
            resumo_json TEXT NOT NULL
        )
        """
    )
    con.commit()
    return con


def _row_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "criado_em": row["criado_em"],
        "rotulo": row["rotulo"],
        "origem": row["origem"],
        "arquivos": json.loads(row["arquivos_json"]),
        "periodo": [row["periodo_inicio"], row["periodo_fim"]] if row["periodo_inicio"] else None,
        "total_entradas": row["total_entradas"],
        "total_vendas": row["total_vendas"],
        "vendas_com_alerta": row["vendas_com_alerta"],
        "valor_pago_total": row["valor_pago_total"],
        "resumo": json.loads(row["resumo_json"]),
    }


def salvar_carga(rotulo: Optional[str], status_dict: dict, resumo_dict: dict) -> dict:
    criado_em = datetime.now(timezone.utc).isoformat(timespec="seconds")
    titulo = (rotulo or "").strip() or f"Carga {criado_em[:19].replace('T', ' ')}"
    periodo = status_dict.get("periodo") or resumo_dict.get("periodo")
    p_ini = periodo[0] if isinstance(periodo, (list, tuple)) and len(periodo) >= 2 else None
    p_fim = periodo[1] if isinstance(periodo, (list, tuple)) and len(periodo) >= 2 else None
    with _conn() as con:
        cur = con.execute(
            """
            INSERT INTO historico_cargas (
                criado_em, rotulo, origem, arquivos_json, periodo_inicio, periodo_fim,
                total_entradas, total_vendas, vendas_com_alerta, valor_pago_total, resumo_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                criado_em,
                titulo,
                status_dict.get("origem"),
                json.dumps(status_dict.get("arquivos") or [], ensure_ascii=False),
                p_ini,
                p_fim,
                int(resumo_dict.get("total_entradas") or 0),
                int(resumo_dict.get("vendas") or 0),
                int(resumo_dict.get("vendas_com_alerta") or 0),
                float(resumo_dict.get("valor_pago_total") or 0.0),
                json.dumps(resumo_dict, ensure_ascii=False),
            ),
        )
        row = con.execute("SELECT * FROM historico_cargas WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_dict(row)


def listar_cargas(limit: int = 50) -> list[dict]:
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM historico_cargas ORDER BY id DESC LIMIT ?",
            (max(1, min(int(limit), 200)),),
        ).fetchall()
    return [_row_to_dict(r) for r in rows]


def obter_carga(carga_id: int) -> Optional[dict]:
    with _conn() as con:
        row = con.execute("SELECT * FROM historico_cargas WHERE id = ?", (carga_id,)).fetchone()
    return _row_to_dict(row) if row else None


def remover_carga(carga_id: int) -> bool:
    with _conn() as con:
        cur = con.execute("DELETE FROM historico_cargas WHERE id = ?", (carga_id,))
    return cur.rowcount > 0

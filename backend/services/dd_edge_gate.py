"""关单草案同事务双写闸 — drydock-14.

骨签: drydock-14-关单草案同事务双写闸
尾签: drydock-14

工程形态（已择定）：
- 主能力：关单边 + 草案边同事务同 tx_id 写入坞检快照表 dd_edge_snapshot；
  gate_key 一次性登记于 dd_edge_gate_tx，拒回刷；齐套灯只读同事务正式集合。
- 半写旁影：只沉入坞旁旁路账册 dd_edge_bypass（trusted=0），看板读旁路指纹集；
  联查禁并轨 —— 旁路指纹永不进入齐套正式集合。
"""
from __future__ import annotations

import hashlib
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

import db as _db


class EdgeGateConflict(RuntimeError):
    """门位争用 / 半写残影占用 / 已回刷——整笔拒写，齐套灯不亮。"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _open_conn(timeout: float = 10.0) -> sqlite3.Connection:
    _db.ensure_data_dir()
    conn = sqlite3.connect(str(_db.DB_PATH), timeout=timeout, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def _fingerprint(ship_id: int, edge_kind: str, edge_ref: str, gate_key: str) -> str:
    raw = f"{ship_id}|{edge_kind}|{edge_ref}|{gate_key}".encode("utf-8")
    return hashlib.sha1(raw).hexdigest()


def close_with_edge_gate(
    wo_id: int,
    draft_cert_no: str,
    actor: str,
    *,
    gate_key: str,
    tx_id: str | None = None,
) -> dict[str, Any]:
    """关单 + 草案边同事务双写；任一失败整笔回滚。

    与旧 close_work_order 并存的唯一新入口：边表行与齐套灯绑定同事务。
    """
    tx_id = tx_id or f"tx14-{uuid.uuid4().hex}"
    now = _now()
    conn = _open_conn()
    began = False
    try:
        conn.execute("BEGIN IMMEDIATE")
        began = True

        wo = _db.fetch_one(conn, "SELECT * FROM repair_work_orders WHERE id = ?", (wo_id,))
        if not wo:
            raise EdgeGateConflict("工单不存在")
        if wo["status"] == "已关闭":
            raise EdgeGateConflict("工单已关单，拒回刷")
        ship_id = int(wo["ship_id"])

        if _db.fetch_one(
            conn, "SELECT gate_key FROM dd_edge_gate_tx WHERE gate_key = ?", (gate_key,)
        ):
            raise EdgeGateConflict("门位已成交，拒回刷")

        # 联查禁并轨：同门 / 同草案号的半写残影仍悬置 → 不得转正。
        shadow = _db.fetch_one(
            conn,
            """
            SELECT id FROM dd_edge_bypass
            WHERE ship_id = ? AND resolved_at IS NULL
              AND (gate_key = ? OR (edge_kind = 'draft' AND edge_ref = ?))
            """,
            (ship_id, gate_key, draft_cert_no),
        )
        if shadow:
            raise EdgeGateConflict("半写残影占用门位，禁并轨")

        if not draft_cert_no:
            draft_cert_no = f"SWC-{wo['wo_no']}-DR"

        _db.execute(
            conn,
            "UPDATE repair_work_orders SET status = '已关闭', closed_at = ? WHERE id = ?",
            (now, wo_id),
        )
        _db.execute(
            conn,
            """
            INSERT INTO seaworth_certificates
            (ship_id, cert_no, cert_kind, issued_at, issued_by, void_reason, superseded_by, status, remarks)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ship_id,
                draft_cert_no,
                "适航",
                None,
                None,
                None,
                None,
                "草案",
                "关单草案同事务双写闸",
            ),
        )
        _db.execute(
            conn,
            """
            INSERT INTO dd_edge_snapshot (gate_key, ship_id, edge_kind, edge_ref, tx_id, written_at)
            VALUES (?, ?, 'close', ?, ?, ?)
            """,
            (gate_key, ship_id, wo["wo_no"], tx_id, now),
        )
        _db.execute(
            conn,
            """
            INSERT INTO dd_edge_snapshot (gate_key, ship_id, edge_kind, edge_ref, tx_id, written_at)
            VALUES (?, ?, 'draft', ?, ?, ?)
            """,
            (gate_key, ship_id, draft_cert_no, tx_id, now),
        )
        _db.execute(
            conn,
            """
            INSERT INTO dd_edge_gate_tx
            (gate_key, ship_id, tx_id, wo_id, draft_cert_no, state, committed_at)
            VALUES (?, ?, ?, ?, ?, 'committed', ?)
            """,
            (gate_key, ship_id, tx_id, wo_id, draft_cert_no, now),
        )
        _db.execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "edge_gate_close", "dd_edge_gate_tx", wo_id, f"{gate_key}/{tx_id}", now),
        )
        conn.execute("COMMIT")
        began = False
    except EdgeGateConflict:
        if began:
            conn.execute("ROLLBACK")
        raise
    except sqlite3.IntegrityError as exc:
        if began:
            conn.execute("ROLLBACK")
        raise EdgeGateConflict(f"门位争用：{exc}") from exc
    except Exception:
        if began:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()

    return {
        "gate_key": gate_key,
        "tx_id": tx_id,
        "ship_id": ship_id,
        "wo_id": wo_id,
        "draft_cert_no": draft_cert_no,
        "edges": 2,
    }


def formal_edges(ship_id: int) -> list[dict[str, Any]]:
    """同事务正式集合：只认 close+draft 同 tx_id 的双边。"""
    with _db.connect() as conn:
        return _db.fetch_all(
            conn,
            """
            SELECT e.* FROM dd_edge_snapshot e
            JOIN (
                SELECT tx_id FROM dd_edge_snapshot
                WHERE ship_id = ?
                GROUP BY tx_id
                HAVING COUNT(DISTINCT edge_kind) = 2
            ) pair ON pair.tx_id = e.tx_id
            WHERE e.ship_id = ?
            ORDER BY e.id
            """,
            (ship_id, ship_id),
        )


def completeness_lamp(ship_id: int) -> dict[str, Any]:
    """齐套灯：只跟同事务正式集合，旁路残影未清即熄。"""
    edges = formal_edges(ship_id)
    kinds = {e["edge_kind"] for e in edges}
    paired = kinds == {"close", "draft"} and len({e["tx_id"] for e in edges}) >= 1
    with _db.connect() as conn:
        row = _db.fetch_one(
            conn,
            "SELECT COUNT(*) AS n FROM dd_edge_bypass WHERE ship_id = ? AND resolved_at IS NULL",
            (ship_id,),
        )
    shadows = int(row["n"]) if row else 0
    lit = bool(paired and shadows == 0)
    return {
        "lit": lit,
        "source": "dd_edge_snapshot",
        "edge_rows": len(edges),
        "tx_id": edges[0]["tx_id"] if paired else None,
        "bypass_shadows": shadows,
    }


def record_edge_shadow(
    ship_id: int,
    edge_kind: str,
    edge_ref: str,
    *,
    gate_key: str,
    tx_id: str,
) -> dict[str, Any]:
    """半写残影只入旁路账册：trusted=0，永不点亮齐套灯。"""
    now = _now()
    fp = _fingerprint(int(ship_id), edge_kind, edge_ref, gate_key)
    with _db.connect() as conn:
        _db.execute(
            conn,
            """
            INSERT OR IGNORE INTO dd_edge_bypass
            (ship_id, edge_kind, edge_ref, gate_key, shadow_tx, fingerprint, trusted, resolved_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, NULL, ?)
            """,
            (int(ship_id), edge_kind, edge_ref, gate_key, tx_id, fp, now),
        )
        row = _db.fetch_one(
            conn,
            "SELECT * FROM dd_edge_bypass WHERE ship_id = ? AND fingerprint = ?",
            (int(ship_id), fp),
        )
    return row or {}


def bypass_fingerprints(ship_id: int) -> list[dict[str, Any]]:
    """看板读口：半写旁路指纹集（无信任列）。"""
    with _db.connect() as conn:
        return _db.fetch_all(
            conn,
            """
            SELECT id, ship_id, edge_kind, edge_ref, gate_key, shadow_tx,
                   fingerprint, trusted, resolved_at, created_at
            FROM dd_edge_bypass
            WHERE ship_id = ?
            ORDER BY id
            """,
            (ship_id,),
        )


def reconcile_edge_lamp(ship_id: int) -> dict[str, Any]:
    """边灯同事务对账：单边残影沉旁路，齐套灯不因此翻绿（幂等）。"""
    with _db.connect() as conn:
        halves = _db.fetch_all(
            conn,
            """
            SELECT e.* FROM dd_edge_snapshot e
            JOIN (
                SELECT tx_id FROM dd_edge_snapshot
                WHERE ship_id = ?
                GROUP BY tx_id
                HAVING COUNT(DISTINCT edge_kind) = 1
            ) half ON half.tx_id = e.tx_id
            WHERE e.ship_id = ?
            """,
            (ship_id, ship_id),
        )
        now = _now()
        for h in halves:
            fp = _fingerprint(int(ship_id), h["edge_kind"], h["edge_ref"], h["gate_key"])
            _db.execute(
                conn,
                """
                INSERT OR IGNORE INTO dd_edge_bypass
                (ship_id, edge_kind, edge_ref, gate_key, shadow_tx, fingerprint, trusted, resolved_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, NULL, ?)
                """,
                (
                    int(ship_id),
                    h["edge_kind"],
                    h["edge_ref"],
                    h["gate_key"],
                    h["tx_id"],
                    fp,
                    now,
                ),
            )
        row = _db.fetch_one(
            conn,
            "SELECT COUNT(*) AS n FROM dd_edge_bypass WHERE ship_id = ?",
            (ship_id,),
        )
        total = int(row["n"]) if row else 0
    return {"bypass_total": total, "lamp": completeness_lamp(ship_id)}

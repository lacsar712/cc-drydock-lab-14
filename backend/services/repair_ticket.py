"""修复工单 service."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services.defect_triage import list_defects
from services.dd_edge_gate import EdgeGateConflict


def list_work_orders(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = """
        SELECT w.*, s.ship_name, d.defect_code, d.grade
        FROM repair_work_orders w
        JOIN ships s ON s.id = w.ship_id
        LEFT JOIN defect_grades d ON d.id = w.defect_id
        """
        if ship_id:
            return fetch_all(conn, sql + " WHERE w.ship_id = ? ORDER BY w.id DESC", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY w.id DESC")


def open_work_order(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        wid = execute(
            conn,
            """
            INSERT INTO repair_work_orders
            (ship_id, wo_no, defect_id, trade, scope_text, status, dispatcher, started_at, closed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(payload["ship_id"]),
                payload["wo_no"],
                payload.get("defect_id"),
                payload["trade"],
                payload["scope_text"],
                payload.get("status", "待派发"),
                actor,
                payload.get("started_at"),
                None,
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "open", "repair_work_orders", wid, payload["wo_no"], now),
        )
    rows = list_work_orders()
    return next((r for r in rows if r["id"] == wid), {})


def close_work_order(wo_id: int, actor: str) -> dict[str, Any] | None:
    """旧关单口径已封闸：关单必须走同事务双写闸 close_with_edge_gate。

    保留本函数名做守卫，禁止单点关单绕过边表；调用即拒，齐套灯不亮。
    """
    raise EdgeGateConflict("关单须走关单草案同事务双写闸（close_with_edge_gate）")


def pending_defects_for_wo() -> list[dict[str, Any]]:
    confirmed = [d for d in list_defects() if d.get("status") == "已确认"]
    return confirmed
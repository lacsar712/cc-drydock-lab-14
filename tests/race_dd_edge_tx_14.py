"""双席脚本 race_dd_edge_tx_14 — 关单与草案边同刻，只准单席成交.

骨签: drydock-14-关单草案同事务双写闸
尾签: drydock-14

两席（两个独立 sqlite 连接 / 两线程）在同一门键上同时：
  席A 关单 + 草案边  席B 关单 + 草案边
要求 ok=1、conflict=1、half_writes=0；半写残影不得静默落库。

独立运行：
    python tests/race_dd_edge_tx_14.py
"""
from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DRYDOCK_DATA", "/tmp/dd-race-f14")


def _count_half_writes(ship_id: int) -> int:
    """统计本次竞态留下的孤儿边 / 孤儿草案证。"""
    import db

    half = 0
    with db.connect() as conn:
        txs = db.fetch_all(
            conn,
            "SELECT tx_id, GROUP_CONCAT(edge_kind) AS kinds FROM dd_edge_snapshot "
            "WHERE ship_id = ? GROUP BY tx_id",
            (ship_id,),
        )
        for tx in txs:
            kinds = sorted((tx["kinds"] or "").split(","))
            if kinds != ["close", "draft"]:
                half += 1
        orphans = db.fetch_one(
            conn,
            """
            SELECT COUNT(*) AS n FROM seaworth_certificates c
            WHERE c.ship_id = ? AND c.status = '草案'
              AND c.remarks = '关单草案同事务双写闸'
              AND NOT EXISTS (
                  SELECT 1 FROM dd_edge_snapshot e
                  WHERE e.ship_id = c.ship_id AND e.edge_kind = 'draft'
                    AND e.edge_ref = c.cert_no
              )
            """,
            (ship_id,),
        )
        half += int(orphans["n"]) if orphans else 0
    return half


def run_race(
    *,
    ship_id: int,
    wo_id: int,
    cert_no: str,
    gate_key: str,
    rounds: int = 1,
) -> dict[str, int]:
    """双席同刻竞态；返回 {ok, conflict, half_writes, elapsed_ms}。"""
    from services.dd_edge_gate import EdgeGateConflict, close_with_edge_gate

    stats = {"ok": 0, "conflict": 0, "half_writes": 0, "elapsed_ms": 0}
    lock = threading.Lock()
    start = time.monotonic()
    for r in range(max(1, rounds)):
        barrier = threading.Barrier(2)
        outcomes: list[str] = []

        def seat(label: str, seat_cert: str) -> None:
            barrier.wait(timeout=10)
            try:
                close_with_edge_gate(
                    wo_id,
                    seat_cert,
                    f"dispatcher-{label}",
                    gate_key=gate_key,
                )
                with lock:
                    outcomes.append("ok")
            except EdgeGateConflict:
                with lock:
                    outcomes.append("conflict")
            except Exception as exc:  # noqa: BLE001 — 任何其他异常视为半写
                with lock:
                    outcomes.append(f"error:{type(exc).__name__}")

        threads = [
            threading.Thread(target=seat, args=("A", f"{cert_no}-A"), daemon=True),
            threading.Thread(target=seat, args=("B", f"{cert_no}-B"), daemon=True),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        with lock:
            stats["ok"] += outcomes.count("ok")
            stats["conflict"] += outcomes.count("conflict")
            stats["half_writes"] += sum(1 for o in outcomes if o.startswith("error"))
        stats["half_writes"] += _count_half_writes(ship_id)
    stats["elapsed_ms"] = int((time.monotonic() - start) * 1000)
    return stats


def _standalone() -> int:
    import tempfile

    import db
    import seed

    tmp = Path(tempfile.mkdtemp(prefix="dd-race-seed-"))
    db.DATA_DIR = tmp
    db.DB_PATH = tmp / "drydock.sqlite3"
    db.DB_PATH.unlink(missing_ok=True)
    seed.seed_data()
    with db.connect() as conn:
        ship = db.fetch_one(conn, "SELECT id FROM ships WHERE imo_code = '9311444'")
        defect = db.fetch_one(
            conn,
            "SELECT id FROM defect_grades WHERE ship_id = ? AND defect_code = 'DEF-HULL-09'",
            (int(ship["id"]),),
        )
    from services.defect_triage import confirm_defect
    from services.repair_ticket import open_work_order

    confirm_defect(int(defect["id"]), "dispatcher")
    wo = open_work_order(
        {
            "ship_id": int(ship["id"]),
            "wo_no": "WO-RACE-14",
            "defect_id": int(defect["id"]),
            "trade": "船体",
            "scope_text": "双席脚本独立运行",
        },
        "dispatcher",
    )
    stats = run_race(
        ship_id=int(ship["id"]),
        wo_id=int(wo["id"]),
        cert_no="SWC-RACE-14",
        gate_key="dd-edge-tx14-standalone",
        rounds=1,
    )
    print({"骨签": "drydock-14-关单草案同事务双写闸", "尾签": "drydock-14", **stats})
    ok = stats["ok"] == 1 and stats["conflict"] == 1 and stats["half_writes"] == 0
    print("耗时自检:", "通过" if stats["elapsed_ms"] < 5000 else "未过")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_standalone())

"""drydock-14 · 关单草案同事务双写闸 — 三件红测（先红后改）.

骨签: drydock-14-关单草案同事务双写闸
尾签: drydock-14

夹具「关单与草案半边丢边仍齐套」：浙甬运7 已有已关闭工单 + 草案证，
但边表一行未落，现行状态口径仍打出「齐套」假绿。
"""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DRYDOCK_DATA", tempfile.mkdtemp(prefix="dd-f14-"))

SHIP_IMO = "9311444"  # 浙甬运7
DEFECT_CODE = "DEF-HULL-09"


def _fresh_database() -> int:
    """独立库：种入四船，返回浙甬运7 的 ship_id。"""
    import db

    tmp = Path(tempfile.mkdtemp(prefix="dd-f14-case-"))
    db.DATA_DIR = tmp
    db.DB_PATH = tmp / "drydock.sqlite3"
    db.DB_PATH.unlink(missing_ok=True)
    import seed

    seed.seed_data()
    with db.connect() as conn:
        row = db.fetch_one(conn, "SELECT id FROM ships WHERE imo_code = ?", (SHIP_IMO,))
    assert row is not None
    return int(row["id"])


def _defect_id(ship_id: int) -> int:
    import db

    with db.connect() as conn:
        row = db.fetch_one(
            conn,
            "SELECT id FROM defect_grades WHERE ship_id = ? AND defect_code = ?",
            (ship_id, DEFECT_CODE),
        )
    assert row is not None
    return int(row["id"])


def _legacy_status_says_complete(ship_id: int) -> bool:
    """现行状态口径（无同事务边表）：已关闭工单 + 草案证 + 已确认缺陷 ⇒ 齐套.

    这正是「半边丢边仍齐套」的假绿来源。
    """
    import db

    with db.connect() as conn:
        closed = db.fetch_all(
            conn,
            "SELECT id FROM repair_work_orders WHERE ship_id = ? AND status = '已关闭'",
            (ship_id,),
        )
        drafts = db.fetch_all(
            conn,
            "SELECT id FROM seaworth_certificates WHERE ship_id = ? AND status = '草案'",
            (ship_id,),
        )
        confirmed = db.fetch_all(
            conn,
            "SELECT id FROM defect_grades WHERE ship_id = ? AND status = '已确认'",
            (ship_id,),
        )
    return bool(closed) and bool(drafts) and bool(confirmed)


def _open_and_close_legacy_work_order(ship_id: int, wo_no: str) -> int:
    """造出历史半写行：已关闭工单但边表无行（闸上线前遗留）——夹具半边。"""
    import db
    from datetime import datetime

    from services.repair_ticket import open_work_order

    wo = open_work_order(
        {
            "ship_id": ship_id,
            "wo_no": wo_no,
            "defect_id": _defect_id(ship_id),
            "trade": "船体",
            "scope_text": "14 切口半写夹具",
        },
        "dispatcher",
    )
    with db.connect() as conn:
        db.execute(
            conn,
            "UPDATE repair_work_orders SET status = '已关闭', closed_at = ? WHERE id = ?",
            (datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), int(wo["id"])),
        )
    return int(wo["id"])


class EdgeTableFalseGreenTest(unittest.TestCase):
    """甲：盯边表 —— 半边丢边仍齐套时，边缺失即不得正式齐套。"""

    def test_a_half_lost_edges_must_not_light_lamp(self) -> None:
        from services.defect_triage import confirm_defect
        from services.seaworth_cert import create_draft

        ship_id = _fresh_database()
        wo_id = _open_and_close_legacy_work_order(ship_id, "WO-F14-A")
        create_draft(
            {"ship_id": ship_id, "cert_no": "SWC-F14-A-DR", "remarks": "夹具半边"},
            "dispatcher",
        )
        confirm_defect(_defect_id(ship_id), "dispatcher")

        # 夹具先打出假齐套：现行状态口径判齐套，边表却一行没有。
        legacy = _legacy_status_says_complete(ship_id)
        print(f"[夹具 关单与草案半边丢边仍齐套] legacy_status_complete={legacy}")
        self.assertTrue(legacy, "夹具未打出半写仍齐套")

        from services.dd_edge_gate import (
            EdgeGateConflict,
            close_with_edge_gate,
            completeness_lamp,
            formal_edges,
            record_edge_shadow,
        )

        # 边缺失 → 齐套灯必须熄，且不得回落到状态口径。
        lamp = completeness_lamp(ship_id)
        self.assertFalse(lamp["lit"], f"边表缺失仍亮齐套灯: {lamp}")
        self.assertEqual(formal_edges(ship_id), [], "边表应为空")
        self.assertEqual(lamp["source"], "dd_edge_snapshot")

        # 半写事务回滚后齐套灯必须熄：草案边槽被半写残影占用 → 闸整体回滚。
        gate_key = "dd-edge-tx14-A-rollback"
        record_edge_shadow(
            ship_id, "draft", "SWC-F14-A2-DR", gate_key=gate_key, tx_id="tx14-shadow"
        )
        with self.assertRaises(EdgeGateConflict):
            close_with_edge_gate(
                wo_id,
                "SWC-F14-A2-DR",
                "dispatcher",
                gate_key=gate_key,
            )

        import db

        with db.connect() as conn:
            close_rows = db.fetch_all(
                conn,
                "SELECT id FROM dd_edge_snapshot WHERE gate_key = ? AND edge_kind = 'close'",
                (gate_key,),
            )
            cert = db.fetch_one(
                conn,
                "SELECT id FROM seaworth_certificates WHERE cert_no = 'SWC-F14-A2-DR'",
            )
            gate_tx = db.fetch_one(
                conn, "SELECT tx_id FROM dd_edge_gate_tx WHERE gate_key = ?", (gate_key,)
            )
        self.assertEqual(close_rows, [], "关单半边成功：半写未回滚")
        self.assertIsNone(cert, "草案半边成功：闸内建草案未回滚")
        self.assertIsNone(gate_tx, "闸登记未回滚")
        self.assertFalse(completeness_lamp(ship_id)["lit"], "半写回滚后齐套灯必须熄")


class DraftBypassFalseGreenTest(unittest.TestCase):
    """乙：盯草案旁路 —— 对账不得把半写影标齐套假绿。"""

    def test_b_bypass_reconcile_must_not_flip_green(self) -> None:
        from services.dd_edge_gate import (
            bypass_fingerprints,
            completeness_lamp,
            formal_edges,
            reconcile_edge_lamp,
            record_edge_shadow,
        )

        ship_id = _fresh_database()
        # 只落草案边：半写残影。
        record_edge_shadow(
            ship_id, "draft", "SWC-F14-B-DR", gate_key="dd-edge-tx14-B", tx_id="tx14-b"
        )

        result = reconcile_edge_lamp(ship_id)
        lamp = completeness_lamp(ship_id)
        self.assertFalse(lamp["lit"], f"半写影被对账标成齐套: {lamp}")
        self.assertFalse(result["lamp"]["lit"], "对账结果不得亮假齐套灯")
        self.assertEqual(formal_edges(ship_id), [], "半写影不得进入同事务正式集合")

        fps = bypass_fingerprints(ship_id)
        self.assertTrue(fps, "半写残影未沉入坞旁旁路账册")
        self.assertTrue(all(int(f["trusted"]) == 0 for f in fps), "旁路指纹不得被信任")
        self.assertTrue(all(f["resolved_at"] is None for f in fps))
        self.assertFalse(
            {e["gate_key"] for e in formal_edges(ship_id)}
            & {f["gate_key"] for f in fps},
            "联查并轨：正式集合与旁路指纹集不得同门",
        )

        # 对账幂等：重复对账不得新增指纹。
        again = reconcile_edge_lamp(ship_id)
        self.assertEqual(
            again["bypass_total"], result["bypass_total"], "对账非幂等"
        )
        self.assertFalse(again["lamp"]["lit"])


class DualWriteRaceTest(unittest.TestCase):
    """争用：关单与草案边同刻半写，不得双成。"""

    def test_c_race_two_seats_must_not_double_succeed(self) -> None:
        from services.defect_triage import confirm_defect
        from services.repair_ticket import open_work_order

        ship_id = _fresh_database()
        confirm_defect(_defect_id(ship_id), "dispatcher")
        wo = open_work_order(
            {
                "ship_id": ship_id,
                "wo_no": "WO-F14-C",
                "defect_id": _defect_id(ship_id),
                "trade": "船体",
                "scope_text": "双席争用夹具",
            },
            "dispatcher",
        )

        spec = importlib.util.spec_from_file_location(
            "race_dd_edge_tx_14", TESTS / "race_dd_edge_tx_14.py"
        )
        assert spec and spec.loader
        race = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(race)

        stats = race.run_race(
            ship_id=ship_id,
            wo_id=int(wo["id"]),
            cert_no="SWC-F14-C-DR",
            gate_key="dd-edge-tx14-C",
            rounds=1,
        )
        self.assertEqual(stats["ok"], 1, f"双席未单席成交: {stats}")
        self.assertEqual(stats["conflict"], 1, f"争用未拒回刷: {stats}")
        self.assertEqual(stats["half_writes"], 0, f"出现静默半写: {stats}")
        self.assertLess(stats["elapsed_ms"], 5000, f"耗时自检未过: {stats}")

        from services.dd_edge_gate import completeness_lamp, formal_edges

        edges = formal_edges(ship_id)
        self.assertEqual(len(edges), 2, f"同事务双边未齐: {edges}")
        self.assertEqual({e["edge_kind"] for e in edges}, {"close", "draft"})
        self.assertEqual(len({e["tx_id"] for e in edges}), 1, "双边未同事务")
        self.assertTrue(completeness_lamp(ship_id)["lit"], "同事务双边应亮齐套灯")


if __name__ == "__main__":
    unittest.main(verbosity=2)

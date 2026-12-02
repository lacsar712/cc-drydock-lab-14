# cc-drydock-lab · 坞检台

**领域**：其他垂类 · 其他（船舶坞修适航）  
**题号前缀**：`drydock-*`  
**端口**：12920  
**栈**：Starlette + Uvicorn + SQLite；多 HTML 真翻页 + 左侧钢蓝导航轨

## 主链（中文 UI）

船名册 → 进坞申请 → 船体测厚 → 缺陷分级 → 修复工单 → 适航放行证（草案/正式，正式签发作废草案）→ 扣留匣 → 出坞贯验

## 账号

| 用户名 | 密码 | 权限 |
|--------|------|------|
| dispatcher | drydock | 写库 |
| observer | drydock | 只读 |

## 启动

```powershell
cd claude-workspace/cc-drydock-lab
docker compose up -d --build
```

登录：http://127.0.0.1:12920/login

## 自检

```powershell
cd claude-workspace/scripts
python _baseline_thickness.py cc-drydock-lab
python _smoke_lab_access.py --dir ../cc-drydock-lab
```

## drydock-14 · 关单草案同事务双写闸

骨签 `drydock-14-关单草案同事务双写闸` · 尾签 `drydock-14`

- 关单边与草案边在同一事务、同一 `tx_id` 落入坞检快照表 `dd_edge_snapshot`；`gate_key` 登记于 `dd_edge_gate_tx`，一次性成交、拒回刷。
- 齐套灯只读同事务正式集合（`GET /api/edges/lamp?ship_id=`），半写残影只入坞旁旁路账册 `dd_edge_bypass`（`trusted=0`，看板读 `GET /api/edges/bypass?ship_id=`），联查禁并轨。
- 旧口 `close_work_order` 已封闸，单点关单直接拒写；关单须走 `close_with_edge_gate`。
- 三件红测：`tests/test_dd_f14_a.py`（甲盯边表 / 乙盯草案旁路 / 争用双席）。
- 双席脚本：`tests/race_dd_edge_tx_14.py`（ok=1、conflict=1、half_writes=0）。

```powershell
python -m unittest tests.test_dd_f14_a -v
python tests/race_dd_edge_tx_14.py
```

## 外部设备占位

- `GET/POST /api/stubs/ultrasonic-gauge` → 501
- `GET/POST /api/stubs/dock-gate-plc` → 501

## 目录

- `backend/` Starlette 路由、services、seed、db
- `frontend/` 多页 HTML + `js/pages/*.js`
- `tests/` 主链与 seed 单测
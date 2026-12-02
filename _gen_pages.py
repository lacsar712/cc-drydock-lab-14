from pathlib import Path

ROOT = Path(__file__).parent / "frontend"
pages = [
    ("ships.html", "船名册", "/ships", "ships.js", "登记在坞船舶与坞修状态", False, False),
    ("dock_intake.html", "进坞申请", "/dock-intake", "dock_intake.js", "排坞与进坞进度", False, False),
    ("hull_thickness.html", "船体测厚", "/hull-thickness", "hull_thickness.js", "板厚读数与告警", True, False),
    ("defect_grading.html", "缺陷分级", "/defect-grading", "defect_grading.js", "船体缺陷 A-D 分级", True, False),
    ("repair_orders.html", "修复工单", "/repair-orders", "repair_orders.js", "缺陷闭环工单", True, True),
    ("seaworth_cert.html", "适航放行证", "/seaworth-cert", "seaworth_cert.js", "草案与正式证作废规则", True, False),
    ("detention_vault.html", "扣留匣", "/detention-vault", "detention_vault.js", "证书与报告扣留", False, False),
    ("exit_survey.html", "出坞贯验", "/exit-survey", "exit_survey.js", "出坞门禁贯验", True, False),
]
EDGE_CUT_SECTION = """    <section class="panel edge-cut-panel">
      <h2>{title} · 14 切口</h2>
      <div id="edge-cut-card" class="edge-cut-card">读取中…</div>
      <p class="chain-note">关单边与草案边同事务成败同源；半写禁亮齐套灯；边表行与齐套灯分栏，联查禁并轨。</p>
    </section>
"""
GATE_CLOSE_SECTION = """    <section class="panel gate-close-panel">
      <h2>关单草案同事务双写闸</h2>
      <form id="gate-close-form" class="action-form" data-write-only>
        <label>工单ID <input type="number" name="wo_id" /></label>
        <label>草案证号 <input type="text" name="draft_cert_no" /></label>
        <label>门键 <input type="text" name="gate_key" value="dd-edge-tx14-ui" /></label>
        <button type="submit" data-write-only>同事务关单</button>
      </form>
      <p class="chain-note">同事务写关单边与草案边；半写整笔回滚，齐套灯不亮。</p>
    </section>
"""
tpl = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>坞检台 · {title}</title>
  <link rel="stylesheet" href="/static/css/drydock.css" />
</head>
<body class="app-shell">
  <aside id="rail-nav" class="rail steel-blue"></aside>
  <div class="main-col">
    <header class="top-bar">
      <h1>{title}</h1>
      <p class="page-desc">{desc}</p>
      <p id="session-banner" class="session-banner">加载会话…</p>
    </header>
    <div id="flash-bar" class="flash-bar hidden"></div>
    <section class="panel">
      <h2>当前数据</h2>
      <div id="data-table" class="table-host"></div>
    </section>
    <section class="panel">
      <h2>业务操作</h2>
      <form id="action-form" class="action-form" data-write-only>
        <div id="form-fields"></div>
        <button type="submit" data-write-only>提交</button>
      </form>
    </section>
{gate_close}{edge_cut}    <section class="panel panel-secondary">
      <h2>链路说明</h2>
      <p class="chain-note">主链：船名册 → 进坞申请 → 船体测厚 → 缺陷分级 → 修复工单 → 适航放行证 → 扣留匣 → 出坞贯验</p>
      <p class="chain-note">本页路径：<code>{path}</code></p>
    </section>
  </div>
  <script src="/static/js/common.js"></script>
  <script src="/static/js/pages/{js}"></script>
</body>
</html>
"""
for fname, title, path, js, desc, edge_cut, gate_close in pages:
    edge_cut_html = EDGE_CUT_SECTION.format(title=title) if edge_cut else ""
    gate_close_html = GATE_CLOSE_SECTION if gate_close else ""
    (ROOT / fname).write_text(
        tpl.format(
            title=title,
            desc=desc,
            path=path,
            js=js,
            edge_cut=edge_cut_html,
            gate_close=gate_close_html,
        ),
        encoding="utf-8",
    )
print("ok", len(pages))
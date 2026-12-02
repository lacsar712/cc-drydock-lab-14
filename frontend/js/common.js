(function () {
  "use strict";

  var NAV = [
    { href: "/ships", label: "船名册" },
    { href: "/dock-intake", label: "进坞申请" },
    { href: "/hull-thickness", label: "船体测厚" },
    { href: "/defect-grading", label: "缺陷分级" },
    { href: "/repair-orders", label: "修复工单" },
    { href: "/seaworth-cert", label: "适航放行证" },
    { href: "/detention-vault", label: "扣留匣" },
    { href: "/exit-survey", label: "出坞贯验" },
  ];

  function currentPath() {
    return window.location.pathname.replace(/\/$/, "") || "/ships";
  }

  function buildRail(activeHref) {
    var ul = document.createElement("ul");
    ul.className = "rail-list";
    NAV.forEach(function (item) {
      var li = document.createElement("li");
      var a = document.createElement("a");
      a.href = item.href;
      a.textContent = item.label;
      if (item.href === activeHref) {
        a.classList.add("active");
      }
      li.appendChild(a);
      ul.appendChild(li);
    });
    var aside = document.getElementById("rail-nav");
    if (aside) {
      aside.innerHTML = "";
      var brand = document.createElement("div");
      brand.className = "rail-brand";
      brand.innerHTML = "<span>坞检台</span><small>steel-blue rail</small>";
      aside.appendChild(brand);
      aside.appendChild(ul);
      var foot = document.createElement("div");
      foot.className = "rail-foot";
      foot.innerHTML = '<a href="/logout">退出登录</a>';
      aside.appendChild(foot);
    }
  }

  function apiGet(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (res) {
      if (!res.ok) {
        throw new Error("请求失败 " + res.status);
      }
      return res.json();
    });
  }

  function apiPost(url, body) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (res) {
      return res.json().then(function (data) {
        if (!res.ok) {
          var msg = (data && data.error) || "写入被拒绝";
          throw new Error(msg);
        }
        return data;
      });
    });
  }

  function statusPill(text) {
    var span = document.createElement("span");
    span.className = "pill";
    span.textContent = text || "";
    return span;
  }

  // drydock-14 关单草案同事务双写闸 · 分轨读口
  // 齐套灯只跟被选边（同事务正式集合）；半写旁路独立读口，联查禁并轨。
  function resolveFocusShip(imoCode) {
    return apiGet("/api/ships").then(function (payload) {
      var items = payload.items || [];
      var hit = items.filter(function (row) {
        return String(row.imo_code) === String(imoCode);
      })[0];
      return hit ? hit.id : null;
    });
  }

  function mountEdgeCutCard(hostId, imoCode) {
    var host = document.getElementById(hostId);
    if (!host) {
      return;
    }
    host.innerHTML = "";
    var head = document.createElement("h3");
    head.className = "edge-cut-head";
    head.textContent = "14 切口 · 关单草案同事务双写闸（浙甬运7）";
    host.appendChild(head);

    var lampCol = document.createElement("div");
    lampCol.className = "edge-cut-col";
    var lampTitle = document.createElement("p");
    lampTitle.className = "edge-cut-title";
    lampTitle.textContent = "齐套灯（只跟同事务正式集合）";
    var lampBody = document.createElement("div");
    lampBody.className = "edge-cut-body";
    lampBody.textContent = "读取中…";
    lampCol.appendChild(lampTitle);
    lampCol.appendChild(lampBody);

    var bypassCol = document.createElement("div");
    bypassCol.className = "edge-cut-col";
    var bypassTitle = document.createElement("p");
    bypassTitle.className = "edge-cut-title";
    bypassTitle.textContent = "半写旁路指纹（看板只读，禁并轨）";
    var bypassBody = document.createElement("div");
    bypassBody.className = "edge-cut-body";
    bypassBody.textContent = "读取中…";
    bypassCol.appendChild(bypassTitle);
    bypassCol.appendChild(bypassBody);

    host.appendChild(lampCol);
    host.appendChild(bypassCol);

    resolveFocusShip(imoCode || "9311444")
      .then(function (shipId) {
        if (!shipId) {
          throw new Error("未找到浙甬运7");
        }
        return shipId;
      })
      .then(function (shipId) {
        apiGet("/api/edges/lamp?ship_id=" + encodeURIComponent(shipId))
          .then(function (payload) {
            var lamp = payload.lamp || {};
            lampBody.innerHTML = "";
            var pill = statusPill(lamp.lit ? "齐套" : "未齐套");
            pill.className += lamp.lit ? " pill-ok" : " pill-hold";
            lampBody.appendChild(pill);
            var detail = document.createElement("span");
            detail.className = "edge-cut-detail";
            detail.textContent =
              " 边行 " +
              (lamp.edge_rows == null ? "0" : lamp.edge_rows) +
              " · tx " +
              (lamp.tx_id || "—") +
              " · 半写影 " +
              (lamp.bypass_shadows == null ? "0" : lamp.bypass_shadows);
            lampBody.appendChild(detail);
          })
          .catch(function (err) {
            lampBody.textContent = "读口失败：" + (err.message || "未知");
          });

        apiGet("/api/edges/bypass?ship_id=" + encodeURIComponent(shipId))
          .then(function (payload) {
            var rows = payload.fingerprints || [];
            bypassBody.innerHTML = "";
            if (!rows.length) {
              bypassBody.textContent = "旁路账册无半写残影";
              return;
            }
            var table = document.createElement("table");
            table.className = "data-table edge-bypass-table";
            var thead = document.createElement("thead");
            var hr = document.createElement("tr");
            ["边种", "引用", "门键", "指纹", "受信"].forEach(function (label) {
              var th = document.createElement("th");
              th.textContent = label;
              hr.appendChild(th);
            });
            thead.appendChild(hr);
            table.appendChild(thead);
            var tbody = document.createElement("tbody");
            rows.forEach(function (row) {
              var tr = document.createElement("tr");
              [
                row.edge_kind,
                row.edge_ref,
                row.gate_key,
                String(row.fingerprint || "").slice(0, 12),
                Number(row.trusted) === 1 ? "是" : "否",
              ].forEach(function (val) {
                var td = document.createElement("td");
                td.textContent = val == null ? "" : String(val);
                tr.appendChild(td);
              });
              tbody.appendChild(tr);
            });
            table.appendChild(tbody);
            bypassBody.appendChild(table);
          })
          .catch(function (err) {
            bypassBody.textContent = "读口失败：" + (err.message || "未知");
          });
      })
      .catch(function (err) {
        lampBody.textContent = "读口失败：" + (err.message || "未知");
        bypassBody.textContent = "读口失败：" + (err.message || "未知");
      });
  }

  function renderTable(targetId, columns, rows) {
    var host = document.getElementById(targetId);
    if (!host) {
      return;
    }
    var table = document.createElement("table");
    table.className = "data-table";
    var thead = document.createElement("thead");
    var hr = document.createElement("tr");
    columns.forEach(function (col) {
      var th = document.createElement("th");
      th.textContent = col.label;
      hr.appendChild(th);
    });
    thead.appendChild(hr);
    table.appendChild(thead);
    var tbody = document.createElement("tbody");
    rows.forEach(function (row) {
      var tr = document.createElement("tr");
      columns.forEach(function (col) {
        var td = document.createElement("td");
        var val = row[col.key];
        if (col.render) {
          td.appendChild(col.render(val, row));
        } else {
          td.textContent = val == null ? "" : String(val);
        }
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    host.innerHTML = "";
    host.appendChild(table);
  }

  function flash(msg, isErr) {
    var bar = document.getElementById("flash-bar");
    if (!bar) {
      return;
    }
    bar.textContent = msg;
    bar.className = "flash-bar " + (isErr ? "flash-err" : "flash-ok");
    bar.classList.remove("hidden");
    window.setTimeout(function () {
      bar.classList.add("hidden");
    }, 4200);
  }

  function loadSessionBanner() {
    fetch("/session-info", { credentials: "same-origin" })
      .then(function (res) {
        return res.text();
      })
      .then(function (text) {
        var el = document.getElementById("session-banner");
        if (el) {
          el.textContent = text;
        }
      })
      .catch(function () {});
  }

  function bindWriteGuard() {
    var banner = document.getElementById("session-banner");
    if (banner && banner.textContent.indexOf("观察只读") >= 0) {
      document.querySelectorAll("[data-write-only]").forEach(function (node) {
        node.setAttribute("disabled", "disabled");
        node.title = "观察账号只读";
      });
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    buildRail(currentPath());
    loadSessionBanner();
    window.setTimeout(bindWriteGuard, 300);
  });

  window.DrydockUI = {
    apiGet: apiGet,
    apiPost: apiPost,
    renderTable: renderTable,
    flash: flash,
    statusPill: statusPill,
    mountEdgeCutCard: mountEdgeCutCard,
    currentPath: currentPath,
  };
})();
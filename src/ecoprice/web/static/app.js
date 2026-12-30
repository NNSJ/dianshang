/* ecoprice 演示页前端：现场调用后端 CLI，渲染对比表格与 SVG 图表 */
(function () {
  "use strict";

  var PLATFORM_COLORS = { jd: "#e1251b", taobao: "#ff5000", pdd: "#e02e24" };
  var PLATFORM_NAMES = { jd: "京东", taobao: "淘宝/天猫", pdd: "拼多多" };
  var SVG_NS = "http://www.w3.org/2000/svg";

  /* --------------------------------------------------------------- 工具 */
  function el(tag, attrs, parent) {
    var node = document.createElementNS(SVG_NS, tag);
    Object.keys(attrs || {}).forEach(function (k) {
      node.setAttribute(k, attrs[k]);
    });
    if (parent) parent.appendChild(node);
    return node;
  }

  function fmt(n) {
    return "¥" + Number(n).toFixed(2);
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  function emptyChart(node, msg) {
    node.innerHTML = '<div style="display:grid;place-items:center;height:100%;color:#94a3b8;font-size:13px">'
      + esc(msg) + "</div>";
  }

  function setupSvg(node) {
    node.innerHTML = "";
    var w = node.clientWidth || 460;
    var h = node.clientHeight || 265;
    var svg = el("svg", { viewBox: "0 0 " + w + " " + h, preserveAspectRatio: "none" }, node);
    return { svg: svg, w: w, h: h };
  }

  function niceTicks(min, max, count) {
    if (max === min) { max = min + 1; }
    var span = max - min;
    var step = Math.pow(10, Math.floor(Math.log10(span / count)));
    var err = (span / count) / step;
    if (err >= 7.5) step *= 10;
    else if (err >= 3.5) step *= 5;
    else if (err >= 1.5) step *= 2;
    var start = Math.floor(min / step) * step;
    var ticks = [];
    for (var v = start; v <= max + step * 0.5; v += step) ticks.push(Number(v.toFixed(6)));
    return ticks;
  }

  /* --------------------------------------------------------- 折线图 */
  function lineChart(node, series, opts) {
    if (!series || !series.length) { emptyChart(node, "暂无趋势数据"); return; }
    var c = setupSvg(node);
    var m = { t: 14, r: 14, b: 26, l: 46 };
    var iw = c.w - m.l - m.r, ih = c.h - m.t - m.b;

    var allDates = [], allVals = [];
    series.forEach(function (s) {
      s.points.forEach(function (p) {
        allDates.push(p[0]);
        allVals.push(p[1]);
      });
    });
    var vMin = Math.min.apply(null, allVals), vMax = Math.max.apply(null, allVals);
    var pad = (vMax - vMin) * 0.12 || 1;
    vMin -= pad; vMax += pad;
    var ticks = niceTicks(vMin, vMax, 4);

    var xIndex = {};
    allDates.forEach(function (d) { xIndex[d] = 1; });
    var dates = Object.keys(xIndex).sort();
    if (!dates.length) { emptyChart(node, "暂无趋势数据"); return; }

    var X = function (d) {
      var i = dates.indexOf(d);
      return m.l + (dates.length === 1 ? iw / 2 : (i / (dates.length - 1)) * iw);
    };
    var Y = function (v) { return m.t + ih - ((v - vMin) / (vMax - vMin)) * ih; };

    ticks.forEach(function (t) {
      var y = Y(t);
      if (y < m.t - 1 || y > m.t + ih + 1) return;
      el("line", { x1: m.l, x2: m.l + iw, y1: y, y2: y, class: "grid-line" }, c.svg);
      var tx = el("text", { x: m.l - 6, y: y + 3, class: "axis-text", "text-anchor": "end" }, c.svg);
      tx.textContent = t.toFixed(0);
    });
    el("line", { x1: m.l, x2: m.l + iw, y1: m.t + ih, y2: m.t + ih, class: "axis-line" }, c.svg);

    var stepX = Math.max(1, Math.ceil(dates.length / 6));
    dates.forEach(function (d, i) {
      if (i % stepX !== 0 && i !== dates.length - 1) return;
      var tx = el("text", { x: X(d), y: m.t + ih + 15, class: "axis-text", "text-anchor": "middle" }, c.svg);
      tx.textContent = d.slice(5);
    });

    series.forEach(function (s) {
      var pts = s.points.filter(function (p) { return dates.indexOf(p[0]) >= 0; });
      if (!pts.length) return;
      var d = pts.map(function (p, i) {
        return (i ? "L" : "M") + X(p[0]).toFixed(1) + " " + Y(p[1]).toFixed(1);
      }).join(" ");
      el("path", { d: d, class: "trend-line", stroke: s.color }, c.svg);
      pts.forEach(function (p) {
        el("circle", { cx: X(p[0]), cy: Y(p[1]), class: "trend-dot", fill: s.color }, c.svg);
      });
    });

    var lx = m.l, ly = m.t + 2;
    series.forEach(function (s) {
      el("rect", { x: lx, y: ly, width: 10, height: 3, fill: s.color }, c.svg);
      var t = el("text", { x: lx + 14, y: ly + 5, class: "legend-text" }, c.svg);
      t.textContent = s.name;
      lx += 14 + s.name.length * 12 + 12;
    });
    if (opts && opts.note) {
      var n = el("text", { x: m.l, y: c.h - 3, class: "axis-text" }, c.svg);
      n.textContent = opts.note;
    }
  }

  /* --------------------------------------------------------- 区间柱图 */
  function rangeChart(node, platforms) {
    if (!platforms.length) { emptyChart(node, "暂无平台数据"); return; }
    var c = setupSvg(node);
    var m = { t: 14, r: 12, b: 42, l: 50 };
    var iw = c.w - m.l - m.r, ih = c.h - m.t - m.b;
    var maxV = 0;
    platforms.forEach(function (p) { maxV = Math.max(maxV, p.max); });
    var ticks = niceTicks(0, maxV, 4);
    var top = ticks[ticks.length - 1] || maxV;
    var Y = function (v) { return m.t + ih - (v / top) * ih; };

    ticks.forEach(function (t) {
      var y = Y(t);
      el("line", { x1: m.l, x2: m.l + iw, y1: y, y2: y, class: "grid-line" }, c.svg);
      var tx = el("text", { x: m.l - 6, y: y + 3, class: "axis-text", "text-anchor": "end" }, c.svg);
      tx.textContent = t.toFixed(0);
    });

    var groupW = iw / platforms.length;
    var bw = Math.min(26, groupW / 3.4);
    platforms.forEach(function (p, i) {
      var cx = m.l + groupW * i + groupW / 2;
      [["min", p.min, "#4ecdc4"], ["avg", p.avg, "#ffb84d"], ["max", p.max, "#ff6b6b"]]
        .forEach(function (d, j) {
          var x = cx + (j - 1) * (bw + 2) - bw / 2;
          var y = Y(d[1]);
          el("rect", {
            x: x, y: y, width: bw, height: Math.max(1, m.t + ih - y),
            fill: d[2], rx: 2
          }, c.svg);
        });
      var t = el("text", { x: cx, y: m.t + ih + 16, class: "bar-label", "text-anchor": "middle" }, c.svg);
      t.textContent = p.name;
      var s = el("text", { x: cx, y: m.t + ih + 30, class: "axis-text", "text-anchor": "middle" }, c.svg);
      s.textContent = "均价 " + p.avg.toFixed(0);
    });
    el("line", { x1: m.l, x2: m.l + iw, y1: m.t + ih, y2: m.t + ih, class: "axis-line" }, c.svg);

    var legend = [["最低价", "#4ecdc4"], ["均价", "#ffb84d"], ["最高价", "#ff6b6b"]];
    var lx = m.l;
    legend.forEach(function (g) {
      el("rect", { x: lx, y: m.t - 10, width: 9, height: 9, fill: g[1], rx: 2 }, c.svg);
      var t = el("text", { x: lx + 13, y: m.t - 2, class: "legend-text" }, c.svg);
      t.textContent = g[0];
      lx += 66;
    });
  }

  /* ------------------------------------------------------- 性价比条形图 */
  function barChart(node, items) {
    if (!items.length) { emptyChart(node, "暂无性价比数据"); return; }
    var c = setupSvg(node);
    var m = { t: 10, r: 34, b: 22, l: 118 };
    var iw = c.w - m.l - m.r, ih = c.h - m.t - m.b;
    var maxV = 100;
    var rowH = ih / items.length;

    items.forEach(function (it, i) {
      var y = m.t + i * rowH;
      var bh = Math.min(15, rowH * 0.62);
      var label = el("text", { x: m.l - 8, y: y + bh / 2 + 4, class: "bar-label", "text-anchor": "end" }, c.svg);
      label.textContent = it.label;
      el("rect", { x: m.l, y: y + (rowH - bh) / 2, width: iw, height: bh, fill: "#f1f5f9", rx: 3 }, c.svg);
      el("rect", {
        x: m.l, y: y + (rowH - bh) / 2,
        width: Math.max(2, (it.value / maxV) * iw),
        height: bh, fill: it.value >= 80 ? "#2ec4b6" : "#a9c6e8", rx: 3
      }, c.svg);
      var vt = el("text", { x: m.l + iw + 6, y: y + bh / 2 + 4, class: "bar-label" }, c.svg);
      vt.textContent = it.value.toFixed(1);
    });
    el("line", { x1: m.l, x2: m.l, y1: m.t, y2: m.t + ih, class: "axis-line" }, c.svg);
    el("line", { x1: m.l + iw * 0.8, x2: m.l + iw * 0.8, y1: m.t, y2: m.t + ih, class: "grid-line" }, c.svg);
    var note = el("text", { x: m.l + iw * 0.8, y: c.h - 5, class: "axis-text", "text-anchor": "middle" }, c.svg);
    note.textContent = "推荐线 80";
  }

  /* ------------------------------------------------------------ 散点图 */
  function scatterChart(node, items) {
    if (!items.length) { emptyChart(node, "暂无散点数据"); return; }
    var c = setupSvg(node);
    var m = { t: 12, r: 14, b: 30, l: 48 };
    var iw = c.w - m.l - m.r, ih = c.h - m.t - m.b;
    var xs = items.map(function (i) { return i.price; });
    var ys = items.map(function (i) { return i.rating; });
    var xMin = Math.min.apply(null, xs), xMax = Math.max.apply(null, xs);
    var yMin = Math.min.apply(null, ys) - 0.2, yMax = Math.max.apply(null, ys) + 0.2;
    if (xMax === xMin) xMax = xMin + 1;
    var X = function (v) { return m.l + ((v - xMin) / (xMax - xMin)) * iw; };
    var Y = function (v) { return m.t + ih - ((v - yMin) / (yMax - yMin)) * ih; };

    niceTicks(yMin, yMax, 4).forEach(function (t) {
      var y = Y(t);
      el("line", { x1: m.l, x2: m.l + iw, y1: y, y2: y, class: "grid-line" }, c.svg);
      var tx = el("text", { x: m.l - 6, y: y + 3, class: "axis-text", "text-anchor": "end" }, c.svg);
      tx.textContent = t.toFixed(1);
    });
    niceTicks(xMin, xMax, 4).forEach(function (t) {
      var x = X(t);
      if (x < m.l - 1 || x > m.l + iw + 1) return;
      var tx = el("text", { x: x, y: m.t + ih + 14, class: "axis-text", "text-anchor": "middle" }, c.svg);
      tx.textContent = t.toFixed(0);
    });

    items.forEach(function (it) {
      var r = Math.max(4, Math.min(16, Math.sqrt(it.sales) / 3.2));
      el("circle", {
        cx: X(it.price), cy: Y(it.rating), r: r,
        fill: PLATFORM_COLORS[it.platform] || "#5b8def",
        "fill-opacity": 0.62, stroke: "#fff", "stroke-width": 1
      }, c.svg);
    });
    el("line", { x1: m.l, x2: m.l + iw, y1: m.t + ih, y2: m.t + ih, class: "axis-line" }, c.svg);
    var xl = el("text", { x: m.l + iw / 2, y: c.h - 2, class: "axis-text", "text-anchor": "middle" }, c.svg);
    xl.textContent = "价格 (元)   ·   气泡大小 = 销量";

    var lx = m.l, keys = ["jd", "taobao", "pdd"];
    keys.forEach(function (k) {
      if (!items.some(function (i) { return i.platform === k; })) return;
      el("circle", { cx: lx + 5, cy: m.t + 2, r: 4, fill: PLATFORM_COLORS[k], "fill-opacity": .7 }, c.svg);
      var t = el("text", { x: lx + 13, y: m.t + 6, class: "legend-text" }, c.svg);
      t.textContent = PLATFORM_NAMES[k];
      lx += 13 + PLATFORM_NAMES[k].length * 12 + 10;
    });
  }

  /* --------------------------------------------------------- 渲染表格 */
  function renderTable(report) {
    var tb = document.querySelector("#compare-table tbody");
    tb.innerHTML = report.items.map(function (it) {
      var offers = (it.offers || []).length > 1
        ? '<div class="chips">' + it.offers.map(function (o) {
            return '<span class="chip" style="border-color:' + (PLATFORM_COLORS[o.platform] || "#888")
              + '">' + esc(PLATFORM_NAMES[o.platform] || o.platform) + " " + fmt(o.price) + "</span>";
          }).join("") + "</div>"
        : "";
      var trend = "";
      if (it.trend) {
        var cls = it.trend.direction === "up" ? "up" : it.trend.direction === "down" ? "down" : "flat";
        var arrow = it.trend.direction === "up" ? "▲" : it.trend.direction === "down" ? "▼" : "—";
        trend = '<span class="' + cls + '">' + arrow + " " + it.trend.change_pct.toFixed(1) + "%</span>";
      }
      var tags = (it.tags || []).map(function (t) {
        return '<span class="tag">' + esc(t) + "</span>";
      }).join("") || '<span class="muted">-</span>';
      return "<tr>"
        + '<td class="rank">' + it.rank + "</td>"
        + '<td><div class="title-cell">' + esc(it.title) + "</div>"
        + '<div class="sub-cell">' + esc(it.shop_name || "未知店铺") + " · 评分 "
        + it.shop_rating.toFixed(1) + " · 销量 " + it.sales + "</div>" + offers + "</td>"
        + '<td class="price">' + fmt(it.price) + "</td>"
        + '<td><span class="plat-tag" style="background:' + (PLATFORM_COLORS[it.platform] || "#888")
        + '">' + esc(PLATFORM_NAMES[it.platform] || it.platform) + "</span></td>"
        + "<td>" + it.shop_rating.toFixed(1) + "</td>"
        + "<td>" + it.sales + "</td>"
        + '<td class="score">' + it.value_score.toFixed(1) + "</td>"
        + "<td>" + tags + "</td>"
        + "<td>" + trend + "</td>"
        + "</tr>";
    }).join("") || '<tr><td colspan="9" class="muted">无数据</td></tr>';
  }

  function renderCross(report) {
    var panel = document.getElementById("cross-panel");
    var tb = document.querySelector("#cross-table tbody");
    if (!report.compares.length) { panel.hidden = true; return; }
    panel.hidden = false;
    tb.innerHTML = report.compares.map(function (row) {
      var cells = report.platforms.map(function (p) {
        if (!(p in row.prices)) return '<td class="muted">-</td>';
        var isBest = p === row.best_platform;
        return '<td class="' + (isBest ? "best" : "") + '">' + fmt(row.prices[p]) + "</td>";
      }).join("");
      return "<tr>"
        + '<td><div class="title-cell">' + esc(row.title) + "</div></td>"
        + cells
        + '<td class="best">' + fmt(row.best_price) + "</td>"
        + '<td style="color:#b45309;font-weight:600">省 ' + fmt(row.spread) + " (" + row.spread_pct.toFixed(1) + "%)</td>"
        + "</tr>";
    }).join("");
  }

  function renderCards(report) {
    var s = report.stats || {};
    var cards = [
      ["原始记录", s.raw_count || 0, "采集到的原始条目"],
      ["清洗后", s.cleaned_count || 0, "字段归一化后"],
      ["去重后商品", s.group_count || 0, "同款聚类结果"],
      ["移除重复", s.duplicate_removed || 0, "跨平台同款合并"],
      ["跨平台同款", s.cross_platform_groups || 0, "可比价差"]
    ];
    document.getElementById("cards").innerHTML = cards.map(function (c) {
      return '<div class="card"><div class="k">' + c[0] + '</div><div class="v">' + c[1]
        + '</div><div class="s">' + c[2] + "</div></div>";
    }).join("");
  }

  function renderWarnings(report) {
    var panel = document.getElementById("warn-panel");
    var list = document.getElementById("warn-list");
    if (!report.warnings || !report.warnings.length) { panel.hidden = true; return; }
    panel.hidden = false;
    list.innerHTML = report.warnings.map(function (w) { return "<li>" + esc(w) + "</li>"; }).join("");
  }

  function renderCharts(report) {
    var ts = report.trend_series || { platform: {}, items: [] };
    var platformSeries = Object.keys(ts.platform || {}).map(function (p) {
      return {
        name: PLATFORM_NAMES[p] || p,
        color: PLATFORM_COLORS[p] || "#5b8def",
        points: ts.platform[p].map(function (x) { return [x[0], x[1]]; })
      };
    });
    lineChart(document.getElementById("chart-trend"), platformSeries, {
      note: "基于历史快照；首次运行时历史不足，曲线由确定性游走补齐"
    });

    var stats = (report.stats || {}).platform_stats || {};
    var platforms = Object.keys(stats).map(function (p) {
      return {
        name: PLATFORM_NAMES[p] || p,
        min: stats[p].min_price, avg: stats[p].avg_price, max: stats[p].max_price
      };
    });
    rangeChart(document.getElementById("chart-platform"), platforms);

    barChart(document.getElementById("chart-value"), report.items.slice(0, 10).map(function (it) {
      return { label: "#" + it.rank + " " + it.title.slice(0, 12), value: it.value_score };
    }));

    scatterChart(document.getElementById("chart-scatter"), report.items.map(function (it) {
      return { price: it.price, rating: it.shop_rating, sales: it.sales, platform: it.platform };
    }));
  }

  function renderReport(report) {
    renderCards(report);
    renderTable(report);
    renderCross(report);
    renderWarnings(report);
    renderCharts(report);
  }

  /* ------------------------------------------------------- 初始化示例 */
  function renderSample(sample) {
    var box = document.getElementById("sample-box");
    var hint = document.getElementById("sample-hint");
    var tabs = document.querySelectorAll(".sample-tabs .tab");
    var mode = "input";

    function draw() {
      tabs.forEach(function (t) { t.classList.toggle("active", t.dataset.tab === mode); });
      if (mode === "input") {
        var rows = sample.input_example || [];
        var lines = rows.map(function (r) {
          var head = "[" + r.platform + "] " + r.title;
          var body = "    价格: ¥" + r.price + "   销量: " + r.sales
            + "   店铺: " + r.shop_name + " (" + r.shop_rating + "分)"
            + "   来源: " + r.source;
          if (r.clean_title && r.clean_title !== r.title) {
            body += "\n    清洗 → " + r.clean_title;
          }
          return head + "\n" + body;
        });
        box.textContent = lines.join("\n\n") || "（无示例数据）";
        hint.textContent = "示例：模拟器为关键词《" + ((sample.keyword) || "") + "》生成的原始采集记录，"
          + "覆盖三个平台的同款商品；带营销噪声的标题会显示「清洗 →」后的结果。"
          + "点击「对应结果示例」查看清洗去重排序后的完整产出。";
      } else {
        var res = sample.result_example || {};
        var items = res.items || [];
        var lines2 = [
          "关键词: " + res.keyword,
          "原始 " + ((res.stats || {}).raw_count || 0) + " 条 → 清洗 "
          + ((res.stats || {}).cleaned_count || 0) + " 条 → 去重 "
          + ((res.stats || {}).group_count || 0) + " 款",
          ""
        ];
        items.slice(0, 8).forEach(function (it) {
          lines2.push("#" + it.rank + "  " + it.title);
          lines2.push("    价格: ¥" + it.price + "   平台: "
            + (PLATFORM_NAMES[it.platform] || it.platform) + "   性价比: "
            + it.value_score + "   标注: " + (it.tags || []).join(","));
        });
        box.textContent = lines2.join("\n");
        hint.textContent = "示例结果：清洗去重后按价格升序排列，并给出性价比得分与推荐标注。";
      }
    }

    tabs.forEach(function (t) {
      t.addEventListener("click", function () { mode = t.dataset.tab; draw(); });
    });
    draw();
  }

  /* ------------------------------------------------------------- 运行 */
  function setStatus(text, cls) {
    var node = document.getElementById("status");
    node.textContent = text;
    node.className = "status " + cls;
  }

  function log(line) {
    var box = document.getElementById("run-log");
    box.textContent += line + "\n";
    box.scrollTop = box.scrollHeight;
  }

  function runSearch(ev) {
    if (ev) ev.preventDefault();
    var keyword = document.getElementById("keyword").value.trim();
    if (!keyword) { setStatus("请输入关键词", "err"); return; }
    var platforms = [];
    document.querySelectorAll(".plat").forEach(function (c) {
      if (c.checked) platforms.push(c.value);
    });
    if (!platforms.length) { setStatus("请至少选择一个平台", "err"); return; }

    var btn = document.getElementById("run-btn");
    btn.disabled = true;
    setStatus("正在执行：python -m ecoprice search " + keyword + " …", "run");
    document.getElementById("run-log").textContent = "";
    var cmd = "$ ecoprice search \"" + keyword + "\" --platforms " + platforms.join(",")
      + " --format json\n";
    log(cmd);
    var t0 = Date.now();

    fetch("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        keyword: keyword,
        platforms: platforms,
        limit: parseInt(document.getElementById("limit").value, 10) || 15,
        offline: document.getElementById("offline").checked
      })
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (!data.ok) {
          setStatus("执行失败: " + (data.error || "未知错误"), "err");
          log("ERROR: " + (data.error || "未知错误"));
          if (data.traceback) log(data.traceback);
          return;
        }
        var report = data.report;
        renderReport(report);
        var secs = ((Date.now() - t0) / 1000).toFixed(1);
        setStatus("采集完成：" + report.keyword + " · " + (report.items || []).length
          + " 款商品 · 耗时 " + secs + "s", "ok");
        log("完成：去重后 " + ((report.stats || {}).group_count || 0) + " 款商品，耗时 " + secs + "s");
        (report.warnings || []).forEach(function (w) { log("WARN: " + w); });
      })
      .catch(function (err) {
        setStatus("请求异常: " + err, "err");
        log("ERROR: " + err);
      })
      .finally(function () { btn.disabled = false; });
  }

  document.getElementById("search-form").addEventListener("submit", runSearch);
  window.addEventListener("resize", function () {
    if (window.__lastReport) renderCharts(window.__lastReport);
  });

  fetch("/api/sample")
    .then(function (r) { return r.json(); })
    .then(function (sample) {
      renderSample(sample);
      if (sample.result_example && sample.result_example.items) {
        window.__lastReport = sample.result_example;
        renderReport(sample.result_example);
        setStatus("初始化示例已加载 — 输入关键词后点击「开始采集」即可现场运行脚本", "idle");
      }
    })
    .catch(function (e) {
      setStatus("示例加载失败: " + e, "err");
    });
})();

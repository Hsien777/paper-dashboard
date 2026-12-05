"use strict";

const content = document.querySelector("#content");
const tabs = document.querySelector("#tabs");
const loadState = document.querySelector("#load-state");
const colors = {
  tw: "#006e65", s2: "#315bc3", v2: "#8b3f90", benchmark: "#596c7b",
  turtle_crypto: "#c05621", turtle_traditional: "#0e7490",
  turtle_crypto_bh: "#596c7b", turtle_traditional_bh: "#596c7b",
};
const fallbackColors = ["#73510d", "#9c3455", "#455b9e", "#50702f"];
const units = { TWD: "元", USD: "美元", R: "R" };
const missing = "資料缺";
const numberFormat = new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 20 });
const fixedTwo = new Intl.NumberFormat("zh-TW", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const collator = new Intl.Collator("zh-TW", { numeric: true });

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value ?? missing;
  if (className) node.className = className;
  return node;
}

function number(value, suffix = "", signed = false, formatter = numberFormat) {
  if (!Number.isFinite(value)) return missing;
  return (signed && value > 0 ? "+" : "") + formatter.format(value) + suffix;
}

function money(value, currency, signed = false, formatter) {
  return number(value, units[currency] ? " " + units[currency] : "", signed, formatter);
}

function percent(value, formatter) {
  return formatter ? number(value, "%", false, formatter) : value == null ? missing : value + "%";
}

function panel(title) {
  const section = element("section", undefined, "panel");
  section.append(element("h2", title));
  return section;
}

function seriesColor(id) {
  if (Object.hasOwn(colors, id)) return colors[id];
  let index = 0;
  for (const character of id) index = (index + character.codePointAt(0)) % fallbackColors.length;
  return fallbackColors[index];
}

function markSeries(node, id) {
  node.style.setProperty("--series", seriesColor(id));
  return node;
}

function systemFormatter(system) {
  return system.money_decimals === 2 || system.id === "v2" ? fixedTwo : undefined;
}

function card(system) {
  const node = markSeries(element("article", undefined, "panel card"), system.id);
  const head = element("div", undefined, "card-head");
  const state = system.status === "持倉中" ? " active" : system.status === "暫停" ? " paused" : "";
  head.append(element("h2", system.name), element("span", system.status, "status" + state));
  const metrics = element("dl", undefined, "metrics");
  const formatter = systemFormatter(system);
  const results = [
    ["淨值", money(system.nav, system.currency, false, formatter)],
    ["今日盈虧", money(system.daily_pnl, system.currency, true, formatter), system.daily_pnl],
    ["累計盈虧", money(system.cumulative_pnl, system.currency, true, formatter), system.cumulative_pnl],
    ["持倉數", number(system.position_count, " 筆")],
    ["資料日期", system.as_of_date],
  ];
  for (const [label, value, pnl] of results) {
    const metric = element("div");
    const tone = pnl > 0 ? "positive" : pnl < 0 ? "negative" : "";
    metric.append(element("dt", label), element("dd", value, tone));
    metrics.append(metric);
  }
  const updated = system.updated_at_taipei ? system.updated_at_taipei + "（台北時間）" : missing;
  node.append(head, metrics);
  if (Number.isFinite(system.trade_count) && Number.isFinite(system.trade_target)) {
    node.append(element("p", "已平倉 " + Math.trunc(system.trade_count) + "/" +
      Math.trunc(system.trade_target), "secondary trade-progress"));
  }
  node.append(element("p", "最後更新　" + updated, "secondary"));
  return node;
}

function normalized(rows, key) {
  const base = rows?.find(row => row.t && Number.isFinite(row[key]))?.[key];
  return rows?.map(row => ({
    t: row.t,
    value: Number.isFinite(row[key]) && base ? row[key] / base * 100 : null,
  })) ?? [];
}

function buyAndHoldLine(system, transform) {
  return {
    id: system.id + "_bh", name: system.buy_and_hold?.name ?? "買進持有",
    rows: transform(system.buy_and_hold?.series), dashed: true,
  };
}

function navValues(rows) {
  return rows?.map(row => ({ t: row.t, value: row.nav })) ?? [];
}

function svgElement(tag, attributes = {}, label) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (label !== undefined) node.textContent = label;
  return node;
}

function timestamp(value) {
  if (!value) return NaN;
  return Date.parse(value.length === 10 ? value + "T00:00:00+08:00" : value.replace(" ", "T") + "+08:00");
}

const axisDate = new Intl.DateTimeFormat("zh-TW", { timeZone: "Asia/Taipei", month: "numeric", day: "numeric" });
const axisTime = new Intl.DateTimeFormat("zh-TW", { timeZone: "Asia/Taipei", month: "numeric", day: "numeric",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const axisNumber = new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 1 });

const axisMoney = new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 2 });
const adaptiveAxisFormats = [axisNumber, axisMoney,
  new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 3 })];

function renderChart(section, series, label, {
  showTime = false, monetary = false, adaptiveTicks = false, monetaryFormatter,
} = {}) {
  const legend = element("ul", undefined, "legend");
  for (const line of series) {
    const item = element("li");
    const swatch = markSeries(element("span", undefined, "legend-line" + (line.dashed ? " dashed" : "")), line.id);
    swatch.setAttribute("aria-hidden", "true");
    item.append(swatch, document.createTextNode(line.name + (line.rows.some(row => Number.isFinite(row.value)) ? "" : "（資料缺）")));
    legend.append(item);
  }
  section.append(legend);

  let min = Infinity, max = -Infinity, start = Infinity, end = -Infinity;
  for (const line of series) {
    for (const row of line.rows) {
      const time = timestamp(row.t);
      if (!Number.isFinite(time)) continue;
      start = Math.min(start, time);
      end = Math.max(end, time);
      if (Number.isFinite(row.value)) {
        min = Math.min(min, row.value);
        max = Math.max(max, row.value);
      }
    }
  }
  if (!Number.isFinite(min)) {
    section.append(element("p", missing, "secondary"));
    return;
  }
  const width = 1000, height = 300, left = 110, right = 970, top = 23, bottom = 260;
  const spread = max - min;
  const padding = spread ? spread * .12 : Math.abs(max) * .001 || 1;
  min -= padding;
  max += padding;
  const x = time => start === end ? (left + right) / 2 : left + (time - start) / (end - start) * (right - left);
  const y = value => top + (max - value) / (max - min) * (bottom - top);
  const svg = svgElement("svg", { viewBox: "0 0 " + width + " " + height, role: "img", "aria-label": label });
  const tickValues = Array.from({ length: 5 }, (_, i) => min + (max - min) * i / 4);
  let tickFormat = monetary ? monetaryFormatter ?? axisMoney : axisNumber;
  if (adaptiveTicks) {
    for (const formatter of adaptiveAxisFormats) {
      tickFormat = formatter;
      if (new Set(tickValues.map(value => formatter.format(value))).size === tickValues.length) break;
    }
  }
  const tickLabels = new Set();
  for (const value of tickValues) {
    const tick = tickFormat.format(value);
    if (tickLabels.has(tick)) continue;
    tickLabels.add(tick);
    const position = y(value);
    svg.append(svgElement("line", { x1: left, x2: right, y1: position, y2: position, class: "chart-grid" }),
      svgElement("text", { x: left - 9, y: position + 4, "text-anchor": "end", class: "chart-text" }, tick));
  }
  const dateFormat = showTime ? axisTime : axisDate;
  const divisions = start === end ? 0 : 5;
  for (let i = 0; i <= divisions; i++) {
    const time = divisions ? start + (end - start) * i / divisions : start;
    svg.append(svgElement("text", { x: x(time), y: bottom + 23,
      "text-anchor": i === divisions && divisions ? "end" : i === 0 && divisions ? "start" : "middle",
      class: "chart-text" }, dateFormat.format(time)));
  }
  // Each null terminates a segment. Single points remain visible as dots.
  for (const line of series) {
    let paths = "";
    let segment = [];
    const dots = [];
    function endSegment() {
      if (segment.length === 1) dots.push(segment[0]);
      if (segment.length > 1) paths += "M" + segment.map(point => point.join(",")).join("L");
      segment = [];
    }
    for (const row of line.rows) {
      const time = timestamp(row.t);
      if (!Number.isFinite(row.value) || !Number.isFinite(time)) {
        endSegment();
        continue;
      }
      segment.push([x(time).toFixed(2), y(row.value).toFixed(2)]);
    }
    endSegment();
    const stroke = seriesColor(line.id);
    const attributes = { d: paths, stroke, class: "chart-line" };
    if (line.dashed) attributes["stroke-dasharray"] = "6 5";
    if (paths) svg.append(svgElement("path", attributes));
    for (const [cx, cy] of dots) svg.append(svgElement("circle", { cx, cy, r: 3, fill: stroke }));
  }
  const viewport = element("div", undefined, "chart-scroll");
  viewport.tabIndex = 0;
  viewport.setAttribute("aria-label", label);
  viewport.append(svg);
  section.append(viewport);
  for (const line of series) {
    if (line.rows.some(row => Number.isFinite(row.value)) && line.rows.some(row => !Number.isFinite(row.value))) {
      section.append(element("p", line.name + "的曲線斷線處為資料缺", "secondary"));
    }
  }
}

function overview(data) {
  const stack = element("div", undefined, "stack");
  const cards = element("div", undefined, "cards");
  cards.append(...data.systems.map(card));
  const chart = panel("合併淨值曲線");
  const series = data.systems.map(system => ({
    id: system.id, name: system.name, rows: normalized(system.nav_series, "nav"),
  }));
  series.push({ id: "benchmark", name: data.benchmark.name,
    rows: normalized(data.benchmark.series, "close"), dashed: true });
  const comparisons = [
    { name: "台股 vs 加權", ids: ["tw", "benchmark"], note: "以期間起點為 100；虛線為加權指數" },
    { name: "S2.0 vs v2", ids: ["s2", "v2"], note: "以期間起點為 100", showTime: true, adaptiveTicks: true },
  ];
  for (const [id, name] of [
    ["turtle_crypto", "海龜 幣圈 vs 買進持有"],
    ["turtle_traditional", "海龜 傳統 vs 買進持有"],
  ]) {
    const system = data.systems.find(item => item.id === id);
    if (!system) continue;
    const benchmark = buyAndHoldLine(system, rows => normalized(rows, "nav"));
    series.push(benchmark);
    comparisons.push({ name, ids: [id, benchmark.id], adaptiveTicks: true,
      note: "以期間起點為 100；虛線為買進持有" });
  }
  const controls = element("div", undefined, "chart-switch");
  controls.setAttribute("role", "group");
  controls.setAttribute("aria-label", "選擇比較圖");
  const plot = element("div");
  function chooseComparison(comparison, button) {
    for (const control of controls.children) control.setAttribute("aria-pressed", String(control === button));
    plot.replaceChildren();
    renderChart(plot, series.filter(line => comparison.ids.includes(line.id)), comparison.name,
      { showTime: comparison.showTime, adaptiveTicks: comparison.adaptiveTicks });
    plot.append(element("p", comparison.note, "secondary"));
  }
  for (const comparison of comparisons) {
    const button = element("button", comparison.name);
    button.type = "button";
    button.addEventListener("click", () => chooseComparison(comparison, button));
    controls.append(button);
  }
  chart.append(controls, plot);
  chooseComparison(comparisons[0], controls.firstChild);
  const highlights = panel("今日重點與卡關狀態");
  const grid = element("div", undefined, "highlights");
  for (const system of data.systems) {
    const item = markSeries(element("article", undefined, "highlight"), system.id);
    const count = system.today_fills_count;
    const fills = count === 0 ? "無成交" : count == null ? missing : number(count, " 筆成交");
    item.append(element("h3", system.name),
      element("p", (system.as_of_date ?? missing) + "　" + fills),
      element("p", system.gate.label ?? missing, system.gate.blocked ? "blocked" : ""));
    if (system.gate.detail) item.append(element("p", system.gate.detail, "secondary"));
    if (system.gate.blocked && !system.gate.detail) item.append(element("p", missing, "secondary"));
    grid.append(item);
  }
  highlights.append(grid);
  stack.append(cards, chart, highlights);
  return stack;
}

function compare(a, b, ascending) {
  if (a == null) return b == null ? 0 : 1;
  if (b == null) return -1;
  const order = typeof a === "number" && typeof b === "number" ? a - b : collator.compare(a, b);
  return ascending ? order : -order;
}

function table(section, rows, columns, empty, sortable = false) {
  if (!rows?.length) {
    section.append(element("p", rows == null ? missing : empty, "secondary"));
    return;
  }
  const wrap = element("div", undefined, "table-scroll");
  wrap.tabIndex = 0;
  wrap.setAttribute("aria-label", section.querySelector("h2").textContent);
  const grid = element("table");
  const headers = grid.createTHead().insertRow();
  const body = grid.createTBody();
  let sortColumn = 0, ascending = false;
  function paint() {
    const ordered = sortable ? [...rows].sort((a, b) =>
      compare(a[columns[sortColumn].key], b[columns[sortColumn].key], ascending)) : rows;
    body.replaceChildren();
    for (const row of ordered) {
      const tr = body.insertRow();
      for (const column of columns) {
        const value = column.format ? column.format(row) : row[column.key];
        tr.append(element("td", value ?? missing, column.className));
      }
    }
    if (sortable) {
      columns.forEach((column, index) => {
        headers.cells[index].setAttribute("aria-sort", index === sortColumn ? (ascending ? "ascending" : "descending") : "none");
        headers.cells[index].firstChild.textContent = column.label + (index === sortColumn ? (ascending ? " ↑" : " ↓") : " ↕");
      });
    }
  }
  columns.forEach((column, index) => {
    const th = element("th");
    th.scope = "col";
    if (sortable) {
      const button = element("button", column.label);
      button.type = "button";
      button.addEventListener("click", () => {
        ascending = sortColumn === index ? !ascending : true;
        sortColumn = index;
        paint();
      });
      th.append(button);
    } else {
      th.textContent = column.label;
    }
    headers.append(th);
  });
  paint();
  wrap.append(grid);
  section.append(wrap);
}

function detail(system) {
  const stack = element("div", undefined, "stack");
  const summary = card(system);
  const formatter = systemFormatter(system);
  if (system.formal_name && (system.id === "v2" || String(system.id).startsWith("turtle_"))) {
    summary.append(element("p", system.formal_name, "secondary"));
  }

  const holdings = panel("持倉");
  const priceColumn = (label, key) => ({ label, key, className: "numeric",
    format: row => money(row[key], system.currency, key === "unrealized", formatter) });
  table(holdings, system.positions, [
    { label: "標的", key: "symbol" }, { label: "方向", key: "side" },
    { label: "數量", key: "qty", className: "numeric", format: row => {
      if (row.risk_pct != null) return "風險 " + percent(row.risk_pct, formatter);
      return system.currency === "USD" ? "1 筆" : number(row.qty, " 股");
    } },
    priceColumn("成本", "cost"), priceColumn("現價", "price"), priceColumn("未實現盈虧", "unrealized"),
    priceColumn("停損", "stop"), priceColumn("停利", "take"),
  ], "目前無持倉");

  const fills = panel("成交紀錄");
  if (system.fills?.length && system.fills.every(row => row.kind === "開倉")) {
    fills.append(element("p", "目前無已平倉成交", "secondary"));
  }
  const fillColumns = [
    { label: "時間（台北）", key: "time_taipei", className: "timestamp" },
    { label: "標的", key: "symbol" }, { label: "買／賣", key: "side" },
    priceColumn("價格", "price"),
    { label: "已實現盈虧", key: "realized", className: "numeric",
      format: row => money(row.realized, row.realized_unit, true, formatter) },
  ];
  if (system.currency === "USD") fillColumns.splice(3, 0, { label: "事件", key: "kind" });
  table(fills, system.fills, fillColumns, "目前無成交", true);

  const chart = panel("淨值曲線");
  const series = [{ id: system.id, name: system.name, rows: navValues(system.nav_series) }];
  if (system.buy_and_hold?.series) series.push(buyAndHoldLine(system, navValues));
  renderChart(chart, series, system.name + "的淨值曲線", {
    showTime: system.time_axis !== "date" && system.currency === "USD",
    monetary: true, monetaryFormatter: system.money_decimals === 2 ? formatter : undefined,
  });
  chart.append(element("p", "原幣單位 " + units[system.currency] + "　｜　最大回撤 " +
    percent(system.max_drawdown_pct, formatter), "secondary"));
  stack.append(summary, holdings, fills, chart);

  if (system.id === "tw") {
    const decisions = panel("每日決策");
    table(decisions, system.decisions, [
      { label: "日期", key: "date", className: "timestamp" }, { label: "行動", key: "action" },
      { label: "類別", className: "nowrap", format: row => row.formal ? "正式" : "非正式" },
      { label: "理由", key: "reason" },
    ], "目前無決策");
    const exclusions = panel("候選排除原因");
    table(exclusions, system.exclusions, [
      { label: "標的", format: row => [row.symbol, row.name].filter(Boolean).join(" ") || missing },
      { label: "排除原因", format: row => [row.verdict, row.reason].filter((value, index, values) =>
        value && values.indexOf(value) === index).join("｜") || missing },
    ], "目前無候選排除紀錄");
    stack.append(decisions, exclusions);
  }
  return stack;
}

function initialize(data) {
  document.querySelector("#generated").textContent = "資料產生時間　" +
    (data.generated_at_taipei ? data.generated_at_taipei + "（台北時間）" : missing);
  const choose = (system, button) => {
    content.replaceChildren(system ? detail(system) : overview(data));
    for (const tab of tabs.children) tab.setAttribute("aria-pressed", String(tab === button));
  };
  for (const system of [null, ...data.systems]) {
    const button = element("button", system?.name ?? "總覽");
    button.type = "button";
    button.addEventListener("click", () => choose(system, button));
    tabs.append(button);
  }
  choose(null, tabs.firstChild);
  tabs.hidden = false;
  loadState.hidden = true;
}

fetch("./data/dashboard.json")
  .then(response => {
    if (!response.ok) throw new Error("HTTP " + response.status);
    return response.json();
  })
  .then(initialize)
  .catch(() => {
    loadState.textContent = "資料缺。請確認已產生 dashboard.json，並透過本機靜態伺服器開啟看板。";
  });

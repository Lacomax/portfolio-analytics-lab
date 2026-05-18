/* ═══════════════════════════════════════════════════════════════════════════
 * Trading Dashboard — Client-Side Renderer
 * Fetches /api/data (JSON) and renders all dashboard sections in the browser.
 * Auto-refreshes every 60s via JSON fetch (no full-page reload).
 * ═══════════════════════════════════════════════════════════════════════════ */

"use strict";

// ── CONSTANTS ───────────────────────────────────────────────────────────────

const PORTFOLIO_COLORS = {
  conservative: "#3b82f6", hybrid: "#8b5cf6", smart: "#06b6d4",
  carver: "#f59e0b", max: "#ef4444", ib_live: "#10b981"
};
const PORTFOLIO_SHORT = {
  conservative: "CON", hybrid: "HYB", smart: "SMT",
  carver: "CVR", max: "MAX", ib_live: "IB"
};
const PORTFOLIO_ORDER = ["conservative", "hybrid", "smart", "carver", "max", "ib_live"];

const QUALITY_COLORS = {
  EXCELLENT: "#00c853", GOOD: "#ffd600", FAIR: "#9e9e9e",
  POOR: "#ff1744", IMPORTED: "#10b981"
};
const EXIT_REASON_COLORS = {
  STOP_LOSS: "#ff1744", TRAILING_STOP: "#ff9100", TARGET: "#00c853",
  TIME_EXIT: "#9e9e9e", PARTIAL_PROFIT: "#00bcd4", EOD_CLOSE: "#7c4dff",
  FRIDAY_CLOSE: "#7c4dff", SIGNAL_EXIT: "#ffd600", MANUAL: "#e0e0e0",
  MANUAL_TELEGRAM: "#e0e0e0", PROTECTIVE_CLOSE: "#ff5252", ROLL: "#9e9e9e",
  SMART_PARTIAL: "#00bcd4", CARVER_PARTIAL: "#00bcd4"
};
const EXIT_ORDER = [
  "TARGET", "PARTIAL_PROFIT", "SMART_PARTIAL", "CARVER_PARTIAL",
  "STOP_LOSS", "TRAILING_STOP", "PROTECTIVE_CLOSE", "TIME_EXIT",
  "EOD_CLOSE", "FRIDAY_CLOSE", "SIGNAL_EXIT", "MANUAL", "MANUAL_TELEGRAM", "ROLL"
];

// ── FORMATTING ──────────────────────────────────────────────────────────────

function n(val, def) { return val == null ? (def !== undefined ? def : 0) : val; }

function fmtMoney(val, sign) {
  // ``sign`` requests an explicit signed display ("+$26" / "-$26") used by
  // P&L cards. Without it we drop the prefix entirely (e.g. "$26" for the
  // raw equity number). The pre-fix version only emitted "+" for positives
  // and silently used Math.abs for negatives, producing "$26.49 (-0.21%)"
  // on the IB card — visually a gain, semantically a loss. Now negatives
  // always carry "-" when ``sign`` is true. Unsigned callers (avg_win,
  // avg_loss, commissions — all magnitudes pre-coloured by CSS class)
  // keep their previous behaviour: a bare ``$`` prefix.
  const abs = Math.abs(val).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (!sign) return "$" + abs;
  const prefix = val > 0 ? "+" : (val < 0 ? "-" : "");
  return prefix + "$" + abs;
}

function fmtPct(val, sign) {
  const p = sign && val > 0 ? "+" : "";
  return p + val.toFixed(2) + "%";
}

function fmtPrice(val) {
  if (Math.abs(val) < 1) return "$" + val.toFixed(4);
  if (Math.abs(val) < 100) return "$" + val.toFixed(2);
  return "$" + val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmtShares(val) {
  return val === Math.floor(val) ? String(Math.floor(val)) : val.toFixed(4);
}

function fmtTime(ts) {
  if (!ts) return "-";
  try {
    const d = new Date(ts);
    if (isNaN(d.getTime())) return ts.slice(0, 16);
    const months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
    return months[d.getMonth()] + " " + String(d.getDate()).padStart(2, "0") + " " +
           String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  } catch { return ts.slice(0, 16); }
}

function fmtDuration(entry, exit) {
  if (!entry) return "-";
  try {
    const e = new Date(entry);
    const x = exit ? new Date(exit) : new Date();
    const h = (x - e) / 3600000;
    if (h < 1) return Math.floor((x - e) / 60000) + "m";
    return h < 24 ? h.toFixed(1) + "h" : (h / 24).toFixed(1) + "d";
  } catch { return "-"; }
}

function pnlCls(val) {
  return val > 0 ? "positive" : val < 0 ? "negative" : "neutral";
}

function hexRgb(h) {
  h = h.replace("#", "");
  if (h.length === 3) h = h[0]+h[0]+h[1]+h[1]+h[2]+h[2];
  try {
    return parseInt(h.slice(0,2),16)+","+parseInt(h.slice(2,4),16)+","+parseInt(h.slice(4,6),16);
  } catch { return "136,136,136"; }
}

function sanitize(str) {
  const d = document.createElement("div");
  d.textContent = str;
  return d.innerHTML;
}

function classifySymbol(sym) {
  const s = sym.toUpperCase();
  if (s.endsWith("-USD")) return "CRYPTO";
  if (s.endsWith("-FUT")) return (s.startsWith("MET") || s.startsWith("BTC") || s.startsWith("ETH")) ? "CRYPTO" : "FUTURES";
  if (s.endsWith("-FX")) return "FOREX";
  if (s.endsWith("-CFD")) return "CFD";
  for (const sfx of [".L",".MC",".PA",".MI",".DE",".AS",".SW",".ST",".HE",".LS",".OL",".AT"])
    if (s.endsWith(sfx)) return "EU";
  for (const sfx of [".T",".HK",".SI",".KS",".NS",".AX",".TW",".SS",".SZ"])
    if (s.endsWith(sfx)) return "ASIA";
  for (const sfx of [".BA",".JO",".SA",".BK",".JK",".SN"])
    if (s.endsWith(sfx)) return "EMERGING";
  return "US";
}

function cleanExitReason(rsn) {
  rsn = rsn.replace(/EOD_CLOSE \(EOD close \((.+?)\)\)/g, "EOD_CLOSE ($1)");
  rsn = rsn.replace(/FRIDAY_CLOSE \(Friday close window \((.+?)\)\)/g, "FRIDAY_CLOSE ($1)");
  return rsn;
}

function exitReasonColor(rsn) {
  rsn = cleanExitReason(rsn);
  if (EXIT_REASON_COLORS[rsn]) return EXIT_REASON_COLORS[rsn];
  const base = rsn.split("(")[0].trim();
  return EXIT_REASON_COLORS[base] || "#888";
}

function symDisplay(sym, symbolNames) {
  const name = symbolNames && symbolNames[sym];
  return name ? name + " (" + sym + ")" : sym;
}

function calcHeat(positions, equity) {
  if (equity <= 0) return 0;
  let risk = 0;
  for (const p of positions) {
    const stop = n(p.trailing_stop) || n(p.stop_loss);
    if (!stop) continue; // Skip positions without stop (orphan IB, no paper match)
    risk += Math.abs(n(p.entry_price) - stop) * Math.abs(n(p.shares)) * n(p.multiplier, 1);
  }
  return (risk / equity) * 100;
}

function posProgress(pos) {
  const entry = n(pos.entry_price), stop = n(pos.stop_loss), target = n(pos.target);
  const curr = n(pos.current_price, entry), d = n(pos.direction, "long");
  const rng = d === "long" ? target - stop : stop - target;
  if (rng <= 0) return 50;
  const raw = d === "long" ? (curr - stop) / rng * 100 : (stop - curr) / rng * 100;
  return Math.max(0, Math.min(100, raw));
}

function calcSharpe(trades) {
  // Must match calc_sharpe_ratio() in src/utils/trade_stats.py exactly
  const returns = trades.map(t => n(t.pnl_pct) / 100);
  if (returns.length < 2) return 0;
  const mean = returns.reduce((a, b) => a + b, 0) / returns.length;
  const variance = returns.reduce((a, r) => a + (r - mean) ** 2, 0) / (returns.length - 1);
  const std = Math.sqrt(variance);
  if (std < 0.0001) return 0;
  const rfDaily = 0.05 / 250;
  return (mean - rfDaily) / std * Math.sqrt(250);
}

function calcTradeStats(trades) {
  const pnls = trades.map(t => n(t.pnl));
  const wins = pnls.filter(p => p > 0);
  const losses = pnls.filter(p => p <= 0);
  const durations = [];
  for (const t of trades) {
    if (t.entry_time && t.exit_time) {
      try {
        const h = (new Date(t.exit_time) - new Date(t.entry_time)) / 3600000;
        if (!isNaN(h)) durations.push(h);
      } catch { /* skip */ }
    }
  }
  const avgDur = durations.length ? durations.reduce((a, b) => a + b, 0) / durations.length : 0;
  let durStr;
  if (avgDur < 1) durStr = Math.floor(avgDur * 60) + "m";
  else if (avgDur < 24) durStr = avgDur.toFixed(1) + "h";
  else durStr = (avgDur / 24).toFixed(1) + "d";
  return {
    avg_win: wins.length ? wins.reduce((a, b) => a + b, 0) / wins.length : 0,
    avg_loss: losses.length ? losses.reduce((a, b) => a + b, 0) / losses.length : 0,
    best: pnls.length ? Math.max(...pnls) : 0,
    worst: pnls.length ? Math.min(...pnls) : 0,
    avg_dur: durStr
  };
}

// ── DOM UTILITIES ───────────────────────────────────────────────────────────

/** Create an element with attributes and children */
function el(tag, attrs, ...children) {
  const e = document.createElement(tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) {
    if (k === "className") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "dataset") Object.assign(e.dataset, v);
    else if (k === "style" && typeof v === "object") Object.assign(e.style, v);
    else e.setAttribute(k, v);
  }
  for (const c of children) {
    if (typeof c === "string") e.appendChild(document.createTextNode(c));
    else if (c) e.appendChild(c);
  }
  return e;
}

// ── PAGINATED TABLE ─────────────────────────────────────────────────────────

class PaginatedTable {
  constructor(containerId, columns, options = {}) {
    this.containerId = containerId;
    this.columns = columns; // [{key, label, sortable, filterable, render, numeric, sumable}]
    this.pageSize = options.pageSize || 50;
    this.data = [];
    this.filteredData = [];
    this.page = 0;
    this.sortCol = null;
    this.sortAsc = true;
    this.filters = {}; // {colIdx: Set<string>}
    this.tableId = options.tableId || containerId + "-tbl";
    this.storageKey = options.storageKey || "df_" + this.tableId;
    this._restoreFilters();
  }

  setData(data) {
    this.data = data;
    this._applyFiltersAndSort();
    this.page = 0;
    this.render();
  }

  _restoreFilters() {
    try {
      const stored = JSON.parse(localStorage.getItem(this.storageKey) || "{}");
      for (const [ci, vals] of Object.entries(stored)) {
        this.filters[ci] = new Set(vals);
      }
    } catch { /* ignore */ }
  }

  _persistFilters() {
    try {
      const obj = {};
      for (const [ci, set] of Object.entries(this.filters)) {
        obj[ci] = Array.from(set);
      }
      localStorage.setItem(this.storageKey, JSON.stringify(obj));
    } catch { /* ignore */ }
  }

  _applyFiltersAndSort() {
    let d = [...this.data];
    // Apply filters
    for (const [ci, allowed] of Object.entries(this.filters)) {
      const col = this.columns[parseInt(ci)];
      if (!col) continue;
      d = d.filter(row => {
        const val = this._cellText(row, parseInt(ci));
        return allowed.has(val);
      });
    }
    // Apply sort
    if (this.sortCol !== null) {
      const col = this.columns[this.sortCol];
      d.sort((a, b) => {
        let av = this._sortVal(a, this.sortCol);
        let bv = this._sortVal(b, this.sortCol);
        if (typeof av === "number" && typeof bv === "number") {
          return this.sortAsc ? av - bv : bv - av;
        }
        av = String(av); bv = String(bv);
        return this.sortAsc ? av.localeCompare(bv) : bv.localeCompare(av);
      });
    }
    this.filteredData = d;
  }

  _cellText(row, ci) {
    const col = this.columns[ci];
    if (!col) return "";
    const val = row[col.key];
    if (col.filterKey) return String(row[col.filterKey] || "");
    return String(val != null ? val : "");
  }

  _sortVal(row, ci) {
    const col = this.columns[ci];
    if (!col) return "";
    const val = row[col.sortKey || col.key];
    if (typeof val === "number") return val;
    if (typeof val === "string") {
      const num = parseFloat(val.replace(/[$,%+]/g, ""));
      if (!isNaN(num)) return num;
    }
    return val != null ? String(val) : "";
  }

  _totalPages() {
    return Math.max(1, Math.ceil(this.filteredData.length / this.pageSize));
  }

  _pageData() {
    const start = this.page * this.pageSize;
    return this.filteredData.slice(start, start + this.pageSize);
  }

  render() {
    const container = document.getElementById(this.containerId);
    if (!container) return;

    const pageData = this._pageData();
    const totalPages = this._totalPages();

    // Build table
    let html = '<div class="tw"><table id="' + this.tableId + '" aria-rowcount="' + this.filteredData.length + '">';

    // Thead
    html += "<thead><tr>";
    for (let i = 0; i < this.columns.length; i++) {
      const col = this.columns[i];
      const sortCls = this.sortCol === i ? (this.sortAsc ? " sorted-asc" : " sorted-desc") : "";
      const sortAttr = col.sortable !== false ? ' data-ci="' + i + '"' : "";
      const ariaSort = this.sortCol === i ? ' aria-sort="' + (this.sortAsc ? "ascending" : "descending") + '"' : "";
      const filterIcon = col.filterable !== false
        ? '<span class="th-filter' + (this.filters[i] ? " active" : "") + '" data-ci="' + i + '">&#9662;</span>'
        : "";
      html += "<th" + sortAttr + ariaSort + ' class="' + sortCls + '">' + sanitize(col.label) + filterIcon + "</th>";
    }
    html += "</tr></thead>";

    // Tbody
    html += "<tbody>";
    if (pageData.length === 0) {
      html += '<tr><td colspan="' + this.columns.length + '" class="empty-state">No data</td></tr>';
    }
    for (const row of pageData) {
      html += "<tr>";
      for (let i = 0; i < this.columns.length; i++) {
        const col = this.columns[i];
        html += "<td>" + (col.render ? col.render(row) : sanitize(String(row[col.key] != null ? row[col.key] : ""))) + "</td>";
      }
      html += "</tr>";
    }
    html += "</tbody>";

    // Tfoot (sums)
    const sums = this._calcSums();
    if (sums) {
      html += '<tfoot><tr class="sum-row">';
      for (let i = 0; i < this.columns.length; i++) {
        if (i === 0) html += '<td style="font-weight:700;color:var(--t2)">TOTAL (' + this.filteredData.length + ')</td>';
        else if (sums[i] !== undefined) {
          const cls = sums[i] > 0 ? "positive" : sums[i] < 0 ? "negative" : "muted";
          html += '<td class="' + cls + '">' + sums[i].toFixed(2) + "</td>";
        } else html += "<td></td>";
      }
      html += "</tr></tfoot>";
    }

    html += "</table></div>";

    // Pagination
    if (totalPages > 1) {
      html += '<div class="pagination">';
      html += '<button class="pg-btn" data-page="prev"' + (this.page === 0 ? " disabled" : "") + '>&laquo; Prev</button>';
      html += '<span class="pg-info">Page ' + (this.page + 1) + " of " + totalPages + " (" + this.filteredData.length + " rows)</span>";
      html += '<button class="pg-btn" data-page="next"' + (this.page >= totalPages - 1 ? " disabled" : "") + '>Next &raquo;</button>';
      html += "</div>";
    }

    container.innerHTML = html;

    // Bind events
    this._bindEvents(container);
  }

  _calcSums() {
    const hasSummable = this.columns.some(c => c.summable);
    if (!hasSummable) return null;
    const sums = {};
    for (let i = 0; i < this.columns.length; i++) {
      const col = this.columns[i];
      if (!col.summable) continue;
      let sum = 0, count = 0;
      for (const row of this.filteredData) {
        const val = parseFloat(row[col.key]);
        if (!isNaN(val)) { sum += val; count++; }
      }
      if (count > 0) sums[i] = sum;
    }
    return Object.keys(sums).length > 0 ? sums : null;
  }

  _bindEvents(container) {
    // Sort
    container.querySelectorAll("thead th[data-ci]").forEach(th => {
      th.addEventListener("click", (e) => {
        if (e.target.classList.contains("th-filter")) return;
        const ci = parseInt(th.dataset.ci);
        if (this.sortCol === ci) this.sortAsc = !this.sortAsc;
        else { this.sortCol = ci; this.sortAsc = true; }
        this._applyFiltersAndSort();
        this.page = 0;
        this.render();
      });
    });

    // Filter icons
    container.querySelectorAll(".th-filter[data-ci]").forEach(icon => {
      icon.addEventListener("click", (e) => {
        e.stopPropagation();
        this._showFilterDropdown(parseInt(icon.dataset.ci), icon);
      });
    });

    // Pagination
    container.querySelectorAll(".pg-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        if (btn.dataset.page === "prev" && this.page > 0) this.page--;
        else if (btn.dataset.page === "next" && this.page < this._totalPages() - 1) this.page++;
        this.render();
      });
    });
  }

  _showFilterDropdown(ci, iconEl) {
    // Remove existing dropdowns
    document.querySelectorAll(".filter-dropdown").forEach(d => d.remove());

    // Collect unique values from full data
    const values = [...new Set(this.data.map(row => this._cellText(row, ci)))].filter(Boolean).sort();
    if (!values.length) return;

    const curChecked = this.filters[ci] || null;

    const dd = el("div", { className: "filter-dropdown" });

    // All/None buttons
    const btnRow = el("div", { className: "fd-btns" });
    const selAll = el("button", { className: "fd-btn" }, "All");
    const clrAll = el("button", { className: "fd-btn" }, "None");
    btnRow.appendChild(selAll);
    btnRow.appendChild(clrAll);
    dd.appendChild(btnRow);

    // Checkboxes
    for (const val of values) {
      const label = el("label", { className: "fd-label" });
      const cb = el("input", { type: "checkbox", value: val });
      cb.checked = curChecked ? curChecked.has(val) : true;
      cb.addEventListener("change", () => this._applyDropdownFilter(dd, ci, values.length));
      label.appendChild(cb);
      label.appendChild(document.createTextNode(" " + val));
      dd.appendChild(label);
    }

    selAll.addEventListener("click", () => {
      dd.querySelectorAll("input[type=checkbox]").forEach(cb => { cb.checked = true; });
      this._applyDropdownFilter(dd, ci, values.length);
    });
    clrAll.addEventListener("click", () => {
      dd.querySelectorAll("input[type=checkbox]").forEach(cb => { cb.checked = false; });
      this._applyDropdownFilter(dd, ci, values.length);
    });

    // Position near icon
    const rect = iconEl.getBoundingClientRect();
    dd.style.position = "fixed";
    dd.style.left = Math.max(0, rect.left) + "px";
    dd.style.top = (rect.bottom + 2) + "px";
    document.body.appendChild(dd);

    // Close on outside click
    setTimeout(() => {
      const close = (e) => {
        if (!dd.contains(e.target)) { dd.remove(); document.removeEventListener("click", close); }
      };
      document.addEventListener("click", close);
    }, 0);
  }

  _applyDropdownFilter(dd, ci, totalCount) {
    const checked = new Set();
    dd.querySelectorAll("input[type=checkbox]:checked").forEach(cb => checked.add(cb.value));
    if (checked.size === totalCount) delete this.filters[ci];
    else this.filters[ci] = checked;
    this._persistFilters();
    this._applyFiltersAndSort();
    this.page = 0;
    this.render();
  }
}

// ── RENDER: Header ──────────────────────────────────────────────────────────

function renderHeader(data) {
  const meta = data.metadata || {};
  const sig = data.signals || {};
  const regime = meta.current_regime || sig.regime || "UNKNOWN";
  const cryptoR = meta.crypto_regime || sig.crypto_regime || "-";
  const vix = meta.current_vix || sig.vix || 0;
  const ts = data.now || new Date().toISOString();
  const version = data.version || "dev";

  const regimeCls = regime.includes("BULL") ? "bg-bull" : regime.includes("BEAR") ? "bg-bear" : "bg-side";
  const cryptoCls = String(cryptoR).includes("BULL") ? "bg-bull" : String(cryptoR).includes("BEAR") ? "bg-bear" : "bg-side";
  const vixCls = vix < 15 ? "low" : vix > 25 ? "high" : "normal";

  const sub = document.getElementById("header-sub");
  if (sub) {
    try {
      const d = new Date(ts);
      sub.textContent = "Live \u2014 " + d.toLocaleString() + " \u00b7 " + version + " \u00b7 Auto-refresh 60s";
    } catch {
      sub.textContent = "Live \u2014 " + ts + " \u00b7 " + version;
    }
  }

  const right = document.getElementById("header-right");
  if (right) {
    right.innerHTML =
      '<span class="badge ' + regimeCls + '">Market: ' + sanitize(regime.replace(/_/g, " ")) + '</span>' +
      '<span class="badge ' + cryptoCls + '">Crypto: ' + sanitize(String(cryptoR)) + '</span>' +
      '<span class="badge bg-vix ' + vixCls + '">VIX ' + vix.toFixed(1) + '</span>' +
      '<div class="refresh-wrap">' +
        (_refreshPaused
          ? '<span class="badge paused-state">PAUSED</span>'
          : '<span class="badge bg-active"><span class="pulse">&#9679;</span> Live</span>') +
        '<span class="badge refresh-cd" id="refresh-cd" aria-live="polite" title="Auto-refresh countdown">' + (_refreshPaused ? "paused" : "60s") + '</span>' +
        '<button class="refresh-btn pause-btn" id="refresh-btn" title="Pause/Resume auto-refresh">' + (_refreshPaused ? "&#9654; Resume" : "&#10074;&#10074; Pause") + '</button>' +
        '<button class="refresh-btn manual-btn" id="refresh-manual" title="Refresh now">&#8635;</button>' +
      '</div>';
    // Bind refresh buttons
    const btnPause = document.getElementById("refresh-btn");
    const btnManual = document.getElementById("refresh-manual");
    if (btnPause) btnPause.addEventListener("click", toggleRefresh);
    if (btnManual) btnManual.addEventListener("click", refreshNow);
  }
}

// ── RENDER: Portfolio Cards ─────────────────────────────────────────────────

function renderPortfolioCards(data) {
  const container = document.getElementById("overview");
  if (!container) return;
  const portfolios = data.portfolios || {};

  const bestPnl = Math.max(...PORTFOLIO_ORDER
    .filter(pn => portfolios[pn] && typeof portfolios[pn] === "object")
    .map(pn => portfolios[pn].total_pnl || -9e9));

  let cards = "";
  for (const pname of PORTFOLIO_ORDER) {
    const pd = portfolios[pname];
    if (!pd || typeof pd !== "object") continue;
    const c = PORTFOLIO_COLORS[pname] || "#888";
    const short = PORTFOLIO_SHORT[pname] || pname.slice(0, 3).toUpperCase();
    const eq = pd.equity || 10000;
    const pnl = pd.total_pnl || 0;
    const pnlP = pd.pnl_pct || 0;
    const wr = pd.win_rate || 0;
    const dd = pd.max_drawdown || 0;
    const w = pd.wins || 0;
    const lo = pd.losses || 0;
    const nop = pd.open_positions || 0;
    const comm = pd.total_commissions || 0;
    const heat = calcHeat(pd.position_details || [], eq);
    const nm = pd.name || pname.charAt(0).toUpperCase() + pname.slice(1);
    const leader = (pnl === bestPnl && pnl > 0) ? '<span class="leader">LEADER</span>' : "";
    const trades = pd.trades_history || [];
    const sharpe = calcSharpe(trades);
    const ts = calcTradeStats(trades);

    cards += '<div class="pf-card">' +
      '<div class="acc pf-accent-' + pname + '"></div>' + leader +
      '<div class="nm pf-' + pname + '">' + short + ' \u2014 ' + sanitize(nm) + '</div>' +
      '<div class="eq">' + fmtMoney(eq) + '</div>' +
      '<div class="pl ' + pnlCls(pnl) + '">' + fmtMoney(pnl, true) + ' (' + fmtPct(pnlP, true) + ')</div>' +
      '<div class="mets">' +
        '<div class="met"><span>Win/Loss</span><span>' + w + 'W / ' + lo + 'L</span></div>' +
        '<div class="met"><span>Win Rate</span><span>' + wr.toFixed(1) + '%</span></div>' +
        '<div class="met"><span>Open</span><span>' + nop + '</span></div>' +
        '<div class="met"><span>Max DD</span><span class="negative">' + dd.toFixed(2) + '%</span></div>' +
        '<div class="met"><span>Heat</span><span class="' + (heat > 4 ? "negative" : "positive") + '">' + heat.toFixed(1) + '%</span></div>' +
        '<div class="met"><span>Sharpe</span><span class="' + pnlCls(sharpe) + '">' + sharpe.toFixed(2) + '</span></div>' +
      '</div>' +
      '<div class="mets3">' +
        '<div class="met"><span>Avg Win</span><span class="positive">' + fmtMoney(ts.avg_win) + '</span></div>' +
        '<div class="met"><span>Avg Loss</span><span class="negative">' + fmtMoney(ts.avg_loss) + '</span></div>' +
        '<div class="met"><span>Avg Duration</span><span class="muted">' + ts.avg_dur + '</span></div>' +
        '<div class="met"><span>Best Trade</span><span class="positive">' + fmtMoney(ts.best, true) + '</span></div>' +
        '<div class="met"><span>Worst Trade</span><span class="negative">' + fmtMoney(ts.worst, true) + '</span></div>' +
        '<div class="met"><span>Commissions</span><span class="muted">' + fmtMoney(comm) + '</span></div>' +
      '</div>' +
    '</div>';
  }

  container.innerHTML =
    '<div class="section-hdr"><h2>Portfolio Performance</h2></div>' +
    '<div class="pf-grid">' + cards + '</div>';
}

// ── RENDER: Equity Curve ────────────────────────────────────────────────────

let _equityChart = null;
let _eqFullData = null;
let _eqSelectedPortfolio = "all";
let _eqCurrentDays = "all";
let _eqLatestData = null;

function renderEquityCurve(data) {
  const container = document.getElementById("equity");
  if (!container) return;
  _eqLatestData = data;
  const portfolios = data.portfolios || {};

  const today = new Date().toISOString().slice(0, 10);
  const allDates = new Set();
  const pfTrades = {};
  const pfInitials = {};
  const pfClosedHistory = {};

  // Prefer DB-backed daily snapshot history when present (canonical, immutable
  // values the bot wrote at each save_state cycle). Falls back to trades-based
  // reconstruction when missing (pre-cutover state files, IB live aggregate).
  // The trades-walk approach diverges from reality whenever the trades list
  // loses entries (e.g. partial-exit filtering — v3.137.7 incident).
  const pfHistory = {};
  for (const pname of PORTFOLIO_ORDER) {
    const pd = portfolios[pname];
    if (!pd || typeof pd !== "object") continue;
    const trades = [...(pd.trades_history || [])].sort((a, b) => (a.exit_time || "").localeCompare(b.exit_time || ""));
    const history = Array.isArray(pd.equity_history) ? pd.equity_history : [];
    const closedHistory = Array.isArray(pd.closed_equity_history) ? pd.closed_equity_history : [];
    const initial = pd.initial_capital || 10000;
    const eqNow = pd.equity || initial;
    if (!trades.length && !history.length && Math.abs(eqNow - initial) < 0.01 && pname !== "ib_live") continue;
    pfTrades[pname] = trades;
    pfHistory[pname] = history;
    pfClosedHistory[pname] = closedHistory;
    pfInitials[pname] = initial;
    for (const h of history) {
      if (h && h.date) allDates.add(h.date);
    }
    if (!history.length) {
      // Fallback path — no snapshot history. Date-set must come from trades.
      for (const t of trades) {
        const xt = (t.exit_time || "").slice(0, 10);
        if (xt) allDates.add(xt);
      }
    }
    allDates.add(today);
  }

  if (!allDates.size) {
    container.innerHTML = "";
    return;
  }

  const sortedDates = [...allDates].sort();
  const datasets = [];
  const closedSeriesByPf = {};   // pname -> [closed_eq_per_date]
  const totalSeriesByPf = {};    // pname -> [total_eq_per_date]

  for (const [pname, trades] of Object.entries(pfTrades)) {
    const color = PORTFOLIO_COLORS[pname] || "#888";
    const short = PORTFOLIO_SHORT[pname] || pname.slice(0, 3).toUpperCase();
    const initial = pfInitials[pname] || 10000;
    const history = pfHistory[pname] || [];
    const closedHistory = pfClosedHistory[pname] || [];
    const eqByDate = {};
    const closedByDate = {};

    if (history.length) {
      // Canonical path: snapshot equity per day.
      for (const h of history) {
        if (h && h.date && typeof h.equity === "number") {
          eqByDate[h.date] = Math.round(h.equity * 100) / 100;
        }
      }
    } else {
      // Fallback: reconstruct from trades_history (pre-DB or IB live).
      let eq = initial;
      for (const t of trades) {
        const grossPnl = n(t.pnl);
        const entryComm = n(t.entry_commission);
        const exitComm = n(t.exit_commission);
        eq += grossPnl - entryComm - exitComm;
        const d = (t.exit_time || "").slice(0, 10);
        if (d) eqByDate[d] = Math.round(eq * 100) / 100;
      }
    }
    // Closed-equity series: snapshot-backed only. When absent (IB live,
    // pre-cutover), leave empty — drill-down view will fall back to single
    // line.
    for (const h of closedHistory) {
      if (h && h.date && typeof h.equity === "number") {
        closedByDate[h.date] = Math.round(h.equity * 100) / 100;
      }
    }
    // Live equity as final point of the TOTAL series — always overrides
    // today from snapshots so the visible curve ends at the current
    // live value (not the last 5-min cycle's snapshot).
    const pdata = portfolios[pname] || {};
    const eqLive = pdata.equity ?? initial;
    eqByDate[today] = Math.round(eqLive * 100) / 100;
    // CLOSED series intentionally NOT overridden for today. Realized P&L
    // only changes when a trade closes, so the last snapshot's closed
    // value IS the live closed value (no recompute possible from open
    // positions). The visible gap (total_live − closed_snapshot)
    // therefore equals the live unrealized P&L by construction, even
    // though total uses fresh Yahoo prices and closed uses the snapshot
    // from the last save_state cycle.

    const dataArr = [];
    const closedArr = [];
    let lastEq = initial;
    let lastClosed = initial;
    const ptRadius = [];
    for (let i = 0; i < sortedDates.length; i++) {
      if (eqByDate[sortedDates[i]] !== undefined) lastEq = eqByDate[sortedDates[i]];
      if (closedByDate[sortedDates[i]] !== undefined) lastClosed = closedByDate[sortedDates[i]];
      dataArr.push(lastEq);
      closedArr.push(lastClosed);
      ptRadius.push(i === sortedDates.length - 1 ? 4 : 1);
    }
    totalSeriesByPf[pname] = dataArr;
    closedSeriesByPf[pname] = Object.keys(closedByDate).length ? closedArr : null;

    datasets.push({
      label: short, data: dataArr, borderColor: color,
      fill: false, tension: 0.3, pointRadius: ptRadius, borderWidth: 2,
      _pname: pname
    });
  }

  _eqFullData = {
    labels: sortedDates,
    datasets,
    closedSeriesByPf,
    totalSeriesByPf,
    pfInitials,
    pfShort: Object.fromEntries(Object.keys(pfTrades).map(p => [p, PORTFOLIO_SHORT[p] || p.slice(0, 3).toUpperCase()])),
    pfColors: Object.fromEntries(Object.keys(pfTrades).map(p => [p, PORTFOLIO_COLORS[p] || "#888"])),
  };

  // Build HTML structure
  container.innerHTML =
    '<div class="section-hdr"><h2>Equity Curves <span class="cnt">' + datasets.length + ' portfolios</span></h2></div>' +
    '<div class="cc">' +
      '<div class="filter-row" id="eq-pf-filter"></div>' +
      '<div class="filter-row" id="eq-filter"></div>' +
      '<div id="eq-detail-stats" class="eq-detail-stats"></div>' +
      '<div class="eq-chart"><canvas id="ch-equity" role="img" aria-label="Equity curve chart"></canvas></div>' +
    '</div>';

  // Portfolio drill-down chips
  const pfFilterRow = document.getElementById("eq-pf-filter");
  if (pfFilterRow) {
    const chipDefs = [["All", "all"]];
    for (const p of Object.keys(pfTrades)) chipDefs.push([_eqFullData.pfShort[p], p]);
    if (!chipDefs.some(([, v]) => v === _eqSelectedPortfolio)) _eqSelectedPortfolio = "all";
    for (const [label, value] of chipDefs) {
      const btn = el("span", {
        className: "filter-btn" + (value === _eqSelectedPortfolio ? " active" : ""),
        tabindex: "0",
        role: "button"
      }, label);
      btn.addEventListener("click", () => {
        _eqSelectedPortfolio = value;
        pfFilterRow.querySelectorAll(".filter-btn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        _buildEquityChart(_eqCurrentDays);
      });
      pfFilterRow.appendChild(btn);
    }
  }

  // Days filter buttons
  const filterRow = document.getElementById("eq-filter");
  if (filterRow) {
    for (const [label, days] of [["All", "all"], ["14d", 14], ["7d", 7], ["5d", 5], ["3d", 3]]) {
      const isActive = (days === _eqCurrentDays) || (label === "All" && _eqCurrentDays === "all");
      const btn = el("span", {
        className: "filter-btn" + (isActive ? " active" : ""),
        tabindex: "0",
        role: "button"
      }, label);
      btn.addEventListener("click", () => {
        _eqCurrentDays = days;
        filterRow.querySelectorAll(".filter-btn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        _buildEquityChart(days);
      });
      filterRow.appendChild(btn);
    }
  }

  _buildEquityChart(_eqCurrentDays);
}

function _buildEquityChart(days) {
  if (!_eqFullData) return;
  let labels = _eqFullData.labels;
  let datasets;
  let detailStatsHtml = "";

  if (_eqSelectedPortfolio && _eqSelectedPortfolio !== "all"
      && _eqFullData.totalSeriesByPf[_eqSelectedPortfolio]) {
    // ── Detail view: total + closed + shaded gap for one portfolio ──
    const pname = _eqSelectedPortfolio;
    const color = _eqFullData.pfColors[pname];
    const short = _eqFullData.pfShort[pname];
    const totalArr = _eqFullData.totalSeriesByPf[pname];
    const closedArr = _eqFullData.closedSeriesByPf[pname];
    const initial = _eqFullData.pfInitials[pname] || 10000;

    const totalDS = {
      label: short + " total", data: [...totalArr], borderColor: color,
      fill: false, tension: 0.3, pointRadius: 0, borderWidth: 2
    };
    datasets = [totalDS];
    if (closedArr) {
      // Closed dataset rendered first so it sits below total in legend.
      const closedDS = {
        label: short + " closed", data: [...closedArr], borderColor: color,
        fill: false, tension: 0.3, pointRadius: 0, borderWidth: 1.5,
        borderDash: [4, 4]
      };
      // Fill between closed and total: green when total > closed (open
      // winners), red when total < closed (open losers). Chart.js
      // fill.target = dataset index; fill is drawn from this dataset
      // toward the target.
      datasets = [
        closedDS,
        {
          ...totalDS,
          fill: {
            target: 0,
            above: "rgba(63, 185, 80, 0.10)",
            below: "rgba(248, 81, 73, 0.10)"
          }
        }
      ];
    }

    // Header stats: today's total, closed, floating gap.
    const totalNow = totalArr[totalArr.length - 1] ?? initial;
    const closedNow = closedArr ? closedArr[closedArr.length - 1] : totalNow;
    const floating = totalNow - closedNow;
    const fmt = v => "$" + Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 });
    const floatColor = floating >= 0 ? "#3fb950" : "#f85149";
    const floatSign = floating >= 0 ? "+" : "";
    detailStatsHtml =
      '<div class="eq-stat"><span class="eq-stat-lbl">Total</span> '
        + '<span class="eq-stat-val">' + fmt(totalNow) + '</span></div>'
      + '<div class="eq-stat"><span class="eq-stat-lbl">Closed</span> '
        + '<span class="eq-stat-val">' + fmt(closedNow) + '</span></div>'
      + '<div class="eq-stat"><span class="eq-stat-lbl">Floating</span> '
        + '<span class="eq-stat-val" style="color:' + floatColor + '">'
        + floatSign + fmt(floating) + '</span></div>';
  } else {
    datasets = _eqFullData.datasets;
  }

  if (days !== "all") {
    const numDays = parseInt(days);
    const sliceIdx = Math.max(0, labels.length - numDays);
    labels = labels.slice(sliceIdx);
    datasets = datasets.map(ds => ({
      ...ds,
      data: ds.data.slice(sliceIdx),
      pointRadius: Array.isArray(ds.pointRadius) ? ds.pointRadius.slice(sliceIdx) : ds.pointRadius
    }));
  }

  const statsEl = document.getElementById("eq-detail-stats");
  if (statsEl) statsEl.innerHTML = detailStatsHtml;

  const cv = document.getElementById("ch-equity");
  if (!cv) return;

  if (_equityChart) { _equityChart.destroy(); _equityChart = null; }

  Chart.defaults.color = "#8b949e";
  Chart.defaults.borderColor = "#30363d";

  _equityChart = new Chart(cv, {
    type: "line",
    data: { labels, datasets },
    options: {
      responsive: true, maintainAspectRatio: false,
      layout: { padding: { right: 72 } },
      plugins: { legend: { position: "top", labels: { boxWidth: 10, padding: 12, font: { size: 11 } } } },
      scales: {
        y: { grid: { color: "#21262d" }, ticks: { callback: v => "$" + v.toLocaleString() } },
        x: { grid: { display: false }, ticks: { maxTicksLimit: 12, font: { size: 9 } } }
      },
      interaction: { intersect: false, mode: "index" }
    },
    plugins: [{
      afterDraw(ch) {
        const ctx = ch.ctx, area = ch.chartArea, labs = [];
        ch.data.datasets.forEach((ds, i) => {
          const meta = ch.getDatasetMeta(i);
          if (meta.hidden) return;
          const pts = meta.data, last = pts[pts.length - 1];
          if (!last) return;
          const val = ds.data[ds.data.length - 1];
          labs.push({ y: last.y, color: ds.borderColor, text: ds.label + " $" + Number(val).toLocaleString(undefined, { maximumFractionDigits: 0 }) });
        });
        labs.sort((a, b) => a.y - b.y);
        for (let i = 1; i < labs.length; i++) {
          if (labs[i].y - labs[i - 1].y < 13) labs[i].y = labs[i - 1].y + 13;
        }
        labs.forEach(l => {
          ctx.save(); ctx.fillStyle = l.color; ctx.font = "bold 10px monospace";
          ctx.textBaseline = "middle"; ctx.textAlign = "left";
          ctx.fillText(l.text, area.right + 6, l.y); ctx.restore();
        });
      }
    }]
  });
}

// ── RENDER: Candlestick Charts ──────────────────────────────────────────────

const _lcCharts = new Map();
const _lcPfState = {};

function renderCandlesticks(data) {
  const container = document.getElementById("charts");
  if (!container) return;
  const positions = data.all_positions || [];
  const ohlcv = data.ohlcv || {};
  const symbolNames = data.symbol_names || {};
  const tzOffset = data.tz_offset || 0;

  if (!positions.length) { container.innerHTML = ""; return; }
  if (typeof LightweightCharts === "undefined") { container.innerHTML = ""; return; }

  // Clean up old charts
  for (const [, chart] of _lcCharts) { try { chart.remove(); } catch { /* ok */ } }
  _lcCharts.clear();

  // Group positions by symbol
  const symMap = {};
  for (const p of positions) {
    const sym = p.symbol || "";
    if (sym) (symMap[sym] = symMap[sym] || []).push(p);
  }

  let cards = "";
  const chartDataStore = {};

  for (const [sym, posList] of Object.entries(symMap)) {
    let candles = ohlcv[sym];
    if (!candles || !candles.length) continue;

    // FX ratio: convert native-currency OHLCV → USD
    const latestNative = candles[candles.length - 1].close;
    const firstCurrentUsd = n(posList[0].current_price);
    const fxNative = firstCurrentUsd > 0 ? latestNative / firstCurrentUsd : 1;
    if (fxNative !== 1 && fxNative > 0) {
      candles = candles.map(cd => ({
        time: cd.time, open: cd.open / fxNative, high: cd.high / fxNative,
        low: cd.low / fxNative, close: cd.close / fxNative
      }));
    }

    // Markers from all portfolios
    const markers = posList.map(p => {
      const pfName = p._pf || "";
      const pfShort = PORTFOLIO_SHORT[pfName] || pfName.slice(0, 3).toUpperCase();
      const pfColor = PORTFOLIO_COLORS[pfName] || "#888";
      let entryTs = 0;
      if (p.entry_time) {
        try {
          entryTs = Math.floor(new Date(p.entry_time).getTime() / 1000) + tzOffset;
          if (candles.length && entryTs > candles[candles.length - 1].time) entryTs = candles[candles.length - 1].time;
        } catch { /* ok */ }
      }
      return {
        pf: pfShort, color: pfColor, pnl: n(p.pnl), entry: n(p.entry_price),
        stop: n(p.stop_loss), target: n(p.target), trailing: n(p.trailing_stop),
        direction: n(p.direction, "long"), pnl_pct: n(p.pnl_pct), atr: n(p.atr),
        shares: n(p.shares), entry_ts: entryTs, entry_usd: n(p.entry_price)
      };
    });

    const chartId = "chart_" + sym.replace(/[-\.]/g, "_");
    chartDataStore[chartId] = { cd: candles, mk: markers };

    const first = posList[0];
    const region = classifySymbol(sym);
    const direction = first.direction || "long";
    const dirArrow = direction === "long" ? "&#9650;" : "&#9660;";
    const pnlPct = first.pnl_pct || 0;

    // Portfolio selector buttons
    let pfBtns = "";
    for (const m of markers) {
      const pnlSign = m.pnl >= 0 ? "pos" : "neg";
      const pnlStr = m.pnl >= 0 ? "+$" + m.pnl.toLocaleString(undefined, { maximumFractionDigits: 0 }) : "-$" + Math.abs(m.pnl).toLocaleString(undefined, { maximumFractionDigits: 0 });
      const dirLabel = m.direction === "long" ? "(L)" : "(S)";
      pfBtns += '<span class="pf-btn" data-pf="' + m.pf + '" data-chart="' + chartId + '" style="color:' + m.color + ';border-color:' + m.color + '">' +
        '<span>' + m.pf + ' ' + dirLabel + '</span><span class="pf-pnl ' + pnlSign + '">' + pnlStr + '</span></span>';
    }

    cards += '<div class="candle-card">' +
      '<h3><span><span class="sym">' + sanitize(symDisplay(sym, symbolNames)) + '</span> <span class="rgn-tag">' + region + '</span> ' +
        '<span style="color:var(--t3);font-size:.72rem;font-weight:400">15m</span> ' +
        '<span class="db ' + direction + '">' + dirArrow + '</span></span>' +
        '<span class="info ' + pnlCls(pnlPct) + '">' + fmtPct(pnlPct, true) + '</span></h3>' +
      '<div class="pf-selector">' + pfBtns + '</div>' +
      '<div style="position:relative"><div class="candle-chart" id="' + chartId + '"></div>' +
        '<div class="chart-tooltip" id="tt_' + chartId + '"></div></div></div>';
  }

  if (!cards) { container.innerHTML = ""; return; }

  const chartCount = Object.keys(chartDataStore).length;
  container.innerHTML =
    '<div class="section-hdr"><h2>Position Charts <span class="cnt">' + chartCount + ' symbols</span></h2></div>' +
    '<div class="candle-grid">' + cards + '</div>';

  // Build charts after DOM is ready
  requestAnimationFrame(() => _initCandleCharts(chartDataStore));
}

function _dimC(hex, alpha) {
  hex = hex.replace("#", "");
  if (hex.length === 3) hex = hex[0]+hex[0]+hex[1]+hex[1]+hex[2]+hex[2];
  return "rgba(" + parseInt(hex.slice(0,2),16) + "," + parseInt(hex.slice(2,4),16) + "," + parseInt(hex.slice(4,6),16) + "," + alpha + ")";
}

function _priceBucket(price, tag) {
  // Round to 0.5% bucket for dedup of near-identical prices
  return tag + "_" + (Math.round(price * 200) / 200).toFixed(2);
}

function _registerPrices(m, labeledPrices) {
  // Pre-register price buckets for visible portfolios (no lines created)
  if (m.entry > 0) labeledPrices.add(_priceBucket(m.entry, "E"));
  if (m.stop > 0) labeledPrices.add(_priceBucket(m.stop, "S"));
  if (m.target > 0) labeledPrices.add(_priceBucket(m.target, "T"));
  if (m.trailing > 0 && m.trailing !== m.stop) labeledPrices.add(_priceBucket(m.trailing, "R"));
}

function _addPriceLines(bg, m, labeledPrices) {
  // labeledPrices: Set of price keys already labeled — suppresses duplicate axis labels
  const lines = [];
  function _shouldLabel(price, tag) {
    if (!labeledPrices) return true;
    const bucket = _priceBucket(price, tag);
    if (labeledPrices.has(bucket)) return false;
    labeledPrices.add(bucket);
    return true;
  }
  if (m.entry > 0) {
    const show = _shouldLabel(m.entry, "E");
    lines.push(bg.createPriceLine({ price: m.entry, color: "rgba(88,166,255,0.70)", lineWidth: 2, lineStyle: 0, axisLabelVisible: show, title: show ? "Entry" : "", axisLabelColor: "#58a6ff", axisLabelTextColor: "#ffffff" }));
  }
  if (m.stop > 0) {
    const show = _shouldLabel(m.stop, "S");
    lines.push(bg.createPriceLine({ price: m.stop, color: "rgba(248,81,73,0.70)", lineWidth: 2, lineStyle: 2, axisLabelVisible: show, title: show ? "Stop" : "", axisLabelColor: "#f85149", axisLabelTextColor: "#ffffff" }));
  }
  if (m.target > 0) {
    const show = _shouldLabel(m.target, "T");
    lines.push(bg.createPriceLine({ price: m.target, color: "rgba(63,185,80,0.70)", lineWidth: 2, lineStyle: 2, axisLabelVisible: show, title: show ? "TP" : "", axisLabelColor: "#3fb950", axisLabelTextColor: "#ffffff" }));
  }
  if (m.trailing > 0 && m.trailing !== m.stop) {
    const show = _shouldLabel(m.trailing, "R");
    // Also hide if within 0.3% of entry (vertical overlap)
    const tooClose = m.entry > 0 && Math.abs(m.trailing - m.entry) / m.entry < 0.003;
    lines.push(bg.createPriceLine({ price: m.trailing, color: "rgba(210,153,34,0.60)", lineWidth: 1, lineStyle: 1, axisLabelVisible: show && !tooClose, title: (show && !tooClose) ? "Trail" : "", axisLabelColor: "#d29922", axisLabelTextColor: "#ffffff" }));
  }
  return lines;
}

function _buildArrows(allMarkers, pfState) {
  const ea = [];
  for (const m of allMarkers) {
    if (m.entry_ts > 0 && (!pfState || !pfState[m.pf] || pfState[m.pf].visible)) {
      ea.push({
        time: m.entry_ts,
        position: m.direction === "long" ? "belowBar" : "aboveBar",
        color: m.color,
        shape: m.direction === "long" ? "arrowUp" : "arrowDown",
        text: m.pf
      });
    }
  }
  ea.sort((a, b) => a.time - b.time);
  return ea;
}

function _initCandleCharts(chartDataStore) {
  for (const [chartId, data] of Object.entries(chartDataStore)) {
    const container = document.getElementById(chartId);
    if (!container) continue;
    const tt = document.getElementById("tt_" + chartId);
    const { cd: candles, mk: allMarkers } = data;

    try {
      const chart = LightweightCharts.createChart(container, {
        autoSize: true, height: 300,
        layout: { background: { color: "#161b22" }, textColor: "#8b949e" },
        grid: { vertLines: { color: "#21262d" }, horzLines: { color: "#21262d" } },
        crosshair: { mode: 0 },
        timeScale: { timeVisible: true, secondsVisible: false, rightOffset: 20 },
        rightPriceScale: { autoScale: true, scaleMargins: { top: 0.10, bottom: 0.10 }, minimumWidth: 80 }
      });

      // Invisible line series for price lines (so Y-axis auto-fits to candles)
      const bg = chart.addLineSeries({ color: "transparent", lineWidth: 0, crosshairMarkerVisible: false, lastValueVisible: false, priceLineVisible: false });
      if (candles.length > 1) bg.setData([{ time: candles[0].time, value: candles[0].close }, { time: candles[candles.length - 1].time, value: candles[candles.length - 1].close }]);

      const cs = chart.addCandlestickSeries({ upColor: "#3fb950", downColor: "#f85149", borderUpColor: "#3fb950", borderDownColor: "#f85149", wickUpColor: "#3fb950", wickDownColor: "#f85149" });
      cs.setData(candles);

      const pfState = {};
      const labeledPrices = new Set();
      for (const m of allMarkers) {
        pfState[m.pf] = { visible: true, lines: _addPriceLines(bg, m, labeledPrices), data: m };
      }

      // Entry arrows
      const ea = _buildArrows(allMarkers, pfState);
      if (ea.length > 0) cs.setMarkers(ea);

      _lcPfState[chartId] = { pfState, bg, cs, allMarkers, c: container };
      _lcCharts.set(chartId, chart);

      // Restore hidden pills
      try {
        const all = JSON.parse(localStorage.getItem("df_chart_pf") || "{}");
        const hidden = all[chartId] || [];
        for (const pf of hidden) {
          const s = pfState[pf];
          if (s && s.visible) {
            s.lines.forEach(l => bg.removePriceLine(l));
            s.lines = [];
            s.visible = false;
            const btn = container.closest(".candle-card")?.querySelector('.pf-btn[data-pf="' + pf + '"]');
            if (btn) btn.classList.add("off");
          }
        }
        const ea2 = _buildArrows(allMarkers, pfState);
        cs.setMarkers(ea2);
      } catch { /* ok */ }

      // Crosshair tooltip
      chart.subscribeCrosshairMove(param => {
        if (!param.point) { if (tt) tt.style.display = "none"; return; }
        const sd = param.seriesData.get(cs);
        if (!sd) { if (tt) tt.style.display = "none"; return; }
        const cp = sd.close || sd.value || 0;
        const thr = cp * 0.004;
        let found = null, ltype = "";
        for (const m of allMarkers) {
          if (pfState[m.pf] && !pfState[m.pf].visible) continue;
          if (m.entry > 0 && Math.abs(cp - m.entry) < thr) { found = m; ltype = "Entry"; break; }
          if (m.stop > 0 && Math.abs(cp - m.stop) < thr) { found = m; ltype = "Stop Loss"; break; }
          if (m.target > 0 && Math.abs(cp - m.target) < thr) { found = m; ltype = "Target"; break; }
          if (m.trailing > 0 && Math.abs(cp - m.trailing) < thr) { found = m; ltype = "Trail"; break; }
        }
        if (found && tt) {
          const dp = found.entry < 1 ? 4 : 2;
          const dist = found.entry > 0 ? (((found[ltype === "Entry" ? "entry" : ltype === "Stop Loss" ? "stop" : ltype === "Target" ? "target" : "trailing"] - found.entry) / found.entry) * 100).toFixed(2) : "?";
          const atrD = found.atr > 0 ? (Math.abs((found[ltype === "Entry" ? "entry" : ltype === "Stop Loss" ? "stop" : ltype === "Target" ? "target" : "trailing"] - found.entry) / found.atr)).toFixed(1) + "x" : "-";
          tt.innerHTML =
            '<div class="tt-pf" style="color:' + found.color + '">' + found.pf + ' ' + found.direction.toUpperCase() + '</div>' +
            '<div class="tt-row"><span>' + ltype + '</span><span class="tt-val">$' + found.entry_usd.toFixed(dp) + '</span></div>' +
            '<div class="tt-row"><span>From Entry</span><span class="tt-val">' + dist + '%</span></div>' +
            '<div class="tt-row"><span>ATR dist</span><span class="tt-val">' + atrD + '</span></div>';
          tt.style.display = "block";
          tt.style.left = Math.min(param.point.x + 12, container.offsetWidth - 160) + "px";
          tt.style.top = (param.point.y + 12) + "px";
        } else if (tt) { tt.style.display = "none"; }
      });

      chart.timeScale().fitContent();
    } catch (ex) {
      container.innerHTML = '<p style="color:var(--red);font-size:.75rem;padding:10px">Chart error: ' + sanitize(ex.message) + '</p>';
    }
  }

  // Bind toggle buttons
  document.querySelectorAll(".pf-btn[data-chart]").forEach(btn => {
    btn.addEventListener("click", () => {
      const chartId = btn.dataset.chart;
      const pf = btn.dataset.pf;
      const state = _lcPfState[chartId];
      if (!state) return;
      const { pfState, bg, cs, allMarkers } = state;
      const s = pfState[pf];
      if (!s) return;
      if (s.visible) {
        s.lines.forEach(l => bg.removePriceLine(l));
        s.lines = [];
        s.visible = false;
        btn.classList.add("off");
      } else {
        // Rebuild dedup set from currently visible portfolios
        const lp = new Set();
        for (const k in pfState) { if (pfState[k].visible && k !== pf) _registerPrices(pfState[k].data, lp); }
        s.lines = _addPriceLines(bg, s.data, lp);
        s.visible = true;
        btn.classList.remove("off");
      }
      // Persist
      const hidden = [];
      for (const k in pfState) { if (!pfState[k].visible) hidden.push(k); }
      try {
        const all = JSON.parse(localStorage.getItem("df_chart_pf") || "{}");
        all[chartId] = hidden;
        localStorage.setItem("df_chart_pf", JSON.stringify(all));
      } catch { /* ok */ }
      cs.setMarkers(_buildArrows(allMarkers, pfState));
    });
  });
}

// ── RENDER: Positions Table ─────────────────────────────────────────────────

let _posTable = null;

function renderPositionsTable(data) {
  const section = document.getElementById("positions");
  if (!section) return;
  const positions = data.all_positions || [];
  const symbolNames = data.symbol_names || {};

  section.innerHTML =
    '<div class="section-hdr"><h2>Open Positions <span class="cnt">' + positions.length + '</span></h2></div>' +
    '<div id="pos-table-container"></div>';

  if (!positions.length) {
    document.getElementById("pos-table-container").innerHTML =
      '<div class="tw"><p class="empty-state">No open positions</p></div>';
    return;
  }

  const columns = [
    { key: "_pf_short", label: "Portfolio", filterKey: "_pf_short", render: r => '<span class="ptag" style="background:rgba(' + hexRgb(PORTFOLIO_COLORS[r._pf] || "#888") + ',.12);color:' + (PORTFOLIO_COLORS[r._pf] || "#888") + '">' + sanitize(r._pf_short || "") + '</span>' },
    { key: "symbol", label: "Symbol", render: r => '<strong>' + sanitize(r.symbol) + '</strong> <span class="rgn-tag">' + classifySymbol(r.symbol) + '</span>' },
    { key: "direction", label: "Dir", render: r => { const d = r.direction || "long"; return '<span class="db ' + d + '">' + (d === "long" ? "&#9650;" : "&#9660;") + ' ' + d.toUpperCase() + '</span>'; } },
    { key: "entry_time", label: "Entry Date", render: r => '<span class="muted">' + fmtTime(r.entry_time) + '</span>' },
    { key: "entry_price", label: "Entry", filterable: false, render: r => fmtPrice(n(r.entry_price)) },
    { key: "current_price", label: "Current", filterable: false, render: r => '<strong>' + fmtPrice(n(r.current_price, n(r.entry_price))) + '</strong>' },
    { key: "pnl", label: "P&L", filterable: false, summable: true, render: r => '<strong class="' + pnlCls(n(r.pnl)) + '">' + fmtMoney(n(r.pnl), true) + '</strong>' },
    { key: "pnl_pct", label: "P&L%", filterable: false, render: r => '<span class="' + pnlCls(n(r.pnl_pct)) + '">' + fmtPct(n(r.pnl_pct), true) + '</span>' },
    { key: "shares", label: "Shares", filterable: false, render: r => fmtShares(n(r.shares)) + (r.partial_exit_done ? ' <span class="part-tag">PARTIAL</span>' : "") },
    { key: "_notional", label: "Notional", filterable: false, sortKey: "_notional", render: r => { const v = Math.abs(n(r.shares) * n(r.current_price, n(r.entry_price)) * n(r.multiplier, 1)); return fmtMoney(v); } },
    { key: "_progress", label: "Prog", sortable: false, filterable: false, render: r => { const prog = posProgress(r); const pc2 = n(r.pnl) >= 0 ? "var(--green)" : "var(--red)"; return '<div class="prog"><div class="prog-fill" style="width:' + prog.toFixed(0) + '%;background:' + pc2 + '"></div></div>'; } },
    { key: "stop_loss", label: "Stop", filterable: false, render: r => n(r.stop_loss) > 0 ? fmtPrice(n(r.stop_loss)) : "&mdash;" },
    { key: "trailing_stop", label: "Trail", filterable: false, render: r => n(r.trailing_stop) > 0 ? fmtPrice(n(r.trailing_stop)) : "&mdash;" },
    { key: "target", label: "Target", filterable: false, render: r => n(r.target) > 0 ? fmtPrice(n(r.target)) : "&mdash;" },
    { key: "at_breakeven", label: "BE", render: r => r.at_breakeven ? '<span class="be-tag">BE</span>' : "" },
    { key: "signal_quality", label: "Quality", render: r => { const q = r.signal_quality || ""; const qc = QUALITY_COLORS[q] || "#888"; return '<span class="qb" style="background:rgba(' + hexRgb(qc) + ',.12);color:' + qc + '">' + sanitize(q) + '</span>'; } },
    { key: "signal_score", label: "Score", filterable: false, render: r => Math.abs(n(r.signal_score)).toFixed(0) },
    { key: "_rr", label: "R:R", filterable: false, render: r => {
      const q = r.signal_quality, entry = n(r.entry_price), sl = n(r.stop_loss), tgt = n(r.target), d = r.direction || "long";
      if (q === "IMPORTED" || tgt === 0) return "&mdash;";
      if (d === "long" && entry > sl && sl > 0) return ((tgt - entry) / (entry - sl)).toFixed(2);
      if (d === "short" && sl > entry && entry > 0) return ((entry - tgt) / (sl - entry)).toFixed(2);
      return "&mdash;";
    }},
    { key: "mae", label: "MAE$", filterable: false, render: r => {
      const mae = n(r.mae);
      if (!mae) return "&mdash;";
      const val = Math.abs(mae / 100 * n(r.entry_price) * n(r.shares) * n(r.multiplier, 1));
      return '<span class="' + (mae < 0 ? "negative" : "muted") + '">' + fmtMoney(val) + ' (' + Math.abs(mae).toFixed(1) + '%)</span>';
    }},
    { key: "mfe", label: "MFE$", filterable: false, render: r => {
      const mfe = n(r.mfe);
      if (!mfe) return "&mdash;";
      const val = Math.abs(mfe / 100 * n(r.entry_price) * n(r.shares) * n(r.multiplier, 1));
      return '<span class="positive">' + fmtMoney(val) + ' (' + Math.abs(mfe).toFixed(1) + '%)</span>';
    }},
    { key: "_duration", label: "Duration", filterable: false, render: r => fmtDuration(r.entry_time) }
  ];

  // Enrich data with computed fields for sorting
  const enriched = positions.map(p => ({
    ...p,
    _pf_short: PORTFOLIO_SHORT[p._pf] || (p._pf || "").slice(0, 3).toUpperCase(),
    _notional: Math.abs(n(p.shares) * n(p.current_price, n(p.entry_price)) * n(p.multiplier, 1)),
    _progress: posProgress(p),
    _rr: 0,
    _duration: fmtDuration(p.entry_time)
  }));

  _posTable = new PaginatedTable("pos-table-container", columns, { tableId: "pos-tbl", storageKey: "df_pos", pageSize: 100 });
  _posTable.setData(enriched);
}

// ── RENDER: Trades Table ────────────────────────────────────────────────────

let _tradeTable = null;

function renderTradesTable(data) {
  const section = document.getElementById("trades");
  if (!section) return;
  const trades = data.all_trades || [];

  section.innerHTML =
    '<div class="section-hdr"><h2>Trade History <span class="cnt">' + trades.length + '</span></h2></div>' +
    '<div id="trade-table-container"></div>';

  if (!trades.length) {
    document.getElementById("trade-table-container").innerHTML =
      '<div class="tw"><p class="empty-state">No closed trades yet</p></div>';
    return;
  }

  const columns = [
    { key: "_pf_short", label: "Portfolio", filterKey: "_pf_short", render: r => '<span class="ptag" style="background:rgba(' + hexRgb(PORTFOLIO_COLORS[r._pf] || "#888") + ',.12);color:' + (PORTFOLIO_COLORS[r._pf] || "#888") + '">' + sanitize(r._pf_short || "") + '</span>' },
    { key: "symbol", label: "Symbol", render: r => '<strong>' + sanitize(r.symbol || "") + '</strong> <span class="rgn-tag">' + classifySymbol(r.symbol || "") + '</span>' + (r.is_partial ? ' <span class="part-tag">PARTIAL</span>' : "") },
    { key: "direction", label: "Dir", render: r => { const d = r.direction || "long"; return '<span class="db ' + d + '">' + (d === "long" ? "&#9650;" : "&#9660;") + ' ' + d.toUpperCase() + '</span>'; } },
    { key: "entry_price", label: "Entry", filterable: false, render: r => fmtPrice(n(r.entry_price)) },
    { key: "exit_price", label: "Exit", filterable: false, render: r => fmtPrice(n(r.exit_price)) },
    { key: "pnl", label: "Net P&L", filterable: false, summable: true, render: r => '<strong class="' + pnlCls(n(r.pnl)) + '">' + fmtMoney(n(r.pnl), true) + '</strong>' },
    { key: "pnl_pct", label: "P&L%", filterable: false, render: r => '<span class="' + pnlCls(n(r.pnl_pct)) + '">' + fmtPct(n(r.pnl_pct), true) + '</span>' },
    { key: "_gross", label: "Gross", filterable: false, summable: true, render: r => { const g = n(r.pnl) + n(r.entry_commission) + n(r.exit_commission); return fmtMoney(g, true); } },
    { key: "_exit_reason", label: "Reason", render: r => {
      const rsn = r.exit_reason || "";
      const rc = exitReasonColor(rsn);
      const rd = cleanExitReason(rsn).replace(/_/g, " ").replace(/\b\w/g, l => l.toUpperCase());
      return '<span class="exit-tag" style="background:rgba(' + hexRgb(rc) + ',.12);color:' + rc + '">' + sanitize(rd) + '</span>';
    }},
    { key: "entry_time", label: "Entry Date", filterable: false, render: r => fmtTime(r.entry_time) },
    { key: "exit_time", label: "Exit Date", filterable: false, render: r => fmtTime(r.exit_time) },
    { key: "_duration", label: "Duration", filterable: false, render: r => fmtDuration(r.entry_time, r.exit_time) },
    { key: "shares", label: "Shares", filterable: false, render: r => fmtShares(n(r.shares)) },
    { key: "signal_quality", label: "Quality", render: r => { const q = r.signal_quality || ""; const qc = QUALITY_COLORS[q] || "#888"; return '<span class="qb" style="background:rgba(' + hexRgb(qc) + ',.12);color:' + qc + '">' + sanitize(q) + '</span>'; } },
    { key: "signal_score", label: "Score", filterable: false, render: r => Math.abs(n(r.signal_score)).toFixed(0) },
    { key: "mae", label: "MAE$", filterable: false, render: r => {
      const mae = n(r.mae); if (!mae) return "&mdash;";
      const val = Math.abs(mae / 100 * n(r.entry_price) * n(r.shares) * n(r.multiplier, 1));
      return '<span class="' + (mae < 0 ? "negative" : "muted") + '">' + fmtMoney(val) + ' (' + Math.abs(mae).toFixed(1) + '%)</span>';
    }},
    { key: "mfe", label: "MFE$", filterable: false, render: r => {
      const mfe = n(r.mfe); if (!mfe) return "&mdash;";
      const val = Math.abs(mfe / 100 * n(r.entry_price) * n(r.shares) * n(r.multiplier, 1));
      return '<span class="positive">' + fmtMoney(val) + ' (' + Math.abs(mfe).toFixed(1) + '%)</span>';
    }},
    { key: "_comms", label: "Comms", filterable: false, render: r => '<span class="muted">' + fmtMoney(n(r.entry_commission) + n(r.exit_commission)) + '</span>' }
  ];

  const enriched = trades.map(t => ({
    ...t,
    _pf_short: PORTFOLIO_SHORT[t._pf] || (t._pf || "").slice(0, 3).toUpperCase(),
    _gross: n(t.pnl) + n(t.entry_commission) + n(t.exit_commission),
    _exit_reason: cleanExitReason(t.exit_reason || ""),
    _duration: fmtDuration(t.entry_time, t.exit_time),
    _comms: n(t.entry_commission) + n(t.exit_commission)
  }));

  _tradeTable = new PaginatedTable("trade-table-container", columns, { tableId: "trd-tbl", storageKey: "df_trd", pageSize: 50 });
  _tradeTable.setData(enriched);
}

// ── RENDER: Signals Table ───────────────────────────────────────────────────

let _sigTable = null;

function renderSignalsTable(data) {
  const section = document.getElementById("signals");
  if (!section) return;
  const signalData = data.signals || {};
  const sigs = signalData.signals || [];
  const ts = signalData.timestamp || "";
  const scanned = signalData.total_scanned || 0;
  const openSyms = new Set((data.all_positions || []).map(p => p.symbol));

  section.innerHTML =
    '<div class="section-hdr"><h2>Signal Scanner <span class="cnt">' + sigs.length + ' / ' + scanned + '</span>' +
    '<span style="color:var(--t3);font-size:.78rem;margin-left:auto">' + fmtTime(ts) + '</span></h2></div>' +
    '<div id="sig-table-container"></div>';

  if (!sigs.length) {
    const now = new Date();
    const day = now.getUTCDay();
    const hour = now.getUTCHours();
    const isClosed = (day === 0 && hour < 22) || day === 6 || (day === 5 && hour >= 22);
    const reason = scanned === 0
      ? "Scanner not running or no symbols configured"
      : isClosed
        ? "Markets closed (forex/futures resume Sunday 22:00 UTC)"
        : "0 of " + scanned + " symbols passed quality filters";
    document.getElementById("sig-table-container").innerHTML =
      '<div class="tw"><p class="empty-state">' + reason + '</p></div>';
    return;
  }

  // Sort: held signals first
  const ordered = [
    ...sigs.filter(s => openSyms.has(s.symbol)),
    ...sigs.filter(s => !openSyms.has(s.symbol))
  ];

  const columns = [
    { key: "symbol", label: "Symbol", render: r => {
      const held = openSyms.has(r.symbol);
      return '<strong>' + sanitize(r.symbol) + '</strong> <span class="rgn-tag">' + classifySymbol(r.symbol) + '</span>' + (held ? ' <span class="be-tag">OPEN</span>' : "");
    }},
    { key: "direction", label: "Dir", render: r => {
      const d = r.direction || "NEUTRAL";
      const ds = d.replace("STRONG_", "S.");
      const dc = d.includes("LONG") ? "long" : d.includes("SHORT") ? "short" : "neutral";
      return '<span class="db ' + dc + '">' + sanitize(ds) + '</span>';
    }},
    { key: "entry_quality", label: "Quality", render: r => { const q = r.entry_quality || ""; const qc = QUALITY_COLORS[q] || "#888"; return '<span class="qb" style="background:rgba(' + hexRgb(qc) + ',.12);color:' + qc + '">' + sanitize(q) + '</span>'; } },
    { key: "score", label: "Score", filterable: false, render: r => '<span class="' + pnlCls(n(r.score)) + '">' + Math.abs(n(r.score)).toFixed(0) + '</span>' },
    { key: "risk_reward", label: "R:R", filterable: false, render: r => n(r.risk_reward).toFixed(2) },
    { key: "entry_price", label: "Entry", filterable: false, render: r => fmtPrice(n(r.entry_price)) },
    { key: "efficiency_ratio", label: "ER", filterable: false, render: r => n(r.efficiency_ratio).toFixed(3) },
    { key: "volume_mult", label: "Vol", filterable: false, render: r => r.volume_mult != null ? n(r.volume_mult).toFixed(1) + "x" : "-" },
    { key: "regime_ok", label: "Regime", filterKey: "_regime_str", render: r => r.regime_ok ? '<span class="positive">Yes</span>' : '<span class="negative">No</span>' },
    { key: "sector_regime_ok", label: "Sector", render: r => r.sector_regime_ok ? '<span class="positive">Yes</span>' : '<span class="negative">No</span>' },
    { key: "_momentum", label: "Mom", filterable: false, render: r => {
      const mok = r.momentum_ok, mbc = n(r.momentum_bars_count);
      if (mok && mbc > 0) return '<span class="positive">&#9650;' + mbc + '</span>';
      if (mbc > 0) return '<span class="muted">' + mbc + '</span>';
      return '<span class="negative">-</span>';
    }},
    { key: "portfolio_flags", label: "C H S K M", sortable: false, filterable: false, render: r => {
      const fl = (r.portfolio_flags || "-----").slice(0, 5);
      let h = "";
      for (const ch of fl) {
        const cls = "chskm".includes(ch) ? "h" : ch === "." ? "p" : "b";
        h += '<span class="fl ' + cls + '">' + ch + '</span>';
      }
      return h;
    }}
  ];

  const enriched = ordered.map(s => ({
    ...s,
    _regime_str: s.regime_ok ? "Yes" : "No",
    _momentum: ""
  }));

  _sigTable = new PaginatedTable("sig-table-container", columns, { tableId: "sig-tbl", storageKey: "df_sig", pageSize: 100 });
  _sigTable.setData(enriched);
}

// ── RENDER: Risk Section ────────────────────────────────────────────────────

function renderRiskSection(data) {
  const container = document.getElementById("risk");
  if (!container) return;
  const portfolios = data.portfolios || {};

  let cards = "";
  for (const pn of PORTFOLIO_ORDER) {
    const pdata = portfolios[pn];
    if (!pdata || typeof pdata !== "object") continue;
    const c = PORTFOLIO_COLORS[pn] || "#888";
    const short = PORTFOLIO_SHORT[pn] || pn.slice(0, 3).toUpperCase();
    const eq = pdata.equity || 10000;
    const pos = pdata.position_details || [];
    const heat = calcHeat(pos, eq);
    const dd = pdata.max_drawdown || 0;
    const dse = pdata.day_start_equity || 10000;
    const daily = eq - dse;
    const dailyP = dse ? (daily / dse) * 100 : 0;
    const cl = pdata.consecutive_losses || 0;
    const cool = pdata.cooling_until;
    const pk = pdata.peak_equity || eq;
    const fp = pk ? ((eq - pk) / pk) * 100 : 0;
    const hc = heat < 4 ? "var(--green)" : heat < 6 ? "var(--orange)" : "var(--red)";
    const hp = Math.min(100, heat / 10 * 100);
    const nm = pdata.name || pn.charAt(0).toUpperCase() + pn.slice(1);

    cards += '<div class="risk-card"><h3 class="pf-' + pn + '">' + short + ' \u2014 ' + sanitize(nm) + '</h3>' +
      '<div class="rm"><span class="l">Portfolio Heat</span><span class="v" style="color:' + hc + '">' + heat.toFixed(1) + '%</span></div>' +
      '<div class="hb"><div class="hb-fill" style="width:' + hp.toFixed(0) + '%;background:' + hc + '"></div></div>' +
      '<div class="rm"><span class="l">Max Drawdown</span><span class="v negative">' + dd.toFixed(2) + '%</span></div>' +
      '<div class="rm"><span class="l">From Peak</span><span class="v ' + pnlCls(fp) + '">' + fmtPct(fp, true) + '</span></div>' +
      '<div class="rm"><span class="l">Daily P&amp;L</span><span class="v ' + pnlCls(daily) + '">' + fmtMoney(daily, true) + ' (' + fmtPct(dailyP, true) + ')</span></div>' +
      '<div class="rm"><span class="l">Consec. Losses</span><span class="v">' + cl + '</span></div>' +
      '<div class="rm"><span class="l">Cooling</span><span class="v ' + (cool ? "negative" : "positive") + '">' + (cool ? "Active" : "Off") + '</span></div></div>';
  }

  container.innerHTML =
    '<div class="section-hdr"><h2>Risk Dashboard</h2></div>' +
    '<div class="risk-grid">' + cards + '</div>';
}

// ── RENDER: Heatmap ─────────────────────────────────────────────────────────

let _hmPfDaily = null;

function renderHeatmap(data) {
  const container = document.getElementById("heatmap");
  if (!container) return;
  const trades = data.all_trades || [];

  // Build per-portfolio daily P&L — pre-populate ALL portfolios so none are missing
  const pfDaily = {};
  const pfSet = new Set();
  for (const pn of PORTFOLIO_ORDER) {
    const short = PORTFOLIO_SHORT[pn];
    if (short && data.portfolios && data.portfolios[pn]) { pfSet.add(short); pfDaily[short] = {}; }
  }
  for (const t of trades) {
    const xt = t.exit_time;
    if (!xt) continue;
    const pf = PORTFOLIO_SHORT[t._pf] || (t._pf || "").slice(0, 3).toUpperCase();
    pfSet.add(pf);
    try {
      const d = new Date(xt).toISOString().slice(0, 10);
      if (!pfDaily[pf]) pfDaily[pf] = {};
      pfDaily[pf][d] = (pfDaily[pf][d] || 0) + n(t.pnl);
    } catch { /* skip */ }
  }

  if (!Object.keys(pfDaily).length) { container.innerHTML = ""; return; }

  _hmPfDaily = pfDaily;

  // Build portfolio filter buttons
  let pfBtns = '<span class="filter-btn active" data-hmpf="ALL">ALL</span>';
  for (const pf of [...pfSet].sort()) {
    let color = "var(--t2)";
    for (const [pn, short] of Object.entries(PORTFOLIO_SHORT)) {
      if (short === pf) { color = PORTFOLIO_COLORS[pn] || "#888"; break; }
    }
    pfBtns += '<span class="filter-btn" style="color:' + color + ';border-color:' + color + '" data-hmpf="' + pf + '">' + pf + '</span>';
  }

  container.innerHTML =
    '<div class="section-hdr"><h2>Daily P&amp;L Heatmap</h2></div>' +
    '<div class="filter-row" id="hm-filter-row">' + pfBtns + '</div>' +
    '<div class="cc"><div id="hm-container"></div></div>';

  // Bind filter buttons
  document.getElementById("hm-filter-row")?.querySelectorAll(".filter-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      document.getElementById("hm-filter-row").querySelectorAll(".filter-btn").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      const pf = btn.dataset.hmpf;
      _renderHeatmapGrid(pf);
      try { localStorage.setItem("df_hm_pf", pf); } catch { /* ok */ }
    });
  });

  // Restore saved filter
  let hmPf = "ALL";
  try { hmPf = localStorage.getItem("df_hm_pf") || "ALL"; } catch { /* ok */ }
  if (hmPf !== "ALL") {
    document.getElementById("hm-filter-row")?.querySelectorAll(".filter-btn").forEach(b => {
      b.classList.remove("active");
      if (b.dataset.hmpf === hmPf) b.classList.add("active");
    });
  }
  _renderHeatmapGrid(hmPf);
}

function _renderHeatmapGrid(pfFilter) {
  const container = document.getElementById("hm-container");
  if (!container || !_hmPfDaily) return;

  // Aggregate
  const daily = {};
  for (const pf in _hmPfDaily) {
    if (pfFilter !== "ALL" && pf !== pfFilter) continue;
    for (const d in _hmPfDaily[pf]) daily[d] = (daily[d] || 0) + _hmPfDaily[pf][d];
  }

  if (!Object.keys(daily).length) {
    container.innerHTML = '<p style="text-align:center;color:#6e7681;padding:40px">No trades for this portfolio</p>';
    return;
  }

  const today = new Date();
  const start = new Date(today);
  start.setDate(start.getDate() - 90);
  const dow = start.getDay();
  start.setDate(start.getDate() - (dow === 0 ? 6 : dow - 1));

  let maxAbs = 0;
  for (const k in daily) { const a = Math.abs(daily[k]); if (a > maxAbs) maxAbs = a; }
  if (!maxAbs) maxAbs = 1;

  function cellColor(pnl) {
    if (pnl === 0) return "var(--bg2)";
    const intensity = Math.min(Math.abs(pnl) / maxAbs, 1);
    const alpha = (0.15 + 0.85 * intensity).toFixed(2);
    return pnl > 0 ? "rgba(63,185,80," + alpha + ")" : "rgba(248,81,73," + alpha + ")";
  }

  function fmtDate(d) {
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  function fmtM(v) { return (v >= 0 ? "+" : "-") + "$" + Math.abs(v).toFixed(0); }

  let cols = "", monthLabels = {}, colIdx = 0;
  const cur = new Date(start);
  while (cur <= today) {
    let cells = "";
    for (let i = 0; i < 7; i++) {
      const d2 = new Date(cur); d2.setDate(d2.getDate() + i);
      const ds = fmtDate(d2);
      const pnl = daily[ds] || 0;
      const bg = cellColor(pnl);
      const title = pnl !== 0 ? ds + ": " + fmtM(pnl) : ds;
      cells += '<div class="hm-cell" style="background:' + bg + '" title="' + title + '"></div>';
    }
    cols += '<div class="hm-col">' + cells + '</div>';
    if (cur.getDate() <= 7) {
      const mn = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
      monthLabels[colIdx] = mn[cur.getMonth()];
    }
    colIdx++;
    cur.setDate(cur.getDate() + 7);
  }

  const dayL = '<div class="hm-labels"><span>Mon</span><span></span><span>Wed</span><span></span><span>Fri</span><span></span><span></span></div>';
  let monthH = '<div class="hm-months">';
  for (let j = 0; j < colIdx; j++) monthH += monthLabels[j] ? "<span>" + monthLabels[j] + "</span>" : "<span></span>";
  monthH += "</div>";

  // Stats
  let posDays = 0, negDays = 0, best = 0, worst = 0, bestD = "", worstD = "", total = 0;
  for (const dk in daily) {
    const v = daily[dk]; total++;
    if (v > 0) posDays++;
    if (v < 0) negDays++;
    if (v > best) { best = v; bestD = dk; }
    if (v < worst) { worst = v; worstD = dk; }
  }

  // Numeric legend scale
  const legendMax = Math.ceil(maxAbs);
  container.innerHTML = monthH + '<div class="hm-wrap">' + dayL + cols + '</div>' +
    '<div class="hm-legend">' +
      '<span>-$' + legendMax + '</span>' +
      '<div class="hm-cell" style="background:rgba(248,81,73,.8)"></div>' +
      '<div class="hm-cell" style="background:rgba(248,81,73,.4)"></div>' +
      '<div class="hm-cell" style="background:var(--bg2)"></div>' +
      '<div class="hm-cell" style="background:rgba(63,185,80,.4)"></div>' +
      '<div class="hm-cell" style="background:rgba(63,185,80,.8)"></div>' +
      '<span>+$' + legendMax + '</span>' +
    '</div>' +
    '<div class="hm-stats"><span class="cnt">' + total + ' days</span> ' +
      '<span class="positive">' + posDays + ' green</span> ' +
      '<span class="negative">' + negDays + ' red</span> ' +
      '<span class="positive">Best: ' + fmtM(best) + ' (' + bestD + ')</span> ' +
      '<span class="negative">Worst: ' + fmtM(worst) + ' (' + worstD + ')</span></div>';
}

// ── RENDER: Analytics ───────────────────────────────────────────────────────

let _exitChart = null;
let _heatBarChart = null;
let _exitTrades = []; // cached trades for exit reason filter

function _renderExitChart(filter) {
  let filtered = _exitTrades;
  if (filter === "WIN") filtered = _exitTrades.filter(t => n(t.pnl) > 0);
  else if (filter === "LOSE") filtered = _exitTrades.filter(t => n(t.pnl) <= 0);

  const ec = {};
  for (const t of filtered) {
    const r = t.exit_reason || "UNKNOWN";
    ec[r] = (ec[r] || 0) + 1;
  }
  const ordered = [];
  const seen = new Set();
  for (const key of EXIT_ORDER) {
    for (const rsn in ec) {
      if (seen.has(rsn)) continue;
      const base = cleanExitReason(rsn).split("(")[0].trim();
      if (base === key) { ordered.push([rsn, ec[rsn]]); seen.add(rsn); }
    }
  }
  for (const rsn in ec) { if (!seen.has(rsn)) ordered.push([rsn, ec[rsn]]); }

  const rawLabels = ordered.map(([r]) => cleanExitReason(r).replace(/_/g, " ").replace(/\b\w/g, l => l.toUpperCase()));
  const rawValues = ordered.map(([, v]) => v);
  const rawColors = ordered.map(([r]) => exitReasonColor(r));

  const totalExits = rawValues.reduce((a, b) => a + b, 0);
  const threshold = totalExits * 0.03;
  const exitLabels = [], exitValues = [], exitColors = [];
  let otherCount = 0;
  for (let i = 0; i < rawValues.length; i++) {
    if (rawValues[i] >= threshold) {
      exitLabels.push(rawLabels[i]);
      exitValues.push(rawValues[i]);
      exitColors.push(rawColors[i]);
    } else {
      otherCount += rawValues[i];
    }
  }
  if (otherCount > 0) {
    exitLabels.push("Other");
    exitValues.push(otherCount);
    exitColors.push("#6e7681");
  }

  if (_exitChart) { _exitChart.destroy(); _exitChart = null; }
  const exitCv = document.getElementById("ch-exit");
  if (!exitCv) return;
  if (exitLabels.length > 0) {
    _exitChart = new Chart(exitCv, {
      type: "doughnut",
      data: { labels: exitLabels, datasets: [{ data: exitValues, backgroundColor: exitColors, borderWidth: 0, hoverOffset: 8 }] },
      options: { responsive: true, maintainAspectRatio: false, cutout: "60%", plugins: { legend: { position: "right", labels: { boxWidth: 10, padding: 10, font: { size: 10 } } } } }
    });
  } else {
    exitCv.parentElement.innerHTML = '<div class="ch"><canvas id="ch-exit"></canvas></div><p style="text-align:center;color:#6e7681;padding-top:40px">No ' + (filter === "WIN" ? "winning" : filter === "LOSE" ? "losing" : "") + ' trades yet</p>';
  }
}

function renderAnalytics(data) {
  const container = document.getElementById("analytics");
  if (!container) return;
  const portfolios = data.portfolios || {};
  const trades = data.all_trades || [];
  const heatThreshold = (data.config_meta || {}).heat_threshold || 6.0;

  // Exit reasons — cache trades for filter re-render
  _exitTrades = trades;

  // Portfolio heat
  const hl = [], hv = [], hc = [];
  for (const pn of PORTFOLIO_ORDER) {
    const pdata = portfolios[pn];
    if (!pdata || typeof pdata !== "object") continue;
    const eq = pdata.equity || 10000;
    const h = calcHeat(pdata.position_details || [], eq);
    hl.push(PORTFOLIO_SHORT[pn] || pn.slice(0, 3).toUpperCase());
    hv.push(Math.round(h * 100) / 100);
    hc.push(h < 4 ? "#3fb950" : h < 6 ? "#d29922" : "#f85149");
  }

  container.innerHTML =
    '<div class="section-hdr"><h2>Analytics</h2></div>' +
    '<div class="ag">' +
      '<div class="cc"><h3>Exit Reasons</h3>' +
        '<div class="filter-row" id="exit-filter-row">' +
          '<span class="filter-btn active" data-exitf="ALL">All</span>' +
          '<span class="filter-btn" data-exitf="WIN" style="color:#3fb950;border-color:#3fb950">Win</span>' +
          '<span class="filter-btn" data-exitf="LOSE" style="color:#f85149;border-color:#f85149">Lose</span>' +
        '</div>' +
        '<div class="ch"><canvas id="ch-exit" role="img" aria-label="Exit reasons donut chart"></canvas></div></div>' +
      '<div class="cc"><h3>Portfolio Heat</h3><div class="ch"><canvas id="ch-heat" role="img" aria-label="Portfolio heat bar chart"></canvas></div></div>' +
    '</div>';

  // Render charts after DOM
  requestAnimationFrame(() => {
    Chart.defaults.color = "#8b949e";
    Chart.defaults.borderColor = "#30363d";

    // Exit reasons donut — render with saved filter
    let exitFilter = "ALL";
    try { exitFilter = localStorage.getItem("df_exit_filter") || "ALL"; } catch { /* ok */ }
    _renderExitChart(exitFilter);

    // Bind exit filter buttons
    document.getElementById("exit-filter-row")?.querySelectorAll(".filter-btn").forEach(btn => {
      if (btn.dataset.exitf === exitFilter) {
        document.getElementById("exit-filter-row").querySelectorAll(".filter-btn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
      }
      btn.addEventListener("click", () => {
        document.getElementById("exit-filter-row").querySelectorAll(".filter-btn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        const f = btn.dataset.exitf;
        try { localStorage.setItem("df_exit_filter", f); } catch { /* ok */ }
        _renderExitChart(f);
      });
    });

    // Heat bar chart
    if (_heatBarChart) { _heatBarChart.destroy(); _heatBarChart = null; }
    const heatCv = document.getElementById("ch-heat");
    if (heatCv) {
      _heatBarChart = new Chart(heatCv, {
        type: "bar",
        data: { labels: hl, datasets: [{ data: hv, backgroundColor: hc, borderRadius: 4 }] },
        options: {
          responsive: true, maintainAspectRatio: false, indexAxis: "y",
          plugins: { legend: { display: false } },
          scales: {
            x: { max: 10, grid: { color: "#21262d" }, ticks: { callback: v => v + "%" } },
            y: { grid: { display: false } }
          }
        },
        plugins: [{
          id: "heatThreshold",
          afterDraw(chart) {
            const xScale = chart.scales.x;
            const x = xScale.getPixelForValue(heatThreshold);
            const ctx = chart.ctx;
            ctx.save();
            ctx.beginPath(); ctx.setLineDash([4, 3]);
            ctx.strokeStyle = "#f85149"; ctx.lineWidth = 2;
            ctx.moveTo(x, chart.chartArea.top);
            ctx.lineTo(x, chart.chartArea.bottom);
            ctx.stroke();
            ctx.fillStyle = "#f85149"; ctx.font = "bold 9px monospace";
            ctx.textAlign = "center";
            ctx.fillText(heatThreshold + "%", x, chart.chartArea.top - 4);
            ctx.restore();
          }
        }]
      });
    }
  });
}

// ── RENDER: Footer ──────────────────────────────────────────────────────────

function renderFooter(data) {
  const footer = document.getElementById("footer-section");
  if (!footer) return;
  const version = data.version || "dev";
  const ts = data.now || new Date().toISOString();
  let tsStr;
  try { tsStr = new Date(ts).toLocaleString(); } catch { tsStr = ts; }

  footer.innerHTML =
    '<div style="text-align:center;padding:20px;color:var(--t3);font-size:.73rem;border-top:1px solid var(--bd);margin-top:20px">' +
    'Generated ' + sanitize(tsStr) + ' &middot; Tradebot ' + sanitize(version) + ' &middot; Auto-refresh 60s</div>';
}

// ── APP: Refresh Loop + Error Handling ──────────────────────────────────────

let _refreshSecs = 60;
let _refreshPaused = false;
let _refreshing = false;
let _lastData = null;
let _refreshInterval = null;
let _lastEtag = null;

async function fetchData() {
  const headers = {};
  if (_lastEtag) headers["If-None-Match"] = _lastEtag;
  const res = await fetch("/api/data", { headers });
  if (res.status === 304) return _lastData;
  if (!res.ok) throw new Error("HTTP " + res.status);
  _lastEtag = res.headers.get("ETag");
  return res.json();
}

function renderAll(data) {
  _lastData = data;
  renderHeader(data);
  renderPortfolioCards(data);
  renderEquityCurve(data);
  renderCandlesticks(data);
  renderPositionsTable(data);
  renderTradesTable(data);
  renderSignalsTable(data);
  renderRiskSection(data);
  renderHeatmap(data);
  renderAnalytics(data);
  renderFooter(data);
  hideError();
}

function showError(msg) {
  const banner = document.getElementById("error-banner");
  if (banner) {
    banner.textContent = msg;
    banner.hidden = false;
  }
}

function hideError() {
  const banner = document.getElementById("error-banner");
  if (banner) banner.hidden = true;
}

async function refreshNow() {
  if (_refreshing) return;
  _refreshing = true;
  try {
    const data = await fetchData();
    renderAll(data);
    _refreshSecs = 60;
  } catch (e) {
    console.error("Refresh failed:", e);
    if (_lastData) {
      showError("Connection lost \u2014 retrying in 60s (last data from " + fmtTime(_lastData.now) + ")");
    } else {
      showError("Failed to load dashboard data. Retrying...");
    }
    _refreshSecs = 60;
  } finally {
    _refreshing = false;
  }
}

function toggleRefresh() {
  _refreshPaused = !_refreshPaused;
  // Re-render header to show PAUSED/Live state
  if (_lastData) renderHeader(_lastData);
}

function startRefreshLoop() {
  _refreshInterval = setInterval(() => {
    if (_refreshPaused) return;
    _refreshSecs--;
    const cd = document.getElementById("refresh-cd");
    if (cd) cd.textContent = _refreshSecs + "s";
    if (_refreshSecs <= 0) refreshNow();
  }, 1000);
}

// ── APP: Scroll Spy + Back-to-Top ───────────────────────────────────────────

function initScrollSpy() {
  const navLinks = document.querySelectorAll(".nav a");
  navLinks.forEach(a => {
    a.addEventListener("click", e => {
      e.preventDefault();
      const id = a.getAttribute("href").slice(1);
      document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
      navLinks.forEach(n => n.classList.remove("active"));
      a.classList.add("active");
    });
  });

  const sections = document.querySelectorAll("main .section[id]");
  const obs = new IntersectionObserver(entries => {
    for (const e of entries) {
      if (e.isIntersecting) {
        navLinks.forEach(a => a.classList.toggle("active", a.getAttribute("href") === "#" + e.target.id));
      }
    }
  }, { rootMargin: "-80px 0px -60% 0px" });
  sections.forEach(s => obs.observe(s));

  // Back to top
  const btt = document.getElementById("back-to-top");
  if (btt) {
    window.addEventListener("scroll", () => {
      btt.hidden = window.scrollY < 400;
    });
    btt.addEventListener("click", () => {
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }
}

// ── APP: Keyboard Navigation ────────────────────────────────────────────────

function initKeyboard() {
  document.addEventListener("keydown", e => {
    // R to refresh
    if (e.key === "r" && !e.ctrlKey && !e.metaKey && !e.altKey && document.activeElement === document.body) {
      refreshNow();
    }
    // P to pause/resume
    if (e.key === "p" && !e.ctrlKey && !e.metaKey && !e.altKey && document.activeElement === document.body) {
      toggleRefresh();
    }
    // Escape to close dropdowns
    if (e.key === "Escape") {
      document.querySelectorAll(".filter-dropdown").forEach(d => d.remove());
    }
  });
}

// ── APP: Init ───────────────────────────────────────────────────────────────

async function init() {
  initScrollSpy();
  initKeyboard();

  // Initial load
  try {
    const data = await fetchData();
    renderAll(data);
  } catch (e) {
    console.error("Initial load failed:", e);
    const main = document.getElementById("main-content");
    if (main) {
      main.innerHTML =
        '<div style="text-align:center;padding:80px 20px">' +
        '<h2 style="color:var(--t2);margin-bottom:20px">Failed to load dashboard data</h2>' +
        '<p style="color:var(--t3);margin-bottom:20px">' + sanitize(e.message) + '</p>' +
        '<button class="refresh-btn" style="font-size:1rem;padding:8px 24px" id="retry-btn">Retry</button></div>';
      document.getElementById("retry-btn")?.addEventListener("click", () => {
        main.innerHTML = '<p style="text-align:center;padding:80px;color:var(--t2)">Loading...</p>';
        init();
      });
    }
    return;
  }

  startRefreshLoop();
}

document.addEventListener("DOMContentLoaded", init);

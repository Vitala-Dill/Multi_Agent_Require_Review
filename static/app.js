/* 需求评审会 · 前端交互
   页面：工作台（/）、会议页（/meeting.html）、报告页（/report.html）
   数据全部来自后端 /api 接口，不使用本地模拟数据。 */

(function () {
  "use strict";

  const AGENTS = {
    product: {
      name: "产品经理",
      short: "产",
      duty: "需求完整性与价值",
      color: "#D14300",
    },
    architect: {
      name: "系统架构师",
      short: "架",
      duty: "技术可行性与风险",
      color: "#2F5FA8",
    },
    tester: {
      name: "测试工程师",
      short: "测",
      duty: "可测试性与场景覆盖",
      color: "#1F7A5C",
    },
    ux: {
      name: "用户体验设计师",
      short: "验",
      duty: "交互与可用性",
      color: "#8B4A6B",
    },
    moderator: {
      name: "评审主席",
      short: "主",
      duty: "汇总、模拟投票与报告",
      color: "#191713",
    },
  };

  const REVIEWER_KEYS = ["product", "architect", "tester", "ux"];
  const AGENT_NAMES = {};
  REVIEWER_KEYS.concat(["moderator"]).forEach((key) => {
    AGENT_NAMES[key] = AGENTS[key].name;
  });

  const STATUS = {
    pending: { label: "待评审", cls: "status-pending", tone: "pending" },
    running: { label: "评审中", cls: "status-running", tone: "running" },
    done: { label: "已完成", cls: "status-done", tone: "pass" },
    failed: { label: "评审失败", cls: "status-failed", tone: "reject" },
  };

  const VERDICT_TONE = {
    通过: "pass",
    有条件通过: "conditional",
    不通过: "reject",
  };

  const ROUND_LABELS = {
    1: { title: "第一轮", note: "依次陈述" },
    2: { title: "第二轮", note: "交叉辩论" },
  };

  const STAGES = [
    { label: "上传文档", note: "创建评审会话" },
    { label: "依次陈述", note: "4 位评审 · 固定顺序" },
    { label: "交叉辩论", note: "最多 1 轮" },
    { label: "主席汇总与投票", note: "4 张模拟票" },
    { label: "输出报告", note: "程序计算结论" },
  ];

  const REVIEW_REQUEST_TIMEOUT_MS = 20 * 60 * 1000;
  const REVIEW_POLL_INTERVAL_MS = 5000;
  const MAX_DOC_CHARS = 30000;
  const MAX_UPLOAD_BYTES = 2 * 1024 * 1024;

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function svgIcon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", "16");
    svg.setAttribute("height", "16");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.8");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    const paths = {
      back: ["M15 18l-6-6 6-6"],
      download: ["M12 3v12", "M7 10l5 5 5-5", "M5 21h14"],
      print: ["M6 9V3h12v6", "M6 18H4a2 2 0 0 1-2-2v-5h20v5a2 2 0 0 1-2 2h-2", "M6 14h12v7H6z"],
      file: ["M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z", "M14 2v6h6"],
      plus: ["M12 5v14", "M5 12h14"],
    };
    (paths[name] || paths.file).forEach((d) => {
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", d);
      svg.append(path);
    });
    return svg;
  }

  /* ---------- 格式化 ---------- */

  function pad(value) {
    return String(value).padStart(2, "0");
  }

  function parseDate(value) {
    if (!value) return null;
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? null : date;
  }

  function parseTime(value) {
    const date = parseDate(value);
    if (!date) return value || "—";
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
      date.getDate()
    )} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }

  function shortTime(value) {
    const date = parseDate(value);
    if (!date) return value || "—";
    return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
      date.getHours()
    )}:${pad(date.getMinutes())}`;
  }

  function formatElapsed(milliseconds) {
    const total = Math.max(0, Math.floor(milliseconds / 1000));
    const minutes = Math.floor(total / 60);
    const seconds = total % 60;
    return minutes ? `${minutes} 分 ${seconds} 秒` : `${seconds} 秒`;
  }

  function collapseText(text, maxLength) {
    const normalized = String(text || "")
      .replace(/[#>*_`~]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (!normalized) return "";
    const limit = maxLength || 90;
    return normalized.length > limit
      ? `${normalized.slice(0, limit)}…`
      : normalized;
  }

  function statusOf(session) {
    return STATUS[session.status] || STATUS.pending;
  }

  function toneOf(verdict) {
    return VERDICT_TONE[verdict] || "pending";
  }

  function tally(votes) {
    const counts = { pass: 0, conditional: 0, reject: 0 };
    (votes || []).forEach((vote) => {
      if (vote.vote === "通过") counts.pass += 1;
      else if (vote.vote === "有条件通过") counts.conditional += 1;
      else if (vote.vote === "不通过") counts.reject += 1;
    });
    return counts;
  }

  function roundLabel(round) {
    const meta = ROUND_LABELS[round];
    if (meta) return meta.title;
    return `第 ${round} 轮`;
  }

  function reviewerRank(agent) {
    const index = REVIEWER_KEYS.indexOf(agent);
    return index === -1 ? 99 : index;
  }

  /* ---------- 通用组件 ---------- */

  function tallyLine(votes, className) {
    const counts = tally(votes);
    const list = el("ul", className || "tally-line");
    [
      ["pass", "通过", counts.pass],
      ["conditional", "有条件通过", counts.conditional],
      ["reject", "不通过", counts.reject],
    ].forEach(([tone, label, count]) => {
      const item = el("li", `tally-${tone}`);
      item.append(el("i"));
      item.append(el("span", "tally-label", label));
      item.append(el("b", "tally-count", count));
      item.append(el("span", "tally-unit", "票"));
      list.append(item);
    });
    return list;
  }

  function voteBar(votes, className) {
    const counts = tally(votes);
    const total = counts.pass + counts.conditional + counts.reject || 1;
    const bar = el("div", `vote-bar${className ? " " + className : ""}`);
    bar.setAttribute("aria-hidden", "true");
    [
      ["pass", counts.pass],
      ["conditional", counts.conditional],
      ["reject", counts.reject],
    ].forEach(([tone, count]) => {
      if (!count) return;
      const segment = el("span", `vote-bar-seg tone-${tone}`);
      segment.style.setProperty("--w", `${(count / total) * 100}%`);
      bar.append(segment);
    });
    return bar;
  }

  function avatar(agent, cls) {
    const box = el("span", `avatar ${cls || ""}`.trim());
    box.style.color = agent.color;
    box.append(el("span", "", agent.short));
    return box;
  }

  function statusChip(session) {
    const meta = statusOf(session);
    const span = el("span", `status ${meta.cls}`);
    span.append(el("i"), document.createTextNode(meta.label));
    return span;
  }

  function verdictChip(verdict) {
    if (!verdict) {
      return el("span", "verdict-chip tone-pending", "—");
    }
    return el("span", `verdict-chip tone-${toneOf(verdict)}`, verdict);
  }

  function stampLines(verdict) {
    if (verdict === "有条件通过") return ["有条件", "通过"];
    return [verdict || "待定"];
  }

  function stamp(verdict, size) {
    const box = el("div", `stamp tone-${toneOf(verdict)}${size ? " " + size : ""}`);
    const main = el("div", "stamp-main");
    stampLines(verdict).forEach((line) => main.append(el("span", "", line)));
    box.append(main, el("div", "stamp-label", "评审结论"));
    return box;
  }

  function showToast(message) {
    const toast = $("#toast");
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add("is-visible");
    clearTimeout(showToast.timer);
    showToast.timer = setTimeout(() => toast.classList.remove("is-visible"), 3600);
  }

  function pageId() {
    return new URLSearchParams(window.location.search).get("id");
  }

  /* ---------- API ---------- */

  class ApiError extends Error {
    constructor(status, detail) {
      super(detail);
      this.name = "ApiError";
      this.status = status;
      this.detail = detail;
    }
  }

  function fallbackDetail(status) {
    if (status === 404) return "会话不存在";
    if (status === 409) return "该会话当前不可启动评审";
    if (status >= 500) return "服务暂时不可用，请稍后重试";
    return "请求失败，请检查输入后重试";
  }

  async function requestJson(url, options) {
    const response = await fetch(url, options || {});
    let body = null;
    try {
      body = await response.json();
    } catch (error) {
      body = null;
    }
    if (!response.ok) {
      const detail =
        body && typeof body.detail === "string" && body.detail.trim()
          ? body.detail
          : fallbackDetail(response.status);
      throw new ApiError(response.status, detail);
    }
    return body;
  }

  /* ---------- Markdown 渲染（仅构建 DOM，不使用 HTML 注入） ---------- */

  const MD_HEADING = /^(#{1,6})\s+(.+)$/;
  const MD_UL = /^\s*[-*+]\s+(.+)$/;
  const MD_OL = /^\s*(\d+)[.)]\s+(.+)$/;
  const MD_RULE = /^([-*_])\1{2,}$/;

  function appendInline(parent, text) {
    const value = String(text === null || text === undefined ? "" : text);
    const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g;
    let last = 0;
    let match = pattern.exec(value);
    while (match) {
      if (match.index > last) {
        parent.append(document.createTextNode(value.slice(last, match.index)));
      }
      const token = match[0];
      if (token.startsWith("**")) {
        parent.append(el("strong", "", token.slice(2, -2)));
      } else {
        parent.append(el("code", "", token.slice(1, -1)));
      }
      last = match.index + token.length;
      match = pattern.exec(value);
    }
    if (last < value.length) {
      parent.append(document.createTextNode(value.slice(last)));
    }
  }

  function tableSeparator(line) {
    return /^\s*\|?[\s:|-]+\|?\s*$/.test(line) && line.includes("-");
  }

  function splitTableRow(line) {
    let value = line.trim();
    if (value.startsWith("|")) value = value.slice(1);
    if (value.endsWith("|")) value = value.slice(0, -1);
    return value.split("|").map((cell) => cell.trim());
  }

  function isBlockStart(line) {
    const trimmed = line.trim();
    return (
      !trimmed ||
      MD_HEADING.test(trimmed) ||
      MD_UL.test(line) ||
      MD_OL.test(line) ||
      trimmed.startsWith(">") ||
      trimmed.startsWith("|") ||
      trimmed.startsWith("```") ||
      MD_RULE.test(trimmed)
    );
  }

  function readListItems(lines, startIndex, matcher, group) {
    const items = [];
    let index = startIndex;

    function isContinuation(raw) {
      return (
        /^\s{2,}\S/.test(raw) &&
        !MD_UL.test(raw) &&
        !MD_OL.test(raw)
      );
    }

    while (index < lines.length) {
      const raw = lines[index];
      const trimmed = raw.trim();

      if (!trimmed) {
        let next = index + 1;
        while (next < lines.length && !lines[next].trim()) next += 1;
        if (next >= lines.length) break;
        const nextRaw = lines[next];
        if (matcher.test(nextRaw)) {
          index = next;
          continue;
        }
        if (items.length && isContinuation(nextRaw)) {
          index = next;
          continue;
        }
        break;
      }

      const match = raw.match(matcher);
      if (match) {
        items.push({ main: match[group], extra: [] });
        index += 1;
        continue;
      }

      if (items.length && isContinuation(raw)) {
        items[items.length - 1].extra.push(trimmed);
        index += 1;
        continue;
      }

      break;
    }

    return { items, index };
  }

  function buildList(tag, rawItems) {
    const list = el(tag);
    rawItems.forEach((raw) => {
      const item = el("li");
      appendInline(item, raw.main);
      if (raw.extra.length) {
        const extra = el("span", "md-item-body");
        appendInline(extra, raw.extra.join(" "));
        item.append(extra);
      }
      list.append(item);
    });
    return list;
  }

  function markdownNodes(text) {
    const lines = String(text || "")
      .replace(/\r\n/g, "\n")
      .replace(/\r/g, "\n")
      .split("\n");
    const nodes = [];
    let index = 0;

    while (index < lines.length) {
      const line = lines[index];
      const trimmed = line.trim();

      if (!trimmed) {
        index += 1;
        continue;
      }

      if (trimmed.startsWith("```")) {
        const codeLines = [];
        index += 1;
        while (index < lines.length && !lines[index].trim().startsWith("```")) {
          codeLines.push(lines[index]);
          index += 1;
        }
        if (index < lines.length) index += 1;
        const pre = el("pre", "md-code");
        pre.append(el("code", "", codeLines.join("\n")));
        nodes.push(pre);
        continue;
      }

      const heading = trimmed.match(MD_HEADING);
      if (heading) {
        const tag = heading[1].length >= 3 ? "h4" : "h3";
        const node = el(tag);
        appendInline(node, heading[2]);
        nodes.push(node);
        index += 1;
        continue;
      }

      if (trimmed.startsWith("|") && index + 1 < lines.length && tableSeparator(lines[index + 1])) {
        const header = splitTableRow(trimmed);
        index += 2;
        const table = el("table", "md-table");
        const head = el("thead");
        const headRow = el("tr");
        header.forEach((cell) => {
          const th = el("th");
          th.scope = "col";
          appendInline(th, cell);
          headRow.append(th);
        });
        head.append(headRow);
        table.append(head);
        const body = el("tbody");
        while (index < lines.length && lines[index].trim().startsWith("|")) {
          const row = el("tr");
          splitTableRow(lines[index]).forEach((cell) => {
            const td = el("td");
            appendInline(td, cell);
            row.append(td);
          });
          body.append(row);
          index += 1;
        }
        table.append(body);
        nodes.push(table);
        continue;
      }

      if (trimmed.startsWith(">")) {
        const quoteLines = [];
        while (index < lines.length && lines[index].trim().startsWith(">")) {
          quoteLines.push(lines[index].trim().replace(/^>\s?/, ""));
          index += 1;
        }
        const quote = el("blockquote", "md-quote");
        const paragraph = el("p");
        appendInline(paragraph, quoteLines.join(" "));
        quote.append(paragraph);
        nodes.push(quote);
        continue;
      }

      if (MD_RULE.test(trimmed)) {
        nodes.push(el("hr", "md-divider"));
        index += 1;
        continue;
      }

      if (MD_UL.test(line)) {
        const parsed = readListItems(lines, index, MD_UL, 1);
        nodes.push(buildList("ul", parsed.items));
        index = parsed.index;
        continue;
      }

      if (MD_OL.test(line)) {
        const parsed = readListItems(lines, index, MD_OL, 2);
        nodes.push(buildList("ol", parsed.items));
        index = parsed.index;
        continue;
      }

      const paragraphLines = [trimmed];
      index += 1;
      while (index < lines.length && !isBlockStart(lines[index])) {
        paragraphLines.push(lines[index].trim());
        index += 1;
      }
      const paragraph = el("p");
      appendInline(paragraph, paragraphLines.join(" "));
      nodes.push(paragraph);
    }

    return nodes;
  }

  function renderMarkdown(host, text) {
    host.replaceChildren();
    const nodes = markdownNodes(text);
    if (!nodes.length) {
      host.append(el("p", "muted", "暂无内容。"));
      return host;
    }
    nodes.forEach((node) => host.append(node));
    return host;
  }

  /* ---------- 报告 Markdown 拆段 ---------- */

  const REPORT_KEYS = {
    评审概述: "overview",
    主要风险清单: "risks",
    优化建议清单: "advice",
    投票汇总: "votes",
    评审最终结论: "conclusion",
  };

  function normalizeHeading(title) {
    return String(title || "")
      .replace(/^[一二三四五六七八九十百]+[、.．]\s*/, "")
      .replace(/^\d+[、.．]\s*/, "")
      .trim();
  }

  function splitReport(markdown) {
    const sections = {
      overview: [],
      risks: [],
      advice: [],
      votes: [],
      conclusion: [],
    };
    let current = "overview";
    String(markdown || "")
      .replace(/\r\n/g, "\n")
      .split("\n")
      .forEach((line) => {
        const heading = line.trim().match(MD_HEADING);
        if (heading) {
          const key = REPORT_KEYS[normalizeHeading(heading[2])];
          if (key) {
            current = key;
            return;
          }
        }
        sections[current].push(line);
      });
    return sections;
  }

  function sectionText(lines) {
    return (lines || []).join("\n").trim();
  }

  function withoutTables(text) {
    const lines = String(text || "").split("\n");
    const output = [];
    let inTable = false;
    lines.forEach((line) => {
      const trimmed = line.trim();
      if (!inTable && trimmed.startsWith("|")) {
        inTable = true;
        return;
      }
      if (inTable) {
        if (trimmed.startsWith("|")) return;
        inTable = false;
      }
      output.push(line);
    });
    return output.join("\n").replace(/\n{3,}/g, "\n\n").trim();
  }

  function labeledLine(text, label) {
    const pattern = new RegExp(`${label}[：:]\\s*(.+)`);
    for (const line of String(text || "").split("\n")) {
      const match = line.trim().match(pattern);
      if (match) return match[1].trim();
    }
    return "";
  }

  function parseConclusion(text) {
    const basis = [];
    let todos = "";
    let next = "";
    String(text || "")
      .split("\n")
      .forEach((line) => {
        const match = line
          .trim()
          .match(/^[-*]\s*(计票结果|程序计算依据|待确认事项|下一步行动)[：:]\s*(.*)$/);
        if (!match) return;
        if (match[1] === "待确认事项") todos = match[2].trim();
        else if (match[1] === "下一步行动") next = match[2].trim();
        else basis.push(`${match[1]}：${match[2].trim()}`);
      });
    return { basis: basis.join(" "), todos, next };
  }

  /* ---------- 首页 ---------- */

  const homeState = {
    sessions: [],
    filter: "all",
    recentRequest: 0,
    upload: { file: null, busy: false },
  };

  function initHome() {
    if (!$("#ledger-body")) return;
    initFilters();
    initUpload();
    loadSessions();
  }

  async function loadSessions(options) {
    const body = $("#ledger-body");
    if (!body) return;
    body.replaceChildren();
    const loadingRow = el("tr");
    const loadingCell = el("td", "ledger-empty", "正在加载评审记录…");
    loadingCell.colSpan = 5;
    loadingRow.append(loadingCell);
    body.append(loadingRow);

    try {
      const data = await requestJson("/api/sessions");
      homeState.sessions = Array.isArray(data && data.sessions) ? data.sessions : [];
      updateFilterCounts();
      renderLedger();
      renderLastRecord();
      if (options && options.announce) showToast("评审记录已刷新。");
    } catch (error) {
      const detail =
        error instanceof ApiError ? error.detail : "加载评审记录失败，请检查网络后重试。";
      showToast(detail);
      body.replaceChildren();
      const row = el("tr");
      const cell = el("td", "ledger-empty", detail);
      cell.colSpan = 5;
      row.append(cell);
      body.append(row);
    }
  }

  function updateFilterCounts() {
    const total = homeState.sessions.length;
    const done = homeState.sessions.filter((item) => item.status === "done").length;
    const live = homeState.sessions.filter(
      (item) => item.status === "running" || item.status === "pending"
    ).length;
    const failed = homeState.sessions.filter((item) => item.status === "failed").length;
    const labels = {
      all: `全部 ${total}`,
      done: `已完成 ${done}`,
      running: `进行中 ${live}`,
      failed: `失败 ${failed}`,
    };
    $$(".filter").forEach((button) => {
      const key = button.dataset.filter;
      if (key && labels[key]) button.textContent = labels[key];
    });
  }

  function renderLedger() {
    const body = $("#ledger-body");
    if (!body) return;
    body.replaceChildren();

    const sessions = homeState.sessions.filter((session) => {
      if (homeState.filter === "all") return true;
      if (homeState.filter === "running") {
        return session.status === "running" || session.status === "pending";
      }
      return session.status === homeState.filter;
    });

    if (!sessions.length) {
      const row = el("tr");
      const cell = el("td", "ledger-empty", "该分组暂无评审记录。");
      cell.colSpan = 5;
      row.append(cell);
      body.append(row);
      return;
    }

    sessions.forEach((session) => {
      const row = el("tr");

      const titleCell = el("td");
      const link = el("a", "ledger-title", session.title || "未命名文档");
      link.href = `/meeting.html?id=${encodeURIComponent(session.id)}`;
      titleCell.append(link);
      row.append(titleCell);

      row.append(el("td", "ledger-cell-file", session.file_name || "—"));

      const statusCell = el("td");
      statusCell.append(statusChip(session));
      row.append(statusCell);

      const verdictCell = el("td");
      verdictCell.append(verdictChip(session.verdict));
      row.append(verdictCell);

      row.append(el("td", "ledger-time", shortTime(session.created_at)));
      body.append(row);
    });
  }

  function renderLastRecord() {
    const host = $("#last-record");
    if (!host) return;
    const featured =
      homeState.sessions.find((session) => session.status === "done") ||
      homeState.sessions[0];

    if (!featured) {
      host.replaceChildren(
        el("p", "muted", "还没有评审记录。上传一份需求文档，开始第一次评审。")
      );
      return;
    }

    paintLastRecord(host, featured, []);
    if (featured.status !== "done") return;

    const requestId = ++homeState.recentRequest;
    requestJson(`/api/sessions/${encodeURIComponent(featured.id)}`)
      .then((data) => {
        if (requestId !== homeState.recentRequest) return;
        const votes = Array.isArray(data && data.votes) ? data.votes : [];
        paintLastRecord(host, featured, votes);
      })
      .catch(() => {
        // 示例记录不可用时保留基础信息，不阻断首页。
      });
  }

  function paintLastRecord(host, session, votes) {
    host.replaceChildren();

    const head = el("div", "record-head");
    head.append(el("span", "", "最近一次评审"));
    head.append(el("span", "record-date", shortTime(session.created_at)));
    host.append(head);

    host.append(el("h2", "", session.title || "未命名文档"));

    const metaParts = [
      `${session.rounds || 2} 轮评审`,
      votes.length ? `${votes.length} 张模拟票` : statusOf(session).label,
    ];
    host.append(el("p", "record-meta", metaParts.join(" · ")));

    if (votes.length) {
      host.append(voteBar(votes, "record-bar"));
    }

    const verdict = el("div", "record-verdict");
    verdict.append(
      session.verdict
        ? stamp(session.verdict, "stamp-sm")
        : el("span", "verdict-chip tone-pending", "结论未生成")
    );

    const side = el("div", "record-tally");
    if (votes.length) side.append(tallyLine(votes));
    const link = el("a", "text-link", "查看会议记录");
    link.href = `/meeting.html?id=${encodeURIComponent(session.id)}`;
    side.append(link);
    verdict.append(side);
    host.append(verdict);
  }

  function initFilters() {
    $$(".filter").forEach((button) => {
      button.addEventListener("click", () => {
        if (button.id === "ledger-refresh") {
          loadSessions({ announce: true });
          return;
        }
        homeState.filter = button.dataset.filter || "all";
        $$(".filter").forEach((item) => {
          const isActive = item === button;
          item.classList.toggle("is-active", isActive);
          item.setAttribute("aria-pressed", isActive ? "true" : "false");
        });
        renderLedger();
      });
    });
  }

  function initUpload() {
    const input = $("#file-input");
    const zone = $("#upload-zone");
    const row = $("#file-row");
    const nameEl = $("#file-name");
    const sizeEl = $("#file-size");
    const submit = $("#upload-submit");
    const clear = $("#file-clear");
    if (!input || !zone || !submit) return;

    async function setFile(file) {
      if (!file) return;
      const allowed = /\.(md|markdown|txt)$/i.test(file.name);
      if (!allowed) {
        showToast("仅支持 .md、.markdown、.txt 文件。");
        resetFile();
        return;
      }
      if (file.size > MAX_UPLOAD_BYTES) {
        showToast("文件超过 2MB，请压缩或拆分后再上传。");
        resetFile();
        return;
      }

      submit.disabled = true;
      submit.textContent = "正在读取文档…";
      try {
        const text = await file.text();
        if (!text.trim()) {
          showToast("文件内容为空，请选择包含需求正文的文档。");
          resetFile();
          return;
        }
        if (text.includes("�")) {
          showToast("文件不是 UTF-8 编码，请转换编码后重试。");
          resetFile();
          return;
        }
        if (text.length > MAX_DOC_CHARS) {
          showToast(`正文 ${text.length} 字符，超过 ${MAX_DOC_CHARS} 字符上限，请拆分文档。`);
          resetFile();
          return;
        }
        homeState.upload.file = file;
        nameEl.textContent = file.name;
        sizeEl.textContent = `${(file.size / 1024).toFixed(1)} KB · ${text.length} 字符 · UTF-8`;
        row.hidden = false;
        submit.disabled = false;
      } catch (error) {
        showToast("读取文件失败，请重试。");
        resetFile();
      } finally {
        submit.textContent = "创建评审会话";
      }
    }

    function resetFile() {
      homeState.upload.file = null;
      input.value = "";
      row.hidden = true;
      submit.disabled = true;
      submit.textContent = "创建评审会话";
    }

    zone.addEventListener("click", () => input.click());
    zone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        input.click();
      }
    });
    input.addEventListener("change", () => setFile(input.files && input.files[0]));
    if (clear) clear.addEventListener("click", resetFile);

    ["dragenter", "dragover"].forEach((type) => {
      zone.addEventListener(type, (event) => {
        event.preventDefault();
        zone.classList.add("is-over");
      });
    });
    ["dragleave", "drop"].forEach((type) => {
      zone.addEventListener(type, (event) => {
        event.preventDefault();
        zone.classList.remove("is-over");
      });
    });
    zone.addEventListener("drop", (event) => {
      const file = event.dataTransfer && event.dataTransfer.files[0];
      setFile(file);
    });

    submit.addEventListener("click", async () => {
      const file = homeState.upload.file;
      if (!file || homeState.upload.busy) return;
      homeState.upload.busy = true;
      submit.disabled = true;
      submit.textContent = "正在创建会话…";

      const form = new FormData();
      form.append("file", file, file.name);
      try {
        const data = await requestJson("/api/upload", {
          method: "POST",
          body: form,
        });
        if (!data || !data.session_id) {
          throw new ApiError(500, "上传成功但未返回会话标识，请重试");
        }
        window.location.href = `/meeting.html?id=${encodeURIComponent(data.session_id)}`;
      } catch (error) {
        const detail =
          error instanceof ApiError ? error.detail : "上传失败，请检查网络后重试。";
        showToast(detail);
        homeState.upload.busy = false;
        submit.disabled = false;
        submit.textContent = "创建评审会话";
      }
    });
  }

  /* ---------- 会议页 ---------- */

  const meetingState = {
    id: null,
    session: null,
    document: "",
    messages: [],
    votes: [],
    selectedRound: null,
    submitting: false,
    streaming: false,
    streamController: null,
    live: null,
    startedAt: 0,
    timer: null,
    poll: null,
    timerEl: null,
    requestId: 0,
  };

  function initMeeting() {
    const host = $("#meeting-content");
    if (!host) return;
    const id = pageId();
    if (!id) {
      renderMeetingError("找不到这场评审", "链接中缺少会话编号，请从评审记录重新进入。", false);
      return;
    }
    meetingState.id = id;
    loadMeeting(id);
  }

  async function loadMeeting(id, options) {
    const requestId = ++meetingState.requestId;
    try {
      const data = await requestJson(`/api/sessions/${encodeURIComponent(id)}`);
      if (requestId !== meetingState.requestId) return;

      meetingState.session = data.session || null;
      if (!meetingState.session) {
        throw new ApiError(404, "会话不存在");
      }
      meetingState.document = typeof data.document === "string" ? data.document : "";
      meetingState.messages = Array.isArray(data.messages) ? data.messages : [];
      meetingState.votes = Array.isArray(data.votes) ? data.votes : [];

      const rounds = Array.from(
        new Set(meetingState.messages.map((message) => Number(message.round)))
      )
        .filter((round) => Number.isFinite(round))
        .sort((left, right) => left - right);
      if (!rounds.includes(meetingState.selectedRound)) {
        meetingState.selectedRound = rounds.length ? rounds[rounds.length - 1] : null;
      }

      renderMeeting();
      syncMeetingPolling();
      if (options && options.announce) showToast("会议状态已刷新。");
    } catch (error) {
      if (requestId !== meetingState.requestId) return;
      stopMeetingPolling();
      if (error instanceof ApiError && error.status === 404) {
        renderMeetingError(
          "找不到这场评审",
          "会话可能已被删除，或链接中的会话编号不正确。",
          false
        );
        return;
      }
      const detail =
        error instanceof ApiError ? error.detail : "加载会议详情失败，请检查网络后重试。";
      if (!options || !options.silent) showToast(detail);
      if (!meetingState.session) {
        renderMeetingError("加载失败", detail, true);
      }
    }
  }

  function renderMeeting() {
    const session = meetingState.session;
    if (!session) return;

    document.title = `${session.title || "未命名文档"} · 需求评审会`;
    const kicker = $("#meeting-kicker");
    const title = $("#meeting-title");
    const meta = $("#meeting-meta");
    if (kicker) kicker.textContent = `评审会议 · ${String(session.id).slice(0, 12)}`;
    if (title) title.textContent = session.title || "未命名文档";
    if (meta) {
      meta.replaceChildren();
      const items = [
        session.file_name || "—",
        `${session.rounds || 2} 轮评审`,
        parseTime(session.created_at),
      ];
      items.forEach((text, index) => {
        if (index) meta.append(el("span", "meta-divider"));
        meta.append(el("span", "", text));
      });
      meta.append(el("span", "meta-divider"));
      meta.append(statusChip(session));
    }

    renderMeetingActions();
    renderMeetingBody();
  }

  function renderMeetingActions() {
    const host = $("#meeting-actions");
    const session = meetingState.session;
    if (!host || !session) return;
    host.replaceChildren();

    if (session.status === "done" && session.final_report) {
      const report = el("a", "btn btn-primary", "阅读完整报告");
      report.href = `/report.html?id=${encodeURIComponent(session.id)}`;
      host.append(report);

      const exportLink = el("a", "btn btn-ghost");
      exportLink.href = `/api/sessions/${encodeURIComponent(session.id)}/export`;
      exportLink.setAttribute("download", `review_${session.id}.md`);
      exportLink.append(svgIcon("download"), document.createTextNode("导出 Markdown"));
      host.append(exportLink);
      return;
    }

    if (meetingState.streaming) {
      const live = el("button", "btn btn-ghost", "实时输出中");
      live.type = "button";
      live.disabled = true;
      host.append(live);
      return;
    }

    if (meetingState.submitting || session.status === "running") {
      const refresh = el("button", "btn btn-ghost", "刷新状态");
      refresh.type = "button";
      refresh.addEventListener("click", () =>
        loadMeeting(session.id, { announce: true })
      );
      host.append(refresh);
      return;
    }

    const rules = el("a", "btn btn-ghost", "查看评审规则");
    rules.href = "/#flow";
    host.append(rules);
  }

  function renderMeetingBody() {
    const host = $("#meeting-content");
    const session = meetingState.session;
    if (!host || !session) return;
    host.replaceChildren();
    host.append(renderAgendaRail());
    host.append(renderMeetingMain());
  }

  function orderedMessages() {
    return [...meetingState.messages].sort(
      (left, right) =>
        Number(left.round) - Number(right.round) ||
        reviewerRank(left.agent) - reviewerRank(right.agent)
    );
  }

  function stageState(session, index) {
    const messages = orderedMessages();
    const hasFirst = messages.some((message) => Number(message.round) === 1);
    const hasSecond = messages.some((message) => Number(message.round) === 2);
    const expected = Number(session.rounds) === 1 ? 1 : 2;
    const hasVotes = meetingState.votes.length === 4;
    const hasReport = Boolean(session.final_report);
    const status = session.status;

    if (status === "done") return "done";

    if (meetingState.streaming && meetingState.live) {
      const phase = meetingState.live.phase;
      if (index === 0) return "done";
      if (index === 1) return phase === "round1" ? "active" : "done";
      if (index === 2) {
        if (expected === 1) return phase === "round1" ? "pending" : "done";
        if (phase === "round2") return "active";
        return phase === "report" ? "done" : "pending";
      }
      if (index === 3) return phase === "report" ? "active" : "pending";
      return "pending";
    }

    if (status === "pending") {
      if (index === 0) return "done";
      if (index === 1) return "active";
      return "pending";
    }
    if (status === "running" || meetingState.submitting) {
      if (index === 0) return "done";
      if (index === 1) return hasFirst ? "done" : "active";
      if (index === 2) {
        if (expected === 1 || hasSecond) return "done";
        return hasFirst ? "active" : "pending";
      }
      if (index === 3) {
        if (hasVotes) return "done";
        return (expected === 1 ? hasFirst : hasSecond) ? "active" : "pending";
      }
      if (hasReport) return "done";
      return hasVotes ? "active" : "pending";
    }
    if (status === "failed") {
      if (index === 0) return "done";
      if (!hasFirst) return index === 1 ? "failed" : "pending";
      if (expected === 2 && !hasSecond) return index === 2 ? "failed" : "pending";
      if (!hasVotes) return index === 3 ? "failed" : "pending";
      return "pending";
    }
    return "pending";
  }

  function renderAgendaRail() {
    const session = meetingState.session;
    const rail = el("aside", "agenda-rail");

    const agendaBlock = el("div", "rail-block");
    agendaBlock.append(el("h2", "", "会议议程"));
    const agenda = el("ol", "agenda");
    STAGES.forEach((stage, index) => {
      const state = stageState(session, index);
      const item = el("li", `is-${state}`);
      item.append(el("span", "dot", String(index + 1)));
      const copy = el("div");
      copy.append(el("strong", "", stage.label));
      copy.append(el("small", "", stage.note));
      item.append(copy);
      agenda.append(item);
    });
    agendaBlock.append(agenda);
    rail.append(agendaBlock);

    const peopleBlock = el("div", "rail-block");
    peopleBlock.append(el("h2", "", "参会角色"));
    const people = el("ul", "rail-people");
    REVIEWER_KEYS.concat(["moderator"]).forEach((key) => {
      const agent = AGENTS[key];
      const item = el("li");
      item.append(avatar(agent));
      const copy = el("div");
      copy.append(el("span", "person-name", agent.name));
      copy.append(el("span", "person-duty", agent.duty));
      item.append(copy);
      people.append(item);
    });
    peopleBlock.append(people);
    rail.append(peopleBlock);

    const factsBlock = el("div", "rail-block");
    factsBlock.append(el("h2", "", "会议信息"));
    const facts = el("dl", "facts");
    [
      ["源文件", session.file_name || "—"],
      ["评审轮数", `${session.rounds || 2} 轮`],
      ["创建时间", parseTime(session.created_at)],
      ["模拟票", meetingState.votes.length ? `${meetingState.votes.length} 张` : "未生成"],
    ].forEach(([term, value]) => {
      const row = el("div");
      row.append(el("dt", "", term), el("dd", "", value));
      facts.append(row);
    });
    factsBlock.append(facts);
    rail.append(factsBlock);

    rail.append(
      el(
        "p",
        "rail-note",
        "最终结论由程序根据 4 张模拟票按固定规则计算；模型只负责汇总、模拟投票与撰写报告。"
      )
    );

    return rail;
  }

  function renderMeetingMain() {
    const main = el("div", "meeting-main");
    const session = meetingState.session;

    if (session.status === "done") {
      main.append(renderVerdictPanel());
      main.append(renderDesk());
      main.append(renderDocumentSection());
      main.append(renderTranscriptSection());
      main.append(renderVotesSection());
      main.append(renderReportPreview());
    } else if (session.status === "running" || meetingState.submitting) {
      main.append(renderRunningPanel());
      main.append(renderDesk());
      main.append(renderDocumentSection());
      if (meetingState.live || meetingState.streaming) {
        main.append(renderLiveTranscriptSection());
      } else {
        main.append(renderSkeletonTranscript());
      }
    } else {
      main.append(renderStatePanel());
      main.append(renderDesk());
      main.append(renderDocumentSection());
    }

    return main;
  }

  function section(title, note) {
    const sec = el("section", "section");
    const head = el("div", "section-head");
    const left = el("div");
    left.append(el("h2", "", title));
    if (note) left.append(el("p", "section-note", note));
    head.append(left);
    sec.append(head);
    return sec;
  }

  function renderVerdictPanel() {
    const session = meetingState.session;
    const tone = toneOf(session.verdict);
    const sec = el("section", `verdict-panel is-${tone}`);
    const copy = el("div", "verdict-copy");
    copy.append(el("p", "verdict-kicker", "程序计算结论"));
    copy.append(el("h2", "", session.verdict || "未生成结论"));
    const counts = tally(meetingState.votes);
    copy.append(
      el(
        "p",
        "",
        `主席模拟 4 位专家投票，程序按固定规则计算：不通过 ${counts.reject} 票、有条件通过 ${counts.conditional} 票、通过 ${counts.pass} 票。`
      )
    );
    copy.append(tallyLine(meetingState.votes, "verdict-tally"));
    copy.append(voteBar(meetingState.votes, "verdict-bar"));
    sec.append(copy, stamp(session.verdict, "stamp-lg"));
    return sec;
  }

  function agentSummary(key) {
    const session = meetingState.session;
    if (key === "moderator") {
      if (session.status === "done") {
        return session.final_report
          ? "已汇总问题、模拟 4 张投票并生成最终报告。"
          : "评审已完成，报告未生成。";
      }
      if (meetingState.submitting || session.status === "running") {
        return "等待评审发言完成后汇总。";
      }
      if (session.status === "failed") return "本轮评审未完成，报告未生成。";
      return "评审开始后汇总问题并模拟投票。";
    }

    const own = orderedMessages().filter((message) => message.agent === key);
    if (own.length) {
      return collapseText(own[own.length - 1].content, 90);
    }
    if (meetingState.submitting || session.status === "running") return "正在陈述…";
    if (session.status === "failed") return "本轮未完成发言。";
    return "等待开始评审。";
  }

  function renderDesk() {
    const sec = section("评审席", "四位评审按固定顺序发言，主席在最后汇总。");
    const desk = el("div", "desk");
    REVIEWER_KEYS.concat(["moderator"]).forEach((key, index) => {
      const agent = AGENTS[key];
      const card = el("article", "placard");
      card.style.setProperty("--agent-color", agent.color);
      card.style.setProperty("--i", index);

      const head = el("div", "placard-head");
      head.append(avatar(agent));
      const name = el("div");
      name.append(el("span", "placard-name", agent.name));
      name.append(el("span", "placard-duty", agent.duty));
      head.append(name);
      card.append(head);

      card.append(el("p", "placard-summary", agentSummary(key)));
      card.append(
        el("span", "placard-stance", key === "moderator" ? "汇总角色" : "模拟票 · 1 张")
      );
      desk.append(card);
    });
    sec.append(desk);
    return sec;
  }

  function renderDocumentSection() {
    const sec = section("需求文档", "上传原文，仅以文本展示。");
    const details = el("details", "doc-details");
    const summary = el("summary");
    const fileWrap = el("span", "doc-file");
    fileWrap.append(svgIcon("file"));
    fileWrap.append(
      el("span", "doc-file-name", meetingState.session.file_name || "需求文档")
    );
    summary.append(fileWrap);
    details.append(summary);
    details.append(
      el("pre", "doc-body", meetingState.document || "暂无文档内容。")
    );
    sec.append(details);
    return sec;
  }

  function renderMessage(message, order) {
    const agent = AGENTS[message.agent] || {
      name: message.agent_name || message.agent,
      short: "评",
      duty: "",
      color: "#191713",
    };
    const entry = el("article", "entry");
    entry.style.setProperty("--agent-color", agent.color);
    const avatarWrap = el("div", "entry-avatar");
    avatarWrap.append(avatar(agent));
    entry.append(avatarWrap);

    const body = el("div", "entry-body");
    const head = el("div", "entry-head");
    head.append(el("span", "entry-name", message.agent_name || agent.name));
    head.append(el("span", "entry-duty", agent.duty));
    head.append(el("span", "entry-order", `顺序 ${String(order).padStart(2, "0")}`));
    body.append(head);

    const speech = el("div", "speech");
    renderMarkdown(speech, message.content);
    body.append(speech);
    entry.append(body);
    return entry;
  }

  function renderTranscriptSection() {
    const sec = section("轮次发言", "每位评审都能看到此前全部发言。");
    const rounds = Array.from(
      new Set(orderedMessages().map((message) => Number(message.round)))
    )
      .filter((round) => Number.isFinite(round))
      .sort((left, right) => left - right);

    const tabs = el("div", "round-tabs");
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-label", "轮次切换");
    const hint = el("span", "round-hint", "固定顺序：产品经理 → 架构师 → 测试工程师 → 用户体验设计师");
    tabs.append(hint);

    const list = el("div", "transcript");
    list.setAttribute("role", "tabpanel");

    let active = rounds.length ? rounds[rounds.length - 1] : 1;
    if (rounds.includes(meetingState.selectedRound)) active = meetingState.selectedRound;

    function paint() {
      meetingState.selectedRound = active;
      list.replaceChildren();
      orderedMessages()
        .filter((message) => Number(message.round) === active)
        .forEach((message, index) => {
          const node = renderMessage(message, index + 1);
          node.style.setProperty("--i", index);
          list.append(node);
        });
      if (!list.children.length) {
        list.append(el("p", "muted", "该轮暂无发言。"));
      }
      $$(".round-tab", tabs).forEach((tab) => {
        const isActive = Number(tab.dataset.round) === active;
        tab.classList.toggle("is-active", isActive);
        tab.setAttribute("aria-selected", isActive ? "true" : "false");
      });
    }

    rounds.forEach((round) => {
      const meta = ROUND_LABELS[round] || { title: `第 ${round} 轮`, note: "评审发言" };
      const tab = el("button", "round-tab");
      tab.type = "button";
      tab.dataset.round = String(round);
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-label", `${meta.title}：${meta.note}`);
      tab.append(document.createTextNode(meta.title));
      tab.append(el("small", "", meta.note));
      tab.addEventListener("click", () => {
        active = round;
        paint();
      });
      tabs.insertBefore(tab, hint);
    });

    sec.append(tabs, list);
    paint();
    return sec;
  }

  function renderVotesSection() {
    const sec = section("模拟投票", "四张票由主席生成，理由必须来自该专家的实际立场。");
    const votes = [...meetingState.votes].sort(
      (left, right) => reviewerRank(left.agent) - reviewerRank(right.agent)
    );

    if (!votes.length) {
      sec.append(el("p", "muted", "暂无投票记录。"));
      return sec;
    }

    sec.append(tallyLine(votes, "tally-summary"));

    const table = el("table", "vote-table");
    const thead = el("thead");
    const headRow = el("tr");
    ["专家", "投票", "理由"].forEach((label) => headRow.append(el("th", "", label)));
    thead.append(headRow);
    table.append(thead);

    const tbody = el("tbody");
    votes.forEach((vote) => {
      const agent = AGENTS[vote.agent] || {
        name: vote.agent_name || vote.agent,
        short: "评",
        color: "#191713",
      };
      const row = el("tr");

      const expert = el("td");
      const wrap = el("div", "vote-expert");
      wrap.append(avatar(agent));
      wrap.append(el("strong", "", vote.agent_name || agent.name));
      expert.append(wrap);
      row.append(expert);

      const voteCell = el("td");
      voteCell.append(verdictChip(vote.vote));
      row.append(voteCell);

      row.append(el("td", "vote-reason", vote.reason || "—"));
      tbody.append(row);
    });
    table.append(tbody);
    sec.append(table);
    return sec;
  }

  function renderReportPreview() {
    const sec = section("最终报告");
    const session = meetingState.session;
    const preview = el("div", "report-preview");

    if (!session.final_report) {
      preview.append(el("p", "muted", "尚未生成报告。"));
      sec.append(preview);
      return sec;
    }

    const parts = splitReport(session.final_report);
    const overview = sectionText(parts.overview);
    preview.append(el("h3", "", "评审概述"));
    const body = el("div", "report-body");
    renderMarkdown(body, overview || "报告已生成，请阅读完整内容。");
    preview.append(body);

    const foot = el("div", "report-preview-foot");
    foot.append(el("span", "", "完整报告包含风险清单、优化建议、投票汇总与最终结论。"));
    const link = el("a", "text-link", "阅读完整报告");
    link.href = `/report.html?id=${encodeURIComponent(session.id)}`;
    foot.append(link);
    preview.append(foot);
    sec.append(preview);
    return sec;
  }

  function renderRunningPanel() {
    const panel = el("section", "state-panel");
    panel.append(el("p", "kicker", "评审进行中"));
    const phase = meetingState.live ? meetingState.live.phase : null;
    const title =
      phase === "report"
        ? "主席正在汇总与投票"
        : phase === "round2"
          ? "第二轮交叉辩论进行中"
          : "四位评审正在依次陈述";
    panel.append(el("h2", "", title));

    const session = meetingState.session;
    const elapsedNote = meetingState.startedAt
      ? `已用时 ${formatElapsed(Date.now() - meetingState.startedAt)}。`
      : "";
    const refreshNote = meetingState.streaming
      ? "页面正在实时接收评审输出。"
      : "页面会每 5 秒自动刷新状态。";
    panel.append(
      el(
        "p",
        "",
        `${elapsedNote}发言完成后，主席将汇总问题、模拟四位专家投票并输出报告。${refreshNote}`
      )
    );

    const actions = el("div", "state-actions");
    actions.append(statusChip(session));
    const dots = el("span", "live-dots");
    dots.append(el("i"), el("i"), el("i"));
    actions.append(dots);
    panel.append(actions);

    meetingState.timerEl = el("p", "fineprint", "");
    panel.append(meetingState.timerEl);
    updateMeetingTimer();
    return panel;
  }

  function renderStatePanel() {
    const session = meetingState.session;
    const failed = session.status === "failed";
    const panel = el("section", `state-panel ${failed ? "is-failed" : "is-pending"}`);
    panel.append(el("p", "kicker", failed ? "评审失败" : "待评审"));
    panel.append(
      el("h2", "", failed ? "本次评审没有完成" : "这份需求还没有开始评审")
    );
    panel.append(
      el(
        "p",
        "",
        failed
          ? "上次评审未完成，半成品已清理，可以调整轮数后重新评审。"
          : "开始后将依次进行四位评审的陈述与辩论，再由主席汇总问题、模拟四位专家投票并输出报告。"
      )
    );

    const actions = el("div", "state-actions");
    const select = el("select", "rounds-select");
    select.id = "rounds-select";
    select.setAttribute("aria-label", "评审轮数");
    const optionTwo = el("option", "", "2 轮（陈述 + 辩论）");
    optionTwo.value = "2";
    const optionOne = el("option", "", "1 轮（仅陈述）");
    optionOne.value = "1";
    select.append(optionTwo, optionOne);
    select.value = String(Number(session.rounds) === 1 ? 1 : 2);
    select.disabled = meetingState.submitting;
    actions.append(select);

    const start = el("button", "btn btn-primary", failed ? "重新评审" : "开始评审");
    start.type = "button";
    start.disabled = meetingState.submitting;
    start.addEventListener("click", startReview);
    actions.append(start);
    panel.append(actions);

    meetingState.timerEl = el("p", "fineprint", "");
    panel.append(meetingState.timerEl);
    if (meetingState.submitting) updateMeetingTimer();
    else meetingState.timerEl.textContent = "评审为同步请求，可能需要数分钟；请保持页面打开。";
    return panel;
  }

  function renderSkeletonTranscript() {
    const sec = section("轮次发言", "评审完成后展示完整发言。");
    const list = el("div", "transcript");
    for (let index = 0; index < 3; index += 1) {
      const entry = el("article", "entry");
      const avatarWrap = el("div", "entry-avatar");
      const skeletonAvatar = el("span", "avatar skeleton");
      skeletonAvatar.style.color = "var(--line)";
      avatarWrap.append(skeletonAvatar);
      entry.append(avatarWrap);
      const body = el("div", "skeleton skeleton-entry");
      body.append(el("div", "skeleton-line"), el("div", "skeleton-line"), el("div", "skeleton-line"));
      entry.append(body);
      list.append(entry);
    }
    sec.append(list);
    sec.append(el("p", "muted", "评审进行中，发言将在完成后一次性展示。"));
    return sec;
  }

  /* ---------- 流式评审 ---------- */

  function newLiveState() {
    return {
      phase: "round1",
      entries: [],
      activeIndex: -1,
      listEl: null,
      phaseEl: null,
      reportText: "",
      reportEl: null,
    };
  }

  function isNearBottom() {
    return (
      window.innerHeight + window.scrollY >=
      document.documentElement.scrollHeight - 260
    );
  }

  let liveScrollScheduled = false;

  function scheduleLiveScroll(force) {
    if (!meetingState.streaming) return;
    if (!force && !isNearBottom()) return;
    if (liveScrollScheduled) return;
    liveScrollScheduled = true;
    window.requestAnimationFrame(() => {
      liveScrollScheduled = false;
      window.scrollTo({
        top: document.documentElement.scrollHeight,
        behavior: "auto",
      });
    });
  }

  function appendLiveCursor(host) {
    const cursor = el("span", "live-cursor", "▌");
    let last = host.lastElementChild;
    if (
      last &&
      (last.tagName === "UL" || last.tagName === "OL") &&
      last.lastElementChild
    ) {
      last = last.lastElementChild;
    }
    if (last && last.tagName !== "TABLE") {
      last.append(cursor);
    } else {
      host.append(cursor);
    }
  }

  function paintLiveBody(entry) {
    if (!entry.textEl) return;
    const text = entry.text || "";
    entry.textEl.replaceChildren();
    if (!text) {
      entry.textEl.append(el("span", "live-cursor", "▌"));
      return;
    }
    renderMarkdown(entry.textEl, text);
    appendLiveCursor(entry.textEl);
  }

  function paintLiveReport(live) {
    if (!live || !live.reportEl) return;
    const host = live.reportEl;
    const text = live.reportText || "";
    host.replaceChildren();
    if (!text) {
      const dots = el("span", "live-dots");
      dots.append(el("i"), el("i"), el("i"));
      host.append(
        dots,
        document.createTextNode("主席正在汇总风险、建议与投票，请稍候…")
      );
      return;
    }
    renderMarkdown(host, text);
    appendLiveCursor(host);
  }

  function renderLiveEntry(entry, index) {
    const agent = AGENTS[entry.agent] || {
      name: entry.agentName || entry.agent,
      short: "评",
      duty: "",
      color: "#191713",
    };
    const article = el("article", "entry");
    article.style.setProperty("--agent-color", agent.color);
    article.style.setProperty("--i", index);

    const avatarWrap = el("div", "entry-avatar");
    avatarWrap.append(avatar(agent));
    article.append(avatarWrap);

    const body = el("div", "entry-body");
    const head = el("div", "entry-head");
    head.append(el("span", "entry-name", entry.agentName || agent.name));
    head.append(el("span", "entry-duty", agent.duty));
    head.append(
      el(
        "span",
        "entry-order",
        entry.complete ? `第 ${entry.round} 轮 · 已完成` : `第 ${entry.round} 轮 · 输出中`
      )
    );
    body.append(head);

    const speech = el("div", "speech live-speech");
    entry.node = article;
    entry.body = speech;
    entry.textEl = null;
    if (entry.complete) {
      renderMarkdown(speech, entry.content || entry.text || "（无内容）");
    } else {
      speech.classList.add("is-streaming");
      const liveBody = el("div", "live-body");
      speech.append(liveBody);
      entry.textEl = liveBody;
      paintLiveBody(entry);
    }
    body.append(speech);
    article.append(body);
    return article;
  }

  function renderLiveTranscriptSection() {
    const live = meetingState.live || newLiveState();
    const sec = section("轮次发言", "评审进行中，模型输出会实时出现在这里。");

    const phase = el("div", "live-phase");
    phase.append(el("span", "live-dot"));
    const label =
      live.phase === "report"
        ? "主席汇总与投票"
        : live.phase === "round2"
          ? "第二轮 · 交叉辩论"
          : "第一轮 · 依次陈述";
    phase.append(el("strong", "", label));
    phase.append(
      el(
        "span",
        "live-phase-note",
        live.phase === "report"
          ? "正在阅读全部发言，生成报告与四张模拟票…"
          : "按固定角色顺序实时输出"
      )
    );
    sec.append(phase);
    live.phaseEl = phase;

    const list = el("div", "transcript live-transcript");
    live.listEl = list;
    if (!live.entries.length) {
      list.append(el("p", "muted", "等待第一位评审发言…"));
    } else {
      live.entries.forEach((entry, index) =>
        list.append(renderLiveEntry(entry, index))
      );
    }
    sec.append(list);

    if (live.phase === "report") {
      const card = el("div", "live-report");
      card.append(el("h3", "", "评审报告（生成中）"));
      card.append(
        el(
          "p",
          "live-report-note",
          "四段报告实时生成；投票 JSON 暂不展示，完成后显示四张模拟票与最终结论。"
        )
      );
      const body = el("div", "report-body live-report-body is-streaming");
      live.reportEl = body;
      card.append(body);
      sec.append(card);
      paintLiveReport(live);
    }

    return sec;
  }

  function liveAgentStart(data) {
    const live = meetingState.live;
    if (!live) return;
    const round = Number(data.round) || (data.stage === "round2" ? 2 : 1);
    const index = live.entries.findIndex(
      (entry) => entry.agent === data.agent && entry.round === round
    );
    if (index !== -1) {
      live.activeIndex = index;
      return;
    }
    const stick = isNearBottom();
    live.entries.push({
      agent: data.agent,
      agentName: data.agent_name || (AGENTS[data.agent] || {}).name || data.agent,
      round,
      stage: data.stage || (round === 2 ? "round2" : "round1"),
      text: "",
      content: "",
      complete: false,
    });
    live.activeIndex = live.entries.length - 1;
    live.phase = round === 2 ? "round2" : "round1";
    renderMeeting();
    scheduleLiveScroll(stick);
  }

  function liveDelta(data) {
    const live = meetingState.live;
    if (!live) return;
    const round = Number(data.round) || 1;
    let entry = live.entries.find(
      (item) =>
        item.agent === data.agent && item.round === round && !item.complete
    );
    if (!entry) {
      liveAgentStart({
        ...data,
        round,
        stage: data.stage || (round === 2 ? "round2" : "round1"),
      });
      entry = live.entries[live.activeIndex];
      if (!entry) return;
    }
    const stick = isNearBottom();
    entry.text += data.text || "";
    paintLiveBody(entry);
    scheduleLiveScroll(stick);
  }

  function liveMessage(data) {
    const live = meetingState.live;
    if (!live) return;
    const stick = isNearBottom();
    const round = Number(data.round) || 1;
    const content = data.content || "";
    let entry = live.entries.find(
      (item) => item.agent === data.agent && item.round === round
    );
    if (!entry) {
      entry = {
        agent: data.agent,
        agentName:
          data.agent_name || (AGENTS[data.agent] || {}).name || data.agent,
        round,
        stage: round === 2 ? "round2" : "round1",
        text: content,
        content,
        complete: true,
      };
      live.entries.push(entry);
    } else {
      entry.text = content || entry.text;
      entry.content = content || entry.text;
      entry.complete = true;
    }
    if (round === 2) live.phase = "round2";

    const item = {
      round,
      agent: data.agent,
      agent_name:
        data.agent_name || (AGENTS[data.agent] || {}).name || data.agent,
      content,
    };
    if (
      !meetingState.messages.some(
        (message) =>
          Number(message.round) === round && message.agent === data.agent
      )
    ) {
      meetingState.messages.push(item);
    }
    renderMeeting();
    scheduleLiveScroll(stick);
  }

  function livePhase(data) {
    const live = meetingState.live;
    if (!live) return;
    if (data.phase !== "report") return;
    const stick = isNearBottom();
    live.phase = "report";
    renderMeeting();
    scheduleLiveScroll(stick);
  }

  function liveReportReset() {
    const live = meetingState.live;
    if (!live) return;
    live.reportText = "";
    paintLiveReport(live);
  }

  function liveReportDelta(data) {
    const live = meetingState.live;
    if (!live) return;
    const stick = isNearBottom();
    live.reportText += (data && data.text) || "";
    paintLiveReport(live);
    scheduleLiveScroll(stick);
  }

  function renderMeetingError(title, message, canRetry) {
    const host = $("#meeting-content");
    if (!host) return;
    host.classList.remove("meeting-layout");
    host.replaceChildren();
    const panel = el("section", "error-panel");
    panel.append(el("h1", "", title));
    panel.append(el("p", "", message));
    if (canRetry) {
      const retry = el("button", "btn btn-primary", "重新加载");
      retry.type = "button";
      retry.addEventListener("click", () => loadMeeting(meetingState.id));
      panel.append(retry);
    }
    const back = el("a", "btn btn-ghost", "返回评审记录");
    back.href = "/#ledger";
    panel.append(back);
    host.append(panel);
  }

  function updateMeetingTimer() {
    if (!meetingState.timerEl) return;
    if (!meetingState.submitting) return;
    meetingState.timerEl.textContent = `评审请求进行中，已用时 ${formatElapsed(
      Date.now() - meetingState.startedAt
    )}…`;
  }

  function startMeetingTimer() {
    stopMeetingTimer();
    meetingState.startedAt = Date.now();
    meetingState.timer = setInterval(updateMeetingTimer, 1000);
  }

  function stopMeetingTimer() {
    if (meetingState.timer) {
      clearInterval(meetingState.timer);
      meetingState.timer = null;
    }
  }

  function startMeetingPolling() {
    if (meetingState.poll) return;
    meetingState.poll = setInterval(async () => {
      if (!meetingState.id || meetingState.submitting) return;
      try {
        await loadMeeting(meetingState.id, { silent: true, announce: false });
        if (!meetingState.session || meetingState.session.status !== "running") {
          stopMeetingPolling();
        }
      } catch (error) {
        // 下一轮轮询继续尝试。
      }
    }, REVIEW_POLL_INTERVAL_MS);
  }

  function stopMeetingPolling() {
    if (meetingState.poll) {
      clearInterval(meetingState.poll);
      meetingState.poll = null;
    }
  }

  function syncMeetingPolling() {
    const session = meetingState.session;
    if (
      session &&
      session.status === "running" &&
      !meetingState.submitting
    ) {
      startMeetingPolling();
    } else {
      stopMeetingPolling();
    }
  }

  function handleSseBlock(block) {
    let event = "message";
    const dataLines = [];
    for (const rawLine of block.split(/\r?\n/)) {
      const line = rawLine.trimEnd();
      if (!line || line.startsWith(":")) continue;
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
    }
    if (!dataLines.length) return null;

    let data = null;
    try {
      data = JSON.parse(dataLines.join("\n"));
    } catch (error) {
      return null;
    }

    if (event === "agent_start") {
      liveAgentStart(data);
    } else if (event === "delta") {
      liveDelta(data);
    } else if (event === "message") {
      liveMessage(data);
    } else if (event === "phase") {
      livePhase(data);
    } else if (event === "report_reset") {
      liveReportReset();
    } else if (event === "report_delta") {
      liveReportDelta(data);
    } else if (event === "error") {
      throw new ApiError(
        502,
        (data && data.detail) || "评审失败，请稍后重试"
      );
    } else if (event === "done") {
      return "done";
    }
    return null;
  }

  async function streamReview(sessionId, rounds) {
    const controller = new AbortController();
    meetingState.streamController = controller;
    const timeoutId = setTimeout(
      () => controller.abort(),
      REVIEW_REQUEST_TIMEOUT_MS
    );
    let doneReceived = false;

    try {
      const response = await fetch(
        `/api/review/${encodeURIComponent(sessionId)}/stream`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "text/event-stream",
          },
          body: JSON.stringify({ rounds }),
          signal: controller.signal,
        }
      );

      if (!response.ok) {
        let body = null;
        try {
          body = await response.json();
        } catch (error) {
          body = null;
        }
        const detail =
          body && typeof body.detail === "string" && body.detail.trim()
            ? body.detail
            : fallbackDetail(response.status);
        throw new ApiError(response.status, detail);
      }
      if (!response.body) {
        throw new ApiError(502, "评审流式响应不可用，请重试");
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const blocks = buffer.split(/\r?\n\r?\n/);
        buffer = blocks.pop() || "";
        for (const block of blocks) {
          if (handleSseBlock(block) === "done") doneReceived = true;
        }
      }
      buffer += decoder.decode();
      if (buffer.trim() && handleSseBlock(buffer) === "done") {
        doneReceived = true;
      }

      if (!doneReceived) {
        throw new ApiError(
          502,
          "评审连接中断，服务端可能仍在处理，请稍后刷新会议页查看结果。"
        );
      }
      return true;
    } finally {
      clearTimeout(timeoutId);
      meetingState.streamController = null;
    }
  }

  async function startReview() {
    const session = meetingState.session;
    if (!session || meetingState.submitting) return;

    const select = $("#rounds-select");
    const rounds = select && select.value === "1" ? 1 : 2;

    meetingState.submitting = true;
    meetingState.streaming = true;
    meetingState.live = newLiveState();
    meetingState.session.status = "running";
    startMeetingTimer();
    renderMeeting();

    let completed = false;
    let failure = null;
    try {
      completed = await streamReview(session.id, rounds);
    } catch (error) {
      if (error && error.name === "AbortError") {
        failure =
          "评审请求超时，服务端可能仍在处理，请稍后刷新会议页查看结果。";
      } else {
        failure =
          error instanceof ApiError
            ? error.detail
            : "评审请求失败，请检查网络后重试。";
      }
    } finally {
      meetingState.submitting = false;
      meetingState.streaming = false;
      stopMeetingTimer();
      meetingState.live = null;
      if (completed) {
        showToast("评审完成，已生成结论与报告。");
      } else if (failure) {
        showToast(failure);
      }
      await loadMeeting(session.id, { silent: true });
    }
  }

  /* ---------- 报告页 ---------- */

  const reportState = {
    id: null,
    session: null,
    votes: [],
  };

  function initReport() {
    const host = $("#report-content");
    if (!host) return;
    const id = pageId();
    if (!id) {
      renderReportError("报告尚未生成", "链接中缺少会话编号，请从会议页重新进入。", null);
      return;
    }
    reportState.id = id;

    const print = $("#report-print");
    if (print) print.addEventListener("click", () => window.print());

    loadReport(id);
  }

  async function loadReport(id) {
    try {
      const data = await requestJson(`/api/sessions/${encodeURIComponent(id)}`);
      const session = data.session || null;
      if (!session || !session.final_report) {
        renderReportError(
          "报告尚未生成",
          "这场评审还没有完成，或报告已被清理。请回到会议页查看当前状态。",
          session
        );
        return;
      }
      reportState.session = session;
      reportState.votes = Array.isArray(data.votes) ? data.votes : [];

      document.title = `${session.title || "未命名文档"} · 评审报告`;
      const back = $("#report-back");
      if (back) back.href = `/meeting.html?id=${encodeURIComponent(session.id)}`;
      const exportLink = $("#report-export");
      if (exportLink) {
        exportLink.href = `/api/sessions/${encodeURIComponent(session.id)}/export`;
        exportLink.setAttribute("download", `review_${session.id}.md`);
      }

      renderReportToc();
      renderReportSheet();
      initTocSpy();
    } catch (error) {
      const detail =
        error instanceof ApiError ? error.detail : "加载评审报告失败，请检查网络后重试。";
      renderReportError("报告加载失败", detail, null);
    }
  }

  function renderReportError(title, message, session) {
    const host = $("#report-content");
    if (!host) return;
    host.classList.remove("report-layout");
    host.replaceChildren();
    const panel = el("section", "error-panel");
    panel.append(el("h1", "", title));
    panel.append(el("p", "", message));
    const back = el("a", "btn btn-primary", session ? "返回会议页" : "返回工作台");
    back.href = session
      ? `/meeting.html?id=${encodeURIComponent(session.id)}`
      : "/";
    panel.append(back);
    host.append(panel);
  }

  function renderReportToc() {
    const toc = $("#report-toc-list");
    if (!toc) return;
    toc.replaceChildren();
    [
      ["overview", "评审概述"],
      ["risks", "主要风险清单"],
      ["advice", "优化建议清单"],
      ["votes", "投票汇总"],
      ["conclusion", "评审最终结论"],
    ].forEach(([anchor, label], index) => {
      const item = el("li");
      const link = el("a");
      link.href = `#${anchor}`;
      link.dataset.anchor = anchor;
      link.append(el("span", "", String(index + 1).padStart(2, "0")));
      link.append(document.createTextNode(label));
      item.append(link);
      toc.append(item);
    });
  }

  function reportSection(id, number, title) {
    const sec = el("section", "report-section");
    sec.id = id;
    const heading = el("h2");
    heading.append(el("span", "", String(number).padStart(2, "0")));
    heading.append(document.createTextNode(title));
    sec.append(heading);
    return sec;
  }

  function appendMarkdownBody(parent, text) {
    const body = el("div", "report-body");
    renderMarkdown(body, text || "暂无内容。");
    parent.append(body);
  }

  function renderReportSheet() {
    const sheet = $("#report-sheet");
    const session = reportState.session;
    if (!sheet || !session) return;
    sheet.replaceChildren();

    const cover = el("header", "report-cover");
    cover.append(el("p", "kicker", `需求评审报告 · ${String(session.id).slice(0, 12)}`));
    cover.append(el("h1", "", session.title || "未命名文档"));
    cover.append(stamp(session.verdict, "stamp-sm"));

    const meta = el("dl", "report-meta");
    [
      ["源文件", session.file_name || "—"],
      ["创建时间", parseTime(session.created_at)],
      ["评审轮数", `${session.rounds || 2} 轮`],
      ["参与角色", "4 位评审 + 主席"],
    ].forEach(([term, value]) => {
      const item = el("div");
      item.append(el("dt", "", term), el("dd", "", value));
      meta.append(item);
    });
    cover.append(meta);
    sheet.append(cover);

    const parts = splitReport(session.final_report);

    const overview = reportSection("overview", 1, "评审概述");
    appendMarkdownBody(overview, sectionText(parts.overview));
    sheet.append(overview);

    const risks = reportSection("risks", 2, "主要风险清单");
    appendMarkdownBody(risks, sectionText(parts.risks));
    sheet.append(risks);

    const advice = reportSection("advice", 3, "优化建议清单");
    appendMarkdownBody(advice, sectionText(parts.advice));
    sheet.append(advice);

    sheet.append(renderReportVotes(parts.votes));
    sheet.append(renderReportConclusion(parts.conclusion));

    sheet.append(
      el(
        "footer",
        "report-foot",
        "本报告由四位评审的发言与主席模拟投票生成；最终结论由程序根据 4 张票按固定规则计算并追加，模型不得改写。"
      )
    );
  }

  function renderReportVotes(lines) {
    const sec = reportSection("votes", 4, "投票汇总");
    const votes = [...reportState.votes].sort(
      (left, right) => reviewerRank(left.agent) - reviewerRank(right.agent)
    );

    if (votes.length) {
      const table = el("table", "report-vote-table");
      const thead = el("thead");
      const headRow = el("tr");
      ["专家", "投票", "理由"].forEach((label) => headRow.append(el("th", "", label)));
      thead.append(headRow);
      table.append(thead);

      const tbody = el("tbody");
      votes.forEach((vote) => {
        const agent = AGENTS[vote.agent] || {
          name: vote.agent_name || vote.agent,
          short: "评",
          color: "#191713",
        };
        const row = el("tr");

        const expert = el("td");
        const wrap = el("div", "vote-expert");
        wrap.append(avatar(agent));
        wrap.append(el("strong", "", vote.agent_name || agent.name));
        expert.append(wrap);
        row.append(expert);

        const voteCell = el("td");
        voteCell.append(verdictChip(vote.vote));
        row.append(voteCell);

        row.append(el("td", "vote-reason", vote.reason || "—"));
        tbody.append(row);
      });
      table.append(tbody);
      sec.append(table);
      sec.append(tallyLine(votes, "report-tally-note"));
    }

    const text = sectionText(lines);
    const disagreement = labeledLine(text, "主要分歧");
    if (disagreement) {
      const note = el("p", "disagreement");
      note.append(el("strong", "", "主要分歧："));
      note.append(document.createTextNode(disagreement));
      sec.append(note);
    }

    const remainder = withoutTables(text)
      .split("\n")
      .filter((line) => {
        const trimmed = line.trim();
        if (!trimmed) return false;
        if (/^[-*]?\s*主要分歧[：:]/.test(trimmed)) return false;
        if (/^[-*]?\s*(通过|有条件通过|不通过).*票/.test(trimmed)) return false;
        return true;
      })
      .join("\n")
      .trim();

    if (remainder) appendMarkdownBody(sec, remainder);
    if (!votes.length && !disagreement && !remainder) {
      sec.append(el("p", "muted", "暂无投票记录。"));
    }
    return sec;
  }

  function renderReportConclusion(lines) {
    const sec = reportSection("conclusion", 5, "评审最终结论");
    const session = reportState.session;
    const text = sectionText(lines);
    const parsed = parseConclusion(text);

    const block = el("div", `conclusion-block is-${toneOf(session.verdict)}`);
    const head = el("div", "conclusion-head");
    head.append(el("h3", "", session.verdict || "未生成结论"));
    head.append(stamp(session.verdict, "stamp-sm"));
    block.append(head);

    block.append(
      el(
        "p",
        "conclusion-basis",
        parsed.basis || "结论由程序根据 4 张票按固定规则计算，模型不得改写。"
      )
    );

    if (parsed.todos || parsed.next) {
      const grid = el("div", "conclusion-grid");
      const todos = el("div");
      todos.append(el("h4", "", "待确认事项"));
      const list = el("ul");
      String(parsed.todos || "详见报告中列出的待确认问题。")
        .split(/[；;]\s*/)
        .filter(Boolean)
        .forEach((item) => list.append(el("li", "", item)));
      todos.append(list);
      const next = el("div");
      next.append(el("h4", "", "下一步行动"));
      next.append(el("p", "next-step", parsed.next || "修订需求后重新提交评审。"));
      grid.append(todos, next);
      block.append(grid);
    } else {
      appendMarkdownBody(block, text);
    }

    sec.append(block);
    return sec;
  }

  function initTocSpy() {
    const links = $$(".report-toc a");
    if (!links.length || !("IntersectionObserver" in window)) return;
    links[0].classList.add("is-active");
    const byId = new Map(links.map((link) => [link.dataset.anchor, link]));
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          links.forEach((link) => link.classList.remove("is-active"));
          const active = byId.get(entry.target.id);
          if (active) active.classList.add("is-active");
        });
      },
      { rootMargin: "-18% 0px -68% 0px", threshold: 0 }
    );
    $$(".report-section").forEach((section) => observer.observe(section));
  }

  /* ---------- 启动 ---------- */

  function init() {
    const page = document.body.dataset.page;
    if (page === "home") initHome();
    else if (page === "meeting") initMeeting();
    else if (page === "report") initReport();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();

/* 需求评审会 · UI 原型交互
   全部数据来自 assets/data.js；页面间通过 index.html / meeting.html / report.html 跳转 */

(function () {
  "use strict";

  const DATA = window.REVIEW_DATA;
  const AGENTS = DATA.agents;
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  const STATUS = {
    pending: { label: "待评审", cls: "status-pending", tone: "pending" },
    running: { label: "评审中", cls: "status-running", tone: "running" },
    done: { label: "已完成", cls: "status-done", tone: "pass" },
    failed: { label: "评审失败", cls: "status-failed", tone: "reject" }
  };

  const VERDICT_TONE = {
    "通过": "pass",
    "有条件通过": "conditional",
    "不通过": "reject"
  };

  const ROUND_LABELS = {
    1: { title: "第一轮", note: "依次陈述" },
    2: { title: "第二轮", note: "交叉辩论" }
  };

  const STAGES = [
    { label: "上传文档", note: "创建评审会话" },
    { label: "依次陈述", note: "4 位评审 · 固定顺序" },
    { label: "交叉辩论", note: "最多 1 轮" },
    { label: "主席汇总与投票", note: "4 张模拟票" },
    { label: "输出报告", note: "程序计算结论" }
  ];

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
      plus: ["M12 5v14", "M5 12h14"]
    };
    (paths[name] || paths.file).forEach((d) => {
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", d);
      svg.append(path);
    });
    return svg;
  }

  function parseTime(iso) {
    if (!iso) return "—";
    return iso.slice(0, 16).replace("T", " ");
  }

  function shortTime(iso) {
    if (!iso) return "—";
    return iso.slice(5, 16).replace("T", " ");
  }

  function statusOf(session) {
    return STATUS[session.status] || STATUS.pending;
  }

  function toneOf(verdict) {
    return VERDICT_TONE[verdict] || "pending";
  }

  function tally(votes) {
    const counts = { pass: 0, conditional: 0, reject: 0 };
    (votes || []).forEach((v) => {
      if (v.vote === "通过") counts.pass += 1;
      else if (v.vote === "有条件通过") counts.conditional += 1;
      else if (v.vote === "不通过") counts.reject += 1;
    });
    return counts;
  }

  function tallyLine(votes, className) {
    const c = tally(votes);
    const list = el("ul", className || "tally-line");
    [
      ["pass", "通过", c.pass],
      ["conditional", "有条件通过", c.conditional],
      ["reject", "不通过", c.reject]
    ].forEach(([tone, label, count]) => {
      const li = el("li", `tally-${tone}`);
      li.append(el("i"));
      li.append(el("span", "tally-label", label));
      li.append(el("b", "tally-count", count));
      li.append(el("span", "tally-unit", "票"));
      list.append(li);
    });
    return list;
  }

  function voteBar(votes, className) {
    const c = tally(votes);
    const total = c.pass + c.conditional + c.reject || 1;
    const bar = el("div", `vote-bar${className ? " " + className : ""}`);
    bar.setAttribute("aria-hidden", "true");
    [
      ["pass", c.pass],
      ["conditional", c.conditional],
      ["reject", c.reject]
    ].forEach(([tone, count]) => {
      if (!count) return;
      const seg = el("span", `vote-bar-seg tone-${tone}`);
      seg.style.setProperty("--w", `${(count / total) * 100}%`);
      bar.append(seg);
    });
    return bar;
  }

  function avatar(agent, cls) {
    const box = el("span", `avatar ${cls || ""}`.trim());
    box.style.color = agent.color;
    const inner = el("span", "", agent.short);
    box.append(inner);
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
      const span = el("span", "verdict-chip tone-pending", "—");
      return span;
    }
    return el("span", `verdict-chip tone-${toneOf(verdict)}`, verdict);
  }

  function stamp(verdict, size) {
    const tone = toneOf(verdict);
    const box = el("div", `stamp tone-${tone}${size ? " " + size : ""}`);
    const main = el("div", "stamp-main");
    stampLines(verdict).forEach((line) => main.append(el("span", "", line)));
    box.append(main, el("div", "stamp-label", "评审结论"));
    return box;
  }

  function stampLines(verdict) {
    if (verdict === "有条件通过") return ["有条件", "通过"];
    return [verdict];
  }

  function showToast(message) {
    const toast = $("#toast");
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add("is-visible");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => toast.classList.remove("is-visible"), 3200);
  }

  function getSession(id) {
    if (id === "demo-new") {
      let file = null;
      try {
        file = JSON.parse(sessionStorage.getItem("reviewDemoFile") || "null");
      } catch (err) {
        file = null;
      }
      const name = file && file.name ? file.name : "新建需求文档.md";
      const now = new Date();
      const iso = now.toISOString();
      const fallbackDoc =
        "（原型演示文档）\n\n这是由上传入口创建的演示会话。点击“开始评审”会播放一段进度动画，随后打开已完成示例会话，用于展示评审结果页面。\n\n真实系统中，这里会显示上传的需求正文。";
      return {
        id: "demo-new",
        title: name.replace(/\.[^.]+$/, "") || "新建需求文档",
        file_name: name,
        status: "pending",
        verdict: null,
        rounds: 2,
        created_at: iso,
        duration: "—",
        document: (file && file.text) || fallbackDoc,
        messages: [],
        votes: [],
        report: null
      };
    }
    return DATA.sessions.find((s) => s.id === id) || null;
  }

  function pageId() {
    const params = new URLSearchParams(window.location.search);
    return params.get("id");
  }

  /* ---------- 导出 ---------- */

  function messageToMarkdown(m) {
    const name = AGENTS[m.agent].name;
    const lines = [`### 第 ${m.round} 轮 · ${name}`, ""];
    if (m.kind === "statement") {
      lines.push(`**总体判断**：${m.judge}`, "");
      if (m.points && m.points.length) {
        lines.push("**主要问题**", "");
        m.points.forEach((p) => lines.push(`- ${p}`));
        lines.push("");
      }
      if (m.advice && m.advice.length) {
        lines.push("**修改建议**", "");
        m.advice.forEach((p) => lines.push(`- ${p}`));
        lines.push("");
      }
      if (m.pending && m.pending.length) {
        lines.push("**待确认问题**", "");
        m.pending.forEach((p) => lines.push(`- ${p}`));
        lines.push("");
      }
    } else {
      lines.push(`**认同的意见**：${m.agree}`, "");
      lines.push(`**不同意的意见**：${m.disagree}`, "");
      lines.push(`**他人遗漏的问题**：${m.missing}`, "");
      lines.push(`**最终立场**：${m.stance}`, "");
    }
    return lines.join("\n");
  }

  function buildMarkdown(session) {
    const c = tally(session.votes);
    const lines = [];
    lines.push(`# 需求评审报告：${session.title}`, "");
    lines.push(`- 会话 ID：${session.id}`);
    lines.push(`- 源文件：${session.file_name}`);
    lines.push(`- 创建时间：${parseTime(session.created_at)}`);
    lines.push(`- 评审轮数：${session.rounds}`);
    lines.push("- 参与角色：产品经理、系统架构师、测试工程师、用户体验设计师");
    lines.push(`- 最终结论：${session.verdict || "未生成"}`, "");
    lines.push("## 最终结论", "");
    lines.push(`**最终结论：${session.verdict}**`, "");
    lines.push(`通过 ${c.pass} 票 / 有条件通过 ${c.conditional} 票 / 不通过 ${c.reject} 票`, "");
    lines.push("结论由程序根据 4 张票按固定规则计算，模型不得改写。", "");
    lines.push("## 投票汇总", "");
    lines.push("| 专家 | 投票 | 理由 |");
    lines.push("| --- | --- | --- |");
    session.votes.forEach((v) => {
      const reason = String(v.reason).replace(/\|/g, "\\|").replace(/\n/g, "<br>");
      lines.push(`| ${AGENTS[v.agent].name} | ${v.vote} | ${reason} |`);
    });
    lines.push("");
    lines.push("## 各轮发言", "");
    session.messages.forEach((m) => lines.push(messageToMarkdown(m), ""));
    lines.push("## 最终报告", "");
    const report = session.report;
    lines.push("### 评审概述", "");
    report.overview.forEach((p) => lines.push(p, ""));
    lines.push("**主要共识**", "");
    report.consensus.forEach((p) => lines.push(`- ${p}`));
    lines.push("", "### 主要风险清单", "");
    report.risks.forEach((r, i) => {
      lines.push(`${i + 1}. **${r.title}**（${r.by}，依据：${r.basis}）`, `   ${r.desc}`);
    });
    lines.push("", "### 优化建议清单", "");
    report.advice.forEach((a, i) => {
      lines.push(`${i + 1}. **${a.title}**（对应${a.mapsTo}）`, `   ${a.body}`);
    });
    lines.push("", "### 投票汇总", "");
    lines.push(`通过 ${c.pass} 票 / 有条件通过 ${c.conditional} 票 / 不通过 ${c.reject} 票`, "");
    lines.push(`主要分歧：${report.disagreement}`, "");
    lines.push("### 评审最终结论", "");
    lines.push(`**最终结论：${report.final.verdict}**`, "");
    lines.push(report.final.basis, "");
    lines.push("**待确认事项**", "");
    report.final.todos.forEach((t) => lines.push(`- ${t}`));
    lines.push("", `**下一步行动**：${report.final.next}`, "");
    lines.push("## 待确认事项与下一步行动", "");
    lines.push("详见最终报告的对应章节；如需调整，请重新上传修订版文档发起评审。", "");
    return lines.join("\n");
  }

  function downloadMarkdown(session) {
    if (!session || !session.report) {
      showToast("该会话尚未生成报告，暂时无法导出。");
      return;
    }
    const blob = new Blob([buildMarkdown(session)], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `review_${session.id}.md`;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    showToast("已导出 Markdown 报告。");
  }

  /* ---------- 首页 ---------- */

  function initHome() {
    const featured = DATA.sessions.find((s) => s.status === "done") || DATA.sessions[0];
    renderLastRecord(featured);
    renderLedger("all");
    initFilters();
    initUpload();
  }

  function renderLastRecord(session) {
    const host = $("#last-record");
    if (!host || !session) return;
    host.replaceChildren();

    const head = el("div", "record-head");
    head.append(el("span", "", "最近一次评审"), el("span", "record-date", shortTime(session.created_at)));
    host.append(head);
    host.append(el("h2", "", session.title));
    host.append(el("p", "record-meta", `${session.rounds} 轮评审 · ${session.votes.length} 张模拟票 · ${session.duration}`));
    host.append(voteBar(session.votes, "record-bar"));

    const verdict = el("div", "record-verdict");
    verdict.append(stamp(session.verdict, "stamp-sm"));

    const side = el("div", "record-tally");
    side.append(tallyLine(session.votes));
    const link = el("a", "text-link", "查看会议记录");
    link.href = `meeting.html?id=${encodeURIComponent(session.id)}`;
    side.append(link);
    verdict.append(side);
    host.append(verdict);
  }

  function renderLedger(filter) {
    const body = $("#ledger-body");
    if (!body) return;
    body.replaceChildren();

    const sessions = DATA.sessions.filter((s) => {
      if (filter === "all") return true;
      if (filter === "running") return s.status === "running" || s.status === "pending";
      return s.status === filter;
    });

    if (!sessions.length) {
      const tr = el("tr");
      const td = el("td", "ledger-empty", "该分组暂无评审记录。");
      td.colSpan = 5;
      tr.append(td);
      body.append(tr);
      return;
    }

    sessions.forEach((session) => {
      const tr = el("tr");

      const titleCell = el("td");
      const link = el("a", "ledger-title", session.title);
      link.href = `meeting.html?id=${encodeURIComponent(session.id)}`;
      titleCell.append(link);
      tr.append(titleCell);

      const fileCell = el("td", "ledger-cell-file", session.file_name);
      tr.append(fileCell);

      const statusCell = el("td");
      statusCell.append(statusChip(session));
      tr.append(statusCell);

      const verdictCell = el("td");
      verdictCell.append(verdictChip(session.verdict));
      tr.append(verdictCell);

      const timeCell = el("td", "ledger-time", shortTime(session.created_at));
      tr.append(timeCell);

      body.append(tr);
    });
  }

  function initFilters() {
    $$(".filter").forEach((button) => {
      button.addEventListener("click", () => {
        $$(".filter").forEach((b) => {
          b.classList.toggle("is-active", b === button);
          b.setAttribute("aria-pressed", b === button ? "true" : "false");
        });
        renderLedger(button.dataset.filter || "all");
      });
    });

    const total = DATA.sessions.length;
    const done = DATA.sessions.filter((s) => s.status === "done").length;
    const live = DATA.sessions.filter((s) => s.status === "running" || s.status === "pending").length;
    const failed = DATA.sessions.filter((s) => s.status === "failed").length;
    const labels = { all: `全部 ${total}`, done: `已完成 ${done}`, running: `进行中 ${live}`, failed: `失败 ${failed}` };
    $$(".filter").forEach((button) => {
      const key = button.dataset.filter || "all";
      button.textContent = labels[key] || button.textContent;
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
    if (!input || !zone) return;

    let current = null;

    async function setFile(file) {
      if (!file) return;
      const okExt = /\.(md|markdown|txt)$/i.test(file.name);
      if (!okExt) {
        showToast("仅支持 .md、.markdown、.txt 文件。");
        resetFile();
        return;
      }
      if (file.size > 2 * 1024 * 1024) {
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
        if (text.length > 30000) {
          showToast(`正文 ${text.length} 字符，超过 30000 字符上限，请拆分文档。`);
          resetFile();
          return;
        }
        current = { file, text };
        nameEl.textContent = file.name;
        sizeEl.textContent = `${(file.size / 1024).toFixed(1)} KB · ${text.length} 字符 · UTF-8`;
        row.hidden = false;
        submit.disabled = false;
      } catch (err) {
        showToast("读取文件失败，请重试。");
        resetFile();
      } finally {
        submit.textContent = "创建评审会话";
      }
    }

    function resetFile() {
      current = null;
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

    input.addEventListener("change", () => setFile(input.files[0]));
    clear.addEventListener("click", resetFile);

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

    submit.addEventListener("click", () => {
      if (!current) return;
      sessionStorage.setItem(
        "reviewDemoFile",
        JSON.stringify({ name: current.file.name, size: current.file.size, text: current.text })
      );
      submit.disabled = true;
      submit.textContent = "正在创建会话…";
      showToast("原型演示：已创建本地模拟会话。");
      setTimeout(() => {
        window.location.href = "meeting.html?id=demo-new";
      }, 500);
    });
  }

  /* ---------- 会议页 ---------- */

  function initMeeting() {
    const id = pageId();
    const session = getSession(id || "rv-2026-0412");
    const host = $("#meeting-content");
    if (!host) return;

    if (!session) {
      host.replaceChildren();
      host.classList.remove("meeting-layout");
      const panel = el("section", "error-panel");
      panel.append(el("h1", "", "找不到这场评审"));
      panel.append(el("p", "", "会话可能已被删除，或链接中的会话编号不正确。"));
      const back = el("a", "btn btn-primary", "返回评审记录");
      back.href = "index.html#ledger";
      panel.append(back);
      host.append(panel);
      return;
    }

    document.title = `${session.title} · 需求评审会`;
    const params = new URLSearchParams(window.location.search);
    if (params.get("from") === "demo") {
      setTimeout(() => showToast("原型演示：已打开示例评审结果。"), 400);
    }

    renderMeetingHeader(session);
    renderMeetingBody(session);
  }

  function renderMeetingHeader(session) {
    const title = $("#meeting-title");
    const kicker = $("#meeting-kicker");
    const meta = $("#meeting-meta");
    const actions = $("#meeting-actions");
    if (!title) return;

    title.textContent = session.title;
    kicker.textContent = `评审会议 · ${session.id}`;
    meta.replaceChildren();

    const items = [
      session.file_name,
      `${session.rounds} 轮评审`,
      parseTime(session.created_at),
      session.duration
    ].filter((text) => text && text !== "—");
    items.forEach((text, index) => {
      if (index) meta.append(el("span", "meta-divider"));
      meta.append(el("span", "", text));
    });
    meta.append(el("span", "meta-divider"));
    meta.append(statusChip(session));

    actions.replaceChildren();
    if (session.status === "done") {
      const report = el("a", "btn btn-primary", "阅读完整报告");
      report.href = `report.html?id=${encodeURIComponent(session.id)}`;
      actions.append(report);
      const exportBtn = el("button", "btn btn-ghost", "导出 Markdown");
      exportBtn.type = "button";
      exportBtn.append(svgIcon("download"));
      exportBtn.addEventListener("click", () => downloadMarkdown(session));
      actions.append(exportBtn);
    } else if (session.status === "running") {
      const refresh = el("button", "btn btn-ghost", "刷新状态");
      refresh.type = "button";
      refresh.addEventListener("click", () => {
        showToast("原型演示：评审仍在进行中。");
      });
      actions.append(refresh);
    } else {
      const rules = el("a", "btn btn-ghost", "查看评审规则");
      rules.href = "index.html#flow";
      actions.append(rules);
    }
  }

  function simulateStart(session) {
    showToast("原型演示：正在播放评审进度，随后打开示例结果。");
    sessionStorage.setItem("reviewDemoRunning", "1");
    setTimeout(() => {
      window.location.href = "meeting.html?id=rv-2026-0412&from=demo";
    }, 900);
  }

  function renderMeetingBody(session) {
    const host = $("#meeting-content");
    host.replaceChildren();
    host.append(renderAgendaRail(session));
    host.append(renderMeetingMain(session));
  }

  function stageState(session, index) {
    if (session.status === "done") return "done";
    if (session.status === "running") {
      const active = (session.stage || 2) - 1;
      if (index < active) return "done";
      if (index === active) return "active";
      return "pending";
    }
    if (session.status === "failed") {
      if (index === 0) return "done";
      if (index === 1) return "failed";
      return "pending";
    }
    if (index === 0) return "done";
    if (index === 1) return "active";
    return "pending";
  }

  function renderAgendaRail(session) {
    const rail = el("aside", "agenda-rail");

    const agendaBlock = el("div", "rail-block");
    agendaBlock.append(el("h2", "", "会议议程"));
    const agenda = el("ol", "agenda");
    STAGES.forEach((stage, index) => {
      const state = stageState(session, index);
      const li = el("li", `is-${state}`);
      li.append(el("span", "dot", String(index + 1)));
      const copy = el("div");
      copy.append(el("strong", "", stage.label));
      copy.append(el("small", "", stage.note));
      li.append(copy);
      agenda.append(li);
    });
    agendaBlock.append(agenda);
    rail.append(agendaBlock);

    const peopleBlock = el("div", "rail-block");
    peopleBlock.append(el("h2", "", "参会角色"));
    const people = el("ul", "rail-people");
    ["product", "architect", "tester", "ux", "moderator"].forEach((key) => {
      const agent = AGENTS[key];
      const li = el("li");
      li.append(avatar(agent));
      const copy = el("div");
      copy.append(el("span", "person-name", agent.name));
      copy.append(el("span", "person-duty", agent.duty));
      li.append(copy);
      people.append(li);
    });
    peopleBlock.append(people);
    rail.append(peopleBlock);

    const factsBlock = el("div", "rail-block");
    factsBlock.append(el("h2", "", "会议信息"));
    const facts = el("dl", "facts");
    const rows = [
      ["源文件", session.file_name],
      ["评审轮数", `${session.rounds} 轮`],
      ["已用时长", session.duration || "—"],
      ["模拟票", session.votes.length ? `${session.votes.length} 张` : "未生成"]
    ];
    rows.forEach(([term, value]) => {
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

  function renderMeetingMain(session) {
    const main = el("div", "meeting-main");

    if (session.status === "done") {
      main.append(renderVerdictPanel(session));
      main.append(renderDesk(session));
      main.append(renderDocumentSection(session));
      main.append(renderTranscriptSection(session));
      main.append(renderVotesSection(session));
      main.append(renderReportPreview(session));
    } else if (session.status === "running") {
      main.append(renderRunningPanel(session));
      main.append(renderDesk(session));
      main.append(renderDocumentSection(session));
      main.append(renderSkeletonTranscript());
    } else if (session.status === "failed") {
      main.append(renderStatePanel(session));
      main.append(renderDesk(session));
      main.append(renderDocumentSection(session));
    } else {
      main.append(renderStatePanel(session));
      main.append(renderDesk(session));
      main.append(renderDocumentSection(session));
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

  function renderVerdictPanel(session) {
    const tone = toneOf(session.verdict);
    const sec = el("section", `verdict-panel is-${tone}`);
    const copy = el("div", "verdict-copy");
    copy.append(el("p", "verdict-kicker", "程序计算结论"));
    copy.append(el("h2", "", session.verdict));
    const c = tally(session.votes);
    copy.append(
      el(
        "p",
        "",
        `主席模拟 4 位专家投票，程序按固定规则计算：不通过 ${c.reject} 票、有条件通过 ${c.conditional} 票、通过 ${c.pass} 票。`
      )
    );
    copy.append(tallyLine(session.votes, "verdict-tally"));
    copy.append(voteBar(session.votes, "verdict-bar"));
    sec.append(copy, stamp(session.verdict, "stamp-lg"));
    return sec;
  }

  function agentSummary(session, key) {
    if (key === "moderator") {
      if (session.status === "done" && session.report) {
        return `汇总 ${session.report.risks.length} 项风险，形成 4 张模拟票。`;
      }
      if (session.status === "running") return "等待评审发言完成后汇总。";
      if (session.status === "failed") return "本轮评审未完成，报告未生成。";
      return "评审开始后汇总问题并模拟投票。";
    }
    const own = session.messages.filter((m) => m.agent === key);
    if (own.length) {
      const last = own[own.length - 1];
      return last.stance || last.judge || AGENTS[key].summary;
    }
    if (session.status === "running") return "正在陈述…";
    if (session.status === "failed") return "本轮未完成发言。";
    return "等待开始评审。";
  }

  function renderDesk(session) {
    const sec = section("评审席", "四位评审按固定顺序发言，主席在最后汇总。");
    const desk = el("div", "desk");
    ["product", "architect", "tester", "ux", "moderator"].forEach((key, index) => {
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

      card.append(el("p", "placard-summary", agentSummary(session, key)));
      card.append(el("span", "placard-stance", key === "moderator" ? "汇总角色" : "模拟票 · 1 张"));
      desk.append(card);
    });
    sec.append(desk);
    return sec;
  }

  function renderDocumentSection(session) {
    const sec = section("需求文档", "上传原文，仅以文本展示。");
    const details = el("details", "doc-details");
    const summary = el("summary");
    const fileWrap = el("span", "doc-file");
    fileWrap.append(svgIcon("file"));
    fileWrap.append(el("span", "doc-file-name", session.file_name));
    summary.append(fileWrap);
    details.append(summary);
    details.append(el("pre", "doc-body", session.document || "暂无文档内容。"));
    sec.append(details);
    return sec;
  }

  function renderMessage(message, order) {
    const entry = el("article", "entry");
    const agent = AGENTS[message.agent];
    entry.style.setProperty("--agent-color", agent.color);
    const avatarWrap = el("div", "entry-avatar");
    avatarWrap.append(avatar(agent));
    entry.append(avatarWrap);

    const body = el("div", "entry-body");
    const head = el("div", "entry-head");
    head.append(el("span", "entry-name", agent.name));
    head.append(el("span", "entry-duty", agent.duty));
    head.append(el("span", "entry-order", `顺序 ${String(order).padStart(2, "0")}`));
    body.append(head);

    const speech = el("div", "speech");
    if (message.kind === "statement") {
      appendBlock(speech, "总体判断", message.judge);
      appendListBlock(speech, "主要问题", message.points);
      appendListBlock(speech, "修改建议", message.advice);
      appendListBlock(speech, "待确认问题", message.pending);
    } else {
      appendBlock(speech, "认同的意见", message.agree);
      appendBlock(speech, "不同意的意见", message.disagree);
      appendBlock(speech, "他人遗漏的问题", message.missing);
      const stance = el("div");
      stance.append(el("span", "speech-label", "最终立场"));
      stance.append(el("p", "stance", message.stance));
      speech.append(stance);
    }
    body.append(speech);
    entry.append(body);
    return entry;
  }

  function appendBlock(parent, label, text) {
    if (!text) return;
    const block = el("div");
    block.append(el("span", "speech-label", label));
    block.append(el("p", "", text));
    parent.append(block);
  }

  function appendListBlock(parent, label, items) {
    if (!items || !items.length) return;
    const block = el("div");
    block.append(el("span", "speech-label", label));
    const list = el("ul");
    items.forEach((item) => list.append(el("li", "", item)));
    block.append(list);
    parent.append(block);
  }

  function renderTranscriptSection(session) {
    const sec = section("轮次发言", "每位评审都能看到此前全部发言。");
    const rounds = Array.from(new Set(session.messages.map((m) => m.round))).sort((a, b) => a - b);

    const tabs = el("div", "round-tabs");
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-label", "轮次切换");
    const hint = el("span", "round-hint", "固定顺序：产品经理 → 架构师 → 测试工程师 → 用户体验设计师");
    tabs.append(hint);

    const list = el("div", "transcript");
    list.setAttribute("role", "tabpanel");

    let active = rounds.length ? rounds[rounds.length - 1] : 1;

    function paint() {
      list.replaceChildren();
      session.messages
        .filter((m) => m.round === active)
        .forEach((m, index) => {
          const node = renderMessage(m, index + 1);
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

  function renderVotesSection(session) {
    const sec = section("模拟投票", "四张票由主席生成，理由必须来自该专家的实际立场。");
    const summary = tallyLine(session.votes, "tally-summary");
    sec.append(summary);

    const table = el("table", "vote-table");
    const thead = el("thead");
    const headRow = el("tr");
    ["专家", "投票", "理由"].forEach((label) => headRow.append(el("th", "", label)));
    thead.append(headRow);
    table.append(thead);

    const tbody = el("tbody");
    session.votes.forEach((vote) => {
      const agent = AGENTS[vote.agent];
      const tr = el("tr");

      const expert = el("td");
      const wrap = el("div", "vote-expert");
      wrap.append(avatar(agent));
      wrap.append(el("strong", "", agent.name));
      expert.append(wrap);
      tr.append(expert);

      const voteCell = el("td");
      voteCell.append(verdictChip(vote.vote));
      tr.append(voteCell);

      tr.append(el("td", "vote-reason", vote.reason));
      tbody.append(tr);
    });
    table.append(tbody);
    sec.append(table);
    return sec;
  }

  function renderReportPreview(session) {
    const sec = section("最终报告");
    const preview = el("div", "report-preview");
    const report = session.report;
    if (!report) {
      preview.append(el("p", "muted", "尚未生成报告。"));
      sec.append(preview);
      return sec;
    }

    preview.append(el("h3", "", "评审概述"));
    preview.append(el("p", "", report.overview[0]));
    preview.append(el("h3", "", "主要共识"));
    const list = el("ul");
    report.consensus.forEach((item) => list.append(el("li", "", item)));
    preview.append(list);

    const foot = el("div", "report-preview-foot");
    foot.append(el("span", "", "完整报告包含风险清单、优化建议、投票汇总与最终结论。"));
    const link = el("a", "text-link", "阅读完整报告");
    link.href = `report.html?id=${encodeURIComponent(session.id)}`;
    foot.append(link);
    preview.append(foot);
    sec.append(preview);
    return sec;
  }

  function renderRunningPanel(session) {
    const panel = el("section", "state-panel");
    panel.append(el("p", "kicker", "评审进行中"));
    panel.append(el("h2", "", "四位评审正在依次陈述"));
    panel.append(
      el(
        "p",
        "",
        `已用时 ${session.duration.replace("进行中 ", "")}。发言完成后，主席将汇总问题、模拟四位专家投票并输出报告。`
      )
    );
    const actions = el("div", "state-actions");
    actions.append(statusChip(session));
    const dots = el("span", "live-dots");
    dots.append(el("i"), el("i"), el("i"));
    actions.append(dots);
    panel.append(actions);
    return panel;
  }

  function renderStatePanel(session) {
    const failed = session.status === "failed";
    const panel = el("section", `state-panel ${failed ? "is-failed" : "is-pending"}`);
    panel.append(el("p", "kicker", failed ? "评审失败" : "待评审"));
    panel.append(el("h2", "", failed ? "本次评审没有完成" : "这份需求还没有开始评审"));
    panel.append(
      el(
        "p",
        "",
        failed
          ? session.failure_reason || "模型调用失败，本次评审已清理半成品，可重新评审。"
          : "开始后将依次进行四位评审的陈述与辩论，再由主席汇总问题、模拟四位专家投票并输出报告。"
      )
    );
    const actions = el("div", "state-actions");
    if (!failed) {
      const select = el("select", "rounds-select");
      select.setAttribute("aria-label", "评审轮数");
      const opt2 = el("option", "", "2 轮（陈述 + 辩论）");
      opt2.value = "2";
      const opt1 = el("option", "", "1 轮（仅陈述）");
      opt1.value = "1";
      select.append(opt2, opt1);
      actions.append(select);
    }
    const start = el("button", "btn btn-primary", failed ? "重新评审" : "开始评审");
    start.type = "button";
    start.addEventListener("click", () => simulateStart(session));
    actions.append(start);
    panel.append(actions);
    panel.append(el("p", "fineprint", "原型演示：点击后会播放进度提示，并打开已完成的示例评审。"));
    return panel;
  }

  function renderSkeletonTranscript() {
    const sec = section("轮次发言", "评审完成后展示完整发言。");
    const list = el("div", "transcript");
    for (let i = 0; i < 3; i += 1) {
      const entry = el("article", "entry");
      const avatarWrap = el("div", "entry-avatar");
      const skelAvatar = el("span", "avatar skeleton");
      skelAvatar.style.color = "var(--line)";
      avatarWrap.append(skelAvatar);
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

  /* ---------- 报告页 ---------- */

  function initReport() {
    const id = pageId();
    const session = getSession(id || "rv-2026-0412");
    const host = $("#report-content");
    if (!host) return;

    if (!session || !session.report) {
      host.replaceChildren();
      host.classList.remove("report-layout");
      const panel = el("section", "error-panel");
      panel.append(el("h1", "", "报告尚未生成"));
      panel.append(el("p", "", "这场评审还没有完成，或报告已被清理。请回到会议页查看当前状态。"));
      const back = el("a", "btn btn-primary", "返回会议页");
      back.href = session ? `meeting.html?id=${encodeURIComponent(session.id)}` : "index.html#ledger";
      panel.append(back);
      host.append(panel);
      return;
    }

    document.title = `${session.title} · 评审报告`;
    renderReportHeader(session);
    renderReportToc(session);
    renderReportSheet(session);
    initReportActions(session);
    initTocSpy();
  }

  function renderReportHeader(session) {
    const title = $("#report-title");
    if (title) title.textContent = `${session.title} · 评审报告`;
    const back = $("#report-back");
    if (back) back.href = `meeting.html?id=${encodeURIComponent(session.id)}`;
  }

  function renderReportToc(session) {
    const toc = $("#report-toc-list");
    if (!toc) return;
    toc.replaceChildren();
    [
      ["overview", "评审概述"],
      ["risks", "主要风险清单"],
      ["advice", "优化建议清单"],
      ["votes", "投票汇总"],
      ["conclusion", "评审最终结论"]
    ].forEach(([anchor, label], index) => {
      const li = el("li");
      const link = el("a");
      link.href = `#${anchor}`;
      link.dataset.anchor = anchor;
      link.append(el("span", "", String(index + 1).padStart(2, "0")));
      link.append(document.createTextNode(label));
      li.append(link);
      toc.append(li);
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

  function renderReportSheet(session) {
    const sheet = $("#report-sheet");
    if (!sheet) return;
    const report = session.report;
    sheet.replaceChildren();

    const cover = el("header", "report-cover");
    cover.append(el("p", "kicker", `需求评审报告 · ${session.id}`));
    cover.append(el("h1", "", session.title));
    cover.append(stamp(session.verdict, "stamp-sm"));

    const meta = el("dl", "report-meta");
    [
      ["源文件", session.file_name],
      ["创建时间", parseTime(session.created_at)],
      ["评审轮数", `${session.rounds} 轮`],
      ["参与角色", "4 位评审 + 主席"]
    ].forEach(([term, value]) => {
      const item = el("div");
      item.append(el("dt", "", term), el("dd", "", value));
      meta.append(item);
    });
    cover.append(meta);
    sheet.append(cover);

    const overview = reportSection("overview", 1, "评审概述");
    const overviewBody = el("div", "report-body");
    report.overview.forEach((p) => overviewBody.append(el("p", "", p)));
    const consensusTitle = el("h3", "", "主要共识");
    overviewBody.append(consensusTitle);
    const consensus = el("ul");
    report.consensus.forEach((item) => consensus.append(el("li", "", item)));
    overviewBody.append(consensus);
    overview.append(overviewBody);
    sheet.append(overview);

    const risks = reportSection("risks", 2, "主要风险清单");
    const riskList = el("ol", "risk-list");
    report.risks.forEach((risk, index) => {
      const li = el("li");
      li.append(el("span", "risk-num", String(index + 1).padStart(2, "0")));
      const body = el("div");
      body.append(el("div", "risk-title", risk.title));
      const metaLine = el("p", "risk-meta");
      metaLine.append(el("span", "", `提出者：${risk.by}`));
      metaLine.append(el("span", "", `依据：${risk.basis}`));
      body.append(metaLine);
      body.append(el("p", "risk-desc", risk.desc));
      li.append(body);
      riskList.append(li);
    });
    risks.append(riskList);
    sheet.append(risks);

    const advice = reportSection("advice", 3, "优化建议清单");
    const adviceList = el("ol", "advice-list");
    report.advice.forEach((item, index) => {
      const li = el("li");
      li.append(el("span", "advice-mark", String(index + 1).padStart(2, "0")));
      const body = el("div");
      const title = el("div", "advice-title");
      title.append(document.createTextNode(item.title));
      title.append(el("span", "advice-tag", `对应${item.mapsTo}`));
      body.append(title);
      body.append(el("p", "", item.body));
      li.append(body);
      adviceList.append(li);
    });
    advice.append(adviceList);
    sheet.append(advice);

    const votes = reportSection("votes", 4, "投票汇总");
    const table = el("table", "report-vote-table");
    const thead = el("thead");
    const headRow = el("tr");
    ["专家", "投票", "理由"].forEach((label) => headRow.append(el("th", "", label)));
    thead.append(headRow);
    table.append(thead);
    const tbody = el("tbody");
    session.votes.forEach((vote) => {
      const agent = AGENTS[vote.agent];
      const tr = el("tr");
      const expert = el("td");
      const wrap = el("div", "vote-expert");
      wrap.append(avatar(agent));
      wrap.append(el("strong", "", agent.name));
      expert.append(wrap);
      tr.append(expert);
      const voteCell = el("td");
      voteCell.append(verdictChip(vote.vote));
      tr.append(voteCell);
      tr.append(el("td", "vote-reason", vote.reason));
      tbody.append(tr);
    });
    table.append(tbody);
    votes.append(table);
    votes.append(tallyLine(session.votes, "report-tally-note"));
    const disagreement = el("p", "disagreement");
    disagreement.append(el("strong", "", "主要分歧："));
    disagreement.append(document.createTextNode(report.disagreement));
    votes.append(disagreement);
    sheet.append(votes);

    const conclusion = reportSection("conclusion", 5, "评审最终结论");
    const block = el("div", `conclusion-block is-${toneOf(report.final.verdict)}`);
    const head = el("div", "conclusion-head");
    head.append(el("h3", "", report.final.verdict));
    head.append(stamp(report.final.verdict, "stamp-sm"));
    block.append(head);
    block.append(el("p", "conclusion-basis", report.final.basis));

    const grid = el("div", "conclusion-grid");
    const todos = el("div");
    todos.append(el("h4", "", "待确认事项"));
    const todoList = el("ul");
    report.final.todos.forEach((item) => todoList.append(el("li", "", item)));
    todos.append(todoList);
    const next = el("div");
    next.append(el("h4", "", "下一步行动"));
    next.append(el("p", "next-step", report.final.next));
    grid.append(todos, next);
    block.append(grid);
    conclusion.append(block);
    sheet.append(conclusion);

    sheet.append(
      el(
        "footer",
        "report-foot",
        "本报告由四位评审的发言与主席模拟投票生成；最终结论由程序根据 4 张票按固定规则计算并追加，模型不得改写。"
      )
    );
  }

  function initReportActions(session) {
    const exportBtn = $("#report-export");
    if (exportBtn) {
      exportBtn.addEventListener("click", () => downloadMarkdown(session));
    }
    const printBtn = $("#report-print");
    if (printBtn) {
      printBtn.addEventListener("click", () => window.print());
    }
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

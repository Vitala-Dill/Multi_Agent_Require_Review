"use strict";

const AGENTS = [
  { key: "product", name: "产品经理", duty: "需求价值与完整性" },
  { key: "architect", name: "系统架构师", duty: "技术可行性与风险" },
  { key: "tester", name: "测试工程师", duty: "可测试性与场景覆盖" },
  { key: "ux", name: "用户体验设计师", duty: "交互与可用性" },
  { key: "moderator", name: "评审主席", duty: "汇总、投票与报告" },
];

const AGENT_NAMES = {};
for (const agent of AGENTS) {
  AGENT_NAMES[agent.key] = agent.name;
}

const REVIEWER_ORDER = ["product", "architect", "tester", "ux"];

const STATUS_META = {
  pending: { label: "待评审", className: "status-pending" },
  running: { label: "评审中", className: "status-running" },
  done: { label: "已完成", className: "status-done" },
  failed: { label: "评审失败", className: "status-failed" },
};

const VERDICT_CLASS = {
  通过: "verdict-pass",
  有条件通过: "verdict-conditional",
  不通过: "verdict-reject",
};

const REVIEW_REQUEST_TIMEOUT_MS = 20 * 60 * 1000;
const REVIEW_POLL_INTERVAL_MS = 5000;

const state = {
  sessions: [],
  currentId: null,
  session: null,
  documentText: "",
  messages: [],
  votes: [],
  selectedRound: null,
  selectedFile: null,
  loadingId: null,
  uploadLoading: false,
  sessionRequest: 0,
  sessionsRequest: 0,
  reviewStartedAt: null,
  reviewTimer: null,
  pollTimer: null,
  polling: false,
};

const $ = (id) => document.getElementById(id);

class ApiError extends Error {
  constructor(status, detail) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined && text !== null) {
    node.textContent = String(text);
  }
  return node;
}

function clear(node) {
  node.replaceChildren();
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes)) {
    return "";
  }
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function formatTime(value) {
  if (!value) {
    return "—";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return String(value);
  }
  return date.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function roundLabel(round) {
  if (round === 1) {
    return "第一轮";
  }
  if (round === 2) {
    return "第二轮";
  }
  return `第 ${round} 轮`;
}

function formatElapsed(milliseconds) {
  const totalSeconds = Math.max(0, Math.floor(milliseconds / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return minutes ? `${minutes} 分 ${seconds} 秒` : `${seconds} 秒`;
}

function stopReviewTimer() {
  if (state.reviewTimer) {
    clearInterval(state.reviewTimer);
    state.reviewTimer = null;
  }
  state.reviewStartedAt = null;
}

function updateReviewTimer() {
  if (!state.session || state.loadingId !== state.session.id || !state.reviewStartedAt) {
    return;
  }
  $("stage-note").textContent =
    `评审请求进行中，已用时 ${formatElapsed(Date.now() - state.reviewStartedAt)}`;
}

function startReviewTimer(sessionId) {
  stopReviewTimer();
  state.reviewStartedAt = Date.now();
  state.loadingId = sessionId;
  updateReviewTimer();
  state.reviewTimer = setInterval(updateReviewTimer, 1000);
}

function stopPolling() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
  state.polling = false;
}

function startPolling(sessionId) {
  if (state.pollTimer) {
    return;
  }
  state.pollTimer = setInterval(async () => {
    if (!state.currentId || state.currentId !== sessionId) {
      stopPolling();
      return;
    }
    if (state.polling) {
      return;
    }
    state.polling = true;
    try {
      await loadSession(sessionId, { silent: true });
      if (!state.session || state.session.status !== "running") {
        stopPolling();
      }
    } finally {
      state.polling = false;
    }
  }, REVIEW_POLL_INTERVAL_MS);
}

function syncPolling() {
  const session = state.session;
  if (
    session &&
    session.status === "running" &&
    !state.loadingId &&
    state.currentId === session.id
  ) {
    startPolling(session.id);
  } else {
    stopPolling();
  }
}

function summary(text, maxLength = 90) {
  const normalized = String(text || "").replace(/\s+/g, " ").trim();
  if (!normalized) {
    return "";
  }
  return normalized.length > maxLength
    ? `${normalized.slice(0, maxLength)}…`
    : normalized;
}

function fallbackDetail(status) {
  if (status === 404) {
    return "会话不存在";
  }
  if (status === 409) {
    return "该会话当前不可启动评审";
  }
  if (status >= 500) {
    return "服务暂时不可用，请稍后重试";
  }
  return "请求失败，请检查输入后重试";
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, options);
  let body = null;
  try {
    body = await response.json();
  } catch (_error) {
    body = null;
  }
  if (!response.ok) {
    const detail = body && typeof body.detail === "string" && body.detail.trim()
      ? body.detail
      : fallbackDetail(response.status);
    throw new ApiError(response.status, detail);
  }
  return body;
}

let alertTimer = null;
// 导航或详情加载会清空提示，跨页面的提示先暂存，由目标页面消费。
let pendingNotice = null;

function showAlert(message, kind = "info") {
  const box = $("alert");
  box.textContent = message;
  box.className = `alert alert-${kind}`;
  box.hidden = false;
  if (alertTimer) {
    clearTimeout(alertTimer);
    alertTimer = null;
  }
  if (kind === "success") {
    alertTimer = setTimeout(() => {
      box.hidden = true;
    }, 5000);
  }
}

function hideAlert() {
  if (alertTimer) {
    clearTimeout(alertTimer);
    alertTimer = null;
  }
  $("alert").hidden = true;
}

function showPendingNotice(sessionId) {
  if (!pendingNotice) {
    return;
  }
  if (pendingNotice.sessionId !== null && pendingNotice.sessionId !== sessionId) {
    return;
  }
  const notice = pendingNotice;
  pendingNotice = null;
  showAlert(notice.message, notice.kind);
}

function clearPendingNotice(sessionId) {
  if (
    pendingNotice &&
    (pendingNotice.sessionId === null || pendingNotice.sessionId === sessionId)
  ) {
    pendingNotice = null;
  }
}

function statusBadge(status) {
  const meta = STATUS_META[status] || {
    label: status || "未知",
    className: "status-unknown",
  };
  return el("span", `badge ${meta.className}`, meta.label);
}

function verdictBadge(verdict) {
  if (!verdict) {
    return el("span", "badge status-unknown", "未生成");
  }
  return el(
    "span",
    `badge ${VERDICT_CLASS[verdict] || "status-unknown"}`,
    verdict
  );
}

function voteCounts(votes) {
  const counts = { 通过: 0, 有条件通过: 0, 不通过: 0 };
  for (const item of votes) {
    if (counts[item.vote] !== undefined) {
      counts[item.vote] += 1;
    }
  }
  return counts;
}

function reviewerRank(agent) {
  const index = REVIEWER_ORDER.indexOf(agent);
  return index === -1 ? 99 : index;
}

async function loadSessions() {
  const requestId = ++state.sessionsRequest;
  state.sessions = [];
  $("sessions-loading").hidden = false;
  $("sessions-empty").hidden = true;
  $("sessions-table").hidden = true;
  try {
    const data = await requestJson("/api/sessions");
    if (requestId !== state.sessionsRequest) {
      return;
    }
    state.sessions = Array.isArray(data && data.sessions) ? data.sessions : [];
    renderSessions();
  } catch (error) {
    if (requestId !== state.sessionsRequest) {
      return;
    }
    const detail = error instanceof ApiError
      ? error.detail
      : "加载会话列表失败，请检查网络后重试。";
    showAlert(detail, "error");
    $("sessions-empty").textContent = "加载会话列表失败，请稍后重试。";
    $("sessions-empty").hidden = false;
    $("sessions-table").hidden = true;
  } finally {
    if (requestId === state.sessionsRequest) {
      $("sessions-loading").hidden = true;
    }
  }
}

function renderSessions() {
  const body = $("sessions-body");
  clear(body);
  if (!state.sessions.length) {
    $("sessions-empty").textContent = "暂无评审记录，请先上传需求文档。";
    $("sessions-empty").hidden = false;
    $("sessions-table").hidden = true;
    return;
  }
  $("sessions-empty").hidden = true;
  $("sessions-table").hidden = false;

  for (const item of state.sessions) {
    const row = el("tr");

    const titleCell = el("td");
    const titleLink = el(
      "a",
      "link-button",
      item.title || "未命名文档"
    );
    titleLink.href = `#/session/${encodeURIComponent(item.id)}`;
    titleCell.append(titleLink);
    row.append(titleCell);

    row.append(el("td", "muted", item.file_name || "—"));

    const statusCell = el("td");
    statusCell.append(statusBadge(item.status));
    row.append(statusCell);

    const verdictCell = el("td");
    verdictCell.append(verdictBadge(item.verdict));
    row.append(verdictCell);

    row.append(el("td", "muted", formatTime(item.created_at)));

    const actionCell = el("td");
    const viewLink = el("a", "button small secondary", "查看");
    viewLink.href = `#/session/${encodeURIComponent(item.id)}`;
    actionCell.append(viewLink);
    row.append(actionCell);

    body.append(row);
  }
}

function resetUpload() {
  state.selectedFile = null;
  $("file-input").value = "";
  $("file-name").textContent = "";
  $("file-name").hidden = true;
  $("upload-button").disabled = true;
}

function setSelectedFile(file) {
  if (!file) {
    resetUpload();
    return;
  }
  const name = file.name || "";
  const lower = name.toLowerCase();
  const allowed = [".md", ".markdown", ".txt"];
  if (!allowed.some((suffix) => lower.endsWith(suffix))) {
    resetUpload();
    showAlert("仅支持 .md / .markdown / .txt 文件", "error");
    return;
  }
  if (file.size > 2 * 1024 * 1024) {
    resetUpload();
    showAlert("文件不能超过 2MB", "error");
    return;
  }
  state.selectedFile = file;
  $("file-name").textContent = `已选择：${name}（${formatBytes(file.size)}）`;
  $("file-name").hidden = false;
  $("upload-button").disabled = false;
}

async function uploadFile() {
  if (!state.selectedFile || state.uploadLoading) {
    return;
  }
  state.uploadLoading = true;
  $("upload-button").disabled = true;
  $("upload-button").textContent = "上传中…";

  const form = new FormData();
  form.append("file", state.selectedFile, state.selectedFile.name);

  try {
    const data = await requestJson("/api/upload", {
      method: "POST",
      body: form,
    });
    const sessionId = data && data.session_id;
    if (!sessionId) {
      throw new ApiError(500, "上传成功但未返回会话标识，请重试");
    }
    pendingNotice = {
      sessionId,
      message: "上传成功，已进入会议页。",
      kind: "success",
    };
    resetUpload();
    navigate(`#/session/${encodeURIComponent(sessionId)}`);
  } catch (error) {
    const detail = error instanceof ApiError
      ? error.detail
      : "上传失败，请检查网络后重试。";
    showAlert(detail, "error");
  } finally {
    state.uploadLoading = false;
    $("upload-button").textContent = "上传文档";
    $("upload-button").disabled = !state.selectedFile;
  }
}

function navigate(hash) {
  if (window.location.hash === hash) {
    route();
    return;
  }
  window.location.hash = hash;
}

async function loadSession(sessionId, options = {}) {
  const requestId = ++state.sessionRequest;
  if (!options.silent) {
    showAlert("正在加载会议详情…", "info");
  }
  try {
    const data = await requestJson(
      `/api/sessions/${encodeURIComponent(sessionId)}`
    );
    if (requestId !== state.sessionRequest || state.currentId !== sessionId) {
      return;
    }
    state.session = data.session || null;
    state.documentText = typeof data.document === "string" ? data.document : "";
    state.messages = Array.isArray(data.messages) ? data.messages : [];
    state.votes = Array.isArray(data.votes) ? data.votes : [];
    if (state.session) {
      $("rounds-select").value = String(state.session.rounds || 2);
    }
    const rounds = [...new Set(
      state.messages.map((message) => Number(message.round))
    )]
      .filter((round) => Number.isFinite(round))
      .sort((left, right) => left - right);
    if (!rounds.includes(state.selectedRound)) {
      state.selectedRound = rounds.length ? rounds[rounds.length - 1] : null;
    }
    renderMeeting();
    syncPolling();
    if (!options.silent) {
      hideAlert();
      showPendingNotice(sessionId);
    }
  } catch (error) {
    if (requestId !== state.sessionRequest || state.currentId !== sessionId) {
      return;
    }
    stopPolling();
    if (error instanceof ApiError && error.status === 404) {
      pendingNotice = {
        sessionId: null,
        message: "会话不存在，可能已被删除。",
        kind: "error",
      };
      navigate("#/");
      return;
    }
    clearPendingNotice(sessionId);
    const detail = error instanceof ApiError
      ? error.detail
      : "加载会议详情失败，请检查网络后重试。";
    showAlert(detail, "error");
  }
}

function renderMeeting() {
  const session = state.session;
  if (!session) {
    return;
  }
  $("meeting-title").textContent = session.title || "未命名文档";
  const meta = [
    `文件：${session.file_name || "—"}`,
    `创建时间：${formatTime(session.created_at)}`,
    `轮数：${session.rounds || 2}`,
    `会话 ID：${session.id}`,
  ];
  $("meeting-meta").textContent = meta.join(" · ");

  renderStatus();
  renderActions();
  renderStages();
  renderDocument();
  renderAgents();
  renderRoundTabs();
  renderMessages();
  renderVotes();
  renderConclusion();
  renderReport();
}

function renderStatus() {
  const session = state.session;
  if (!session) {
    return;
  }
  const row = $("meeting-status");
  clear(row);
  row.append(statusBadge(session.status));
  if (session.verdict) {
    row.append(verdictBadge(session.verdict));
  }
  if (state.loadingId === session.id) {
    row.append(el("span", "badge status-running", "评审请求进行中…"));
  }
}

function renderActions() {
  const session = state.session;
  if (!session) {
    return;
  }
  const isLoading = state.loadingId === session.id;
  const busy = Boolean(state.loadingId);
  const canStart =
    (session.status === "pending" || session.status === "failed") && !busy;
  const startButton = $("start-button");
  startButton.disabled = !canStart;
  if (isLoading) {
    startButton.textContent = "评审中…";
  } else if (session.status === "done") {
    startButton.textContent = "评审已完成";
  } else if (session.status === "running") {
    startButton.textContent = "评审进行中";
  } else if (session.status === "failed") {
    startButton.textContent = "重新评审";
  } else {
    startButton.textContent = "开始评审";
  }

  $("rounds-select").disabled =
    busy || (session.status !== "pending" && session.status !== "failed");

  const exportLink = $("export-button");
  const canExport = session.status === "done" && Boolean(session.final_report);
  exportLink.classList.toggle("disabled", !canExport);
  exportLink.setAttribute("aria-disabled", String(!canExport));
  if (canExport) {
    exportLink.href = `/api/sessions/${encodeURIComponent(session.id)}/export`;
    exportLink.setAttribute("download", `review_${session.id}.md`);
  } else {
    exportLink.removeAttribute("href");
    exportLink.removeAttribute("download");
  }
}

function renderStages() {
  const session = state.session;
  if (!session) {
    return;
  }
  const roundNumbers = new Set(
    state.messages.map((message) => Number(message.round))
  );
  const hasRound1 = roundNumbers.has(1);
  const hasRound2 = roundNumbers.has(2);
  const expectedRounds = Number(session.rounds) === 1 ? 1 : 2;
  const completed = {
    upload: true,
    statements: hasRound1,
    debate: expectedRounds === 1 ? session.status === "done" : hasRound2,
    votes: state.votes.length === 4,
    report: Boolean(session.final_report),
  };

  let active = null;
  if (session.status === "pending") {
    active = "statements";
  } else if (session.status === "running" || state.loadingId === session.id) {
    active = !hasRound1 ? "statements" : (!hasRound2 && expectedRounds === 2 ? "debate" : "votes");
  } else if (session.status === "done") {
    active = "report";
  }

  for (const item of $("stage-list").querySelectorAll("li")) {
    const stage = item.dataset.stage;
    item.classList.toggle("done", Boolean(completed[stage]));
    item.classList.toggle("active", active === stage);
  }

  const note = $("stage-note");
  if (session.status === "pending") {
    note.textContent = "等待开始评审";
  } else if (state.loadingId === session.id) {
    note.textContent = state.reviewStartedAt
      ? `评审请求进行中，已用时 ${formatElapsed(Date.now() - state.reviewStartedAt)}`
      : "评审请求进行中，完成后自动更新";
  } else if (session.status === "running") {
    note.textContent = "评审进行中，页面会自动刷新结果；也可点击“刷新状态”";
  } else if (session.status === "failed") {
    note.textContent = "上次评审失败，可重新评审";
  } else if (session.status === "done") {
    note.textContent = "评审已完成";
  } else {
    note.textContent = "";
  }
}

function renderDocument() {
  const content = state.documentText
    ? state.documentText
    : "尚未加载文档。";
  $("document-content").textContent = content;
}

function renderAgents() {
  const grid = $("agent-grid");
  clear(grid);
  for (const agent of AGENTS) {
    const card = el("article", "agent-card");
    const head = el("div", "agent-head");
    head.append(el("span", `agent-dot agent-${agent.key}`));
    head.append(el("strong", "", agent.name));
    card.append(head);
    card.append(el("p", "agent-duty", agent.duty));

    let latestText = "";
    if (agent.key === "moderator") {
      latestText = state.session && state.session.final_report
        ? summary(state.session.final_report, 90)
        : "评审完成后汇总风险、建议与投票。";
    } else {
      const own = state.messages.filter(
        (message) => message.agent === agent.key
      );
      if (own.length) {
        const latestRound = Math.max(
          ...own.map((message) => Number(message.round) || 0)
        );
        latestText = own
          .filter((message) => Number(message.round) === latestRound)
          .map((message) => message.content)
          .join("\n");
      } else {
        latestText = "尚未发言。";
      }
    }
    card.append(el("p", "agent-summary", summary(latestText, 90)));
    grid.append(card);
  }
}

function renderRoundTabs() {
  const tabs = $("round-tabs");
  clear(tabs);
  const rounds = [...new Set(
    state.messages.map((message) => Number(message.round))
  )]
    .filter((round) => Number.isFinite(round))
    .sort((left, right) => left - right);

  if (!rounds.length) {
    state.selectedRound = null;
    return;
  }
  if (!rounds.includes(state.selectedRound)) {
    state.selectedRound = rounds[rounds.length - 1];
  }

  for (const round of rounds) {
    const label = roundLabel(round);
    const button = el("button", "tab", label);
    button.type = "button";
    button.setAttribute("role", "tab");
    button.setAttribute("aria-selected", String(round === state.selectedRound));
    if (round === state.selectedRound) {
      button.classList.add("active");
    }
    button.addEventListener("click", () => {
      state.selectedRound = round;
      renderRoundTabs();
      renderMessages();
    });
    tabs.append(button);
  }
}

function renderMessages() {
  const list = $("messages-list");
  clear(list);
  const empty = $("messages-empty");

  if (!state.messages.length) {
    empty.textContent = state.session && state.session.status === "pending"
      ? "尚未开始评审。"
      : "评审完成后展示各轮完整发言。";
    empty.hidden = false;
    return;
  }
  empty.hidden = true;

  const items = state.messages
    .filter((message) => Number(message.round) === state.selectedRound)
    .sort((left, right) => reviewerRank(left.agent) - reviewerRank(right.agent));

  for (const message of items) {
    const card = el("article", "message-card");
    const head = el("div", "message-head");
    head.append(
      el(
        "strong",
        "",
        message.agent_name || AGENT_NAMES[message.agent] || message.agent
      )
    );
    head.append(el("span", "muted", roundLabel(message.round)));
    card.append(head);
    card.append(el("p", "message-content", message.content || ""));
    list.append(card);
  }
}

function renderVotes() {
  const body = $("votes-body");
  const table = $("votes-table");
  const empty = $("votes-empty");
  clear(body);

  const votes = [...state.votes].sort(
    (left, right) => reviewerRank(left.agent) - reviewerRank(right.agent)
  );

  if (!votes.length) {
    empty.hidden = false;
    table.hidden = true;
    $("vote-counts").textContent = "";
    return;
  }

  empty.hidden = true;
  table.hidden = false;

  for (const vote of votes) {
    const row = el("tr");
    row.append(
      el("td", "", vote.agent_name || AGENT_NAMES[vote.agent] || vote.agent)
    );

    const voteCell = el("td");
    voteCell.append(verdictBadge(vote.vote));
    row.append(voteCell);

    const reasonCell = el("td", "reason-cell");
    const reasonText = String(vote.reason || "—");
    if (reasonText.length > 70) {
      const details = el("details");
      details.append(el("summary", "", "展开理由"));
      details.append(el("p", "reason-text", reasonText));
      reasonCell.append(details);
    } else {
      reasonCell.append(el("span", "reason-text", reasonText));
    }
    row.append(reasonCell);
    body.append(row);
  }

  const counts = voteCounts(votes);
  $("vote-counts").textContent =
    `通过 ${counts.通过} 票 / 有条件通过 ${counts.有条件通过} 票 / ` +
    `不通过 ${counts.不通过} 票`;
}

function renderConclusion() {
  const session = state.session;
  if (!session) {
    return;
  }
  const banner = $("conclusion-banner");
  const note = $("conclusion-note");
  const verdict = session.verdict;

  if (verdict) {
    banner.textContent = `最终结论：${verdict}`;
    banner.className = `verdict-banner ${VERDICT_CLASS[verdict] || "none"}`;
    const counts = voteCounts(state.votes);
    note.textContent =
      `通过 ${counts.通过} 票 / 有条件通过 ${counts.有条件通过} 票 / ` +
      `不通过 ${counts.不通过} 票；结论由程序根据 4 张票按固定规则计算。`;
    return;
  }

  banner.textContent = "尚未生成结论";
  banner.className = "verdict-banner none";
  if (session.status === "failed") {
    note.textContent = "本次评审失败，可点击“重新评审”从零开始。";
  } else if (session.status === "pending") {
    note.textContent = "上传完成后，选择轮数并开始评审。";
  } else if (session.status === "running") {
    note.textContent = "评审正在进行，完成后显示结论。";
  } else {
    note.textContent = "评审完成后由程序根据 4 张票计算。";
  }
}

function renderReport() {
  const session = state.session;
  if (!session) {
    return;
  }
  if (session.final_report) {
    $("report-content").textContent = session.final_report;
  } else if (session.status === "failed") {
    $("report-content").textContent = "本次评审未生成报告。";
  } else {
    $("report-content").textContent = "尚未生成报告。";
  }
}

function applyReviewResult(sessionId, result) {
  if (!state.session || state.currentId !== sessionId) {
    return;
  }
  const rounds = Number($("rounds-select").value) === 1 ? 1 : 2;
  state.session = {
    ...state.session,
    status: result.status || "done",
    verdict: result.verdict ?? state.session.verdict,
    final_report: result.report ?? state.session.final_report,
    rounds,
  };
  state.messages = Array.isArray(result.messages) ? result.messages : [];
  state.votes = Array.isArray(result.votes) ? result.votes : [];
  state.selectedRound = null;
  renderMeeting();
}

async function startReview() {
  const session = state.session;
  if (!session || state.loadingId) {
    return;
  }
  if (session.status !== "pending" && session.status !== "failed") {
    showAlert(
      session.status === "running"
        ? "该会话正在评审中"
        : "该会话已完成评审，请重新上传文档",
      "error"
    );
    return;
  }

  const sessionId = session.id;
  const rounds = Number($("rounds-select").value) === 1 ? 1 : 2;
  state.loadingId = sessionId;
  startReviewTimer(sessionId);
  renderStatus();
  renderActions();
  renderStages();
  showAlert(
    `评审进行中，请稍候…（${rounds === 1 ? "1 轮陈述" : "2 轮陈述与辩论"}，可能需要数分钟，最长约 15 分钟）`,
    "info"
  );

  const controller = new AbortController();
  const timeoutId = setTimeout(
    () => controller.abort(),
    REVIEW_REQUEST_TIMEOUT_MS
  );
  try {
    const result = await requestJson(
      `/api/review/${encodeURIComponent(sessionId)}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rounds }),
        signal: controller.signal,
      }
    );
    if (state.currentId === sessionId) {
      applyReviewResult(sessionId, result);
      await loadSession(sessionId, { silent: true });
      showAlert("评审完成，已生成结论与报告。", "success");
    }
  } catch (error) {
    if (state.currentId === sessionId) {
      if (error && error.name === "AbortError") {
        showAlert(
          "评审请求超时，服务端可能仍在处理，请稍后刷新会话查看结果。",
          "error"
        );
      } else {
        const detail = error instanceof ApiError
          ? error.detail
          : "评审请求失败，请检查网络后重试。";
        showAlert(detail, "error");
      }
    }
    if (state.currentId === sessionId) {
      try {
        await loadSession(sessionId, { silent: true });
      } catch (_loadError) {
        // 保留当前页面内容，错误信息已展示。
      }
    }
  } finally {
    clearTimeout(timeoutId);
    state.loadingId = null;
    stopReviewTimer();
    if (state.session) {
      renderStatus();
      renderActions();
      renderStages();
    }
    syncPolling();
  }
}

function route() {
  hideAlert();
  stopPolling();
  const match = window.location.hash.match(/^#\/session\/([^/?#]+)/);
  if (match) {
    const sessionId = decodeURIComponent(match[1]);
    state.currentId = sessionId;
    state.session = null;
    state.documentText = "";
    state.messages = [];
    state.votes = [];
    state.selectedRound = null;
    $("view-list").hidden = true;
    $("view-meeting").hidden = false;
    $("meeting-title").textContent = "正在加载…";
    $("meeting-meta").textContent = "";
    loadSession(sessionId);
    window.scrollTo({ top: 0, behavior: "auto" });
    return;
  }

  state.currentId = null;
  state.session = null;
  state.documentText = "";
  state.messages = [];
  state.votes = [];
  state.selectedRound = null;
  $("view-meeting").hidden = true;
  $("view-list").hidden = false;
  showPendingNotice(null);
  loadSessions();
}

function bindEvents() {
  const uploadZone = $("upload-zone");
  const fileInput = $("file-input");

  uploadZone.addEventListener("click", () => fileInput.click());
  uploadZone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      fileInput.click();
    }
  });
  fileInput.addEventListener("change", () => {
    setSelectedFile(fileInput.files && fileInput.files[0]);
  });
  $("upload-button").addEventListener("click", uploadFile);

  for (const eventName of ["dragenter", "dragover"]) {
    uploadZone.addEventListener(eventName, (event) => {
      event.preventDefault();
      uploadZone.classList.add("dragover");
    });
  }
  for (const eventName of ["dragleave", "drop"]) {
    uploadZone.addEventListener(eventName, (event) => {
      event.preventDefault();
      uploadZone.classList.remove("dragover");
    });
  }
  uploadZone.addEventListener("drop", (event) => {
    const file = event.dataTransfer && event.dataTransfer.files
      ? event.dataTransfer.files[0]
      : null;
    if (file) {
      setSelectedFile(file);
    }
  });

  $("refresh-sessions").addEventListener("click", loadSessions);
  $("back-button").addEventListener("click", () => navigate("#/"));
  $("start-button").addEventListener("click", startReview);
  $("refresh-session").addEventListener("click", () => {
    if (state.currentId) {
      loadSession(state.currentId);
    }
  });
  $("export-button").addEventListener("click", (event) => {
    if ($("export-button").getAttribute("aria-disabled") === "true") {
      event.preventDefault();
      showAlert("报告尚未生成，完成评审后才能导出。", "error");
    }
  });

  window.addEventListener("hashchange", route);
  window.addEventListener("dragover", (event) => {
    const target = event.target;
    if (!(target instanceof Element) || !target.closest("#upload-zone")) {
      event.preventDefault();
    }
  });
  window.addEventListener("drop", (event) => {
    const target = event.target;
    if (!(target instanceof Element) || !target.closest("#upload-zone")) {
      event.preventDefault();
    }
  });
}

function init() {
  bindEvents();
  route();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}

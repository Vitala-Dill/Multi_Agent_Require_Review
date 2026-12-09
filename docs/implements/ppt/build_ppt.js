/**
 * 多智能体需求评审系统 · 商务风项目介绍 PPT
 * 依赖：npm install pptxgenjs react-icons react react-dom sharp
 * 主题注入需要本机安装 pptx skill；缺失时跳过，不影响生成。
 * 运行：node docs/implements/ppt/build_ppt.js
 */
const path = require("path");
const pptxgen = require("pptxgenjs");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const Fa = require("react-icons/fa");
let applyTheme = null;
try {
  applyTheme = require("D:/claude-config/skills/pptx/scripts/apply_theme.js").applyTheme;
} catch (e) {
  applyTheme = null;
}

const OUT = process.env.PPT_OUT
  ? path.resolve(process.env.PPT_OUT)
  : path.join(__dirname, "多智能体需求评审系统-项目介绍.pptx");
const FONT = "Microsoft YaHei";
const NUM_FONT = "Cambria";

const INK = "1A1815";
const INK_SOFT = "2B2621";
const CHARCOAL = "3D3932";
const EMBER = "C9431B";
const EMBER_DARK = "99300F";
const EMBER_LIGHT = "F3C6B3";
const CREAM = "FFF6EF";
const SAND = "F3EEE7";
const LINE = "E4DDD3";
const MUTED = "6F675D";
const WHITE = "FFFFFF";
const GREEN = "2E7D5B";
const GREEN_BG = "E7F2EC";
const AMBER = "B7791F";
const RED = "B23A2E";
const RED_BG = "F8E5E1";
const BLUE = "3D5A8A";

const THEME = {
  name: "Ink & Ember",
  headFontFace: FONT,
  bodyFontFace: FONT,
  colors: {
    dk1: INK,
    lt1: WHITE,
    dk2: CHARCOAL,
    lt2: SAND,
    accent1: EMBER,
    accent2: EMBER_DARK,
    accent3: GREEN,
    accent4: AMBER,
    accent5: RED,
    accent6: BLUE,
    hlink: EMBER,
    folHlink: EMBER_DARK,
  },
};

const ICONS = {
  upload: Fa.FaCloudUploadAlt,
  users: Fa.FaUsers,
  comments: Fa.FaComments,
  balance: Fa.FaBalanceScale,
  file: Fa.FaFileAlt,
  filecheck: Fa.FaFileSignature,
  shield: Fa.FaShieldAlt,
  diagram: Fa.FaProjectDiagram,
  server: Fa.FaServer,
  database: Fa.FaDatabase,
  bolt: Fa.FaBolt,
  code: Fa.FaCode,
  check: Fa.FaCheckCircle,
  chart: Fa.FaChartLine,
  clock: Fa.FaClock,
  layers: Fa.FaLayerGroup,
  chip: Fa.FaMicrochip,
  eye: Fa.FaEye,
  history: Fa.FaHistory,
  usercheck: Fa.FaUserCheck,
  globe: Fa.FaGlobeAsia,
  plug: Fa.FaPlug,
  route: Fa.FaRoute,
  robot: Fa.FaRobot,
  stream: Fa.FaStream,
  bug: Fa.FaBug,
  gauge: Fa.FaTachometerAlt,
  lock: Fa.FaLock,
  sync: Fa.FaSyncAlt,
  times: Fa.FaTimesCircle,
  gavel: Fa.FaGavel,
  list: Fa.FaListUl,
  search: Fa.FaSearch,
  rocket: Fa.FaRocket,
  sitemap: Fa.FaSitemap,
  book: Fa.FaBookOpen,
  branch: Fa.FaCodeBranch,
  userTie: Fa.FaUserTie,
  compass: Fa.FaDraftingCompass,
  palette: Fa.FaPalette,
  lightbulb: Fa.FaLightbulb,
  network: Fa.FaNetworkWired,
  exchange: Fa.FaExchangeAlt,
  quote: Fa.FaQuoteLeft,
  stopwatch: Fa.FaStopwatch,
};

const iconCache = new Map();
function iconKey(icon, color) {
  return `${ICONS[icon] ? icon : "x"}-${color}`;
}
async function renderIcon(icon, color, px = 256) {
  const key = iconKey(icon, color);
  if (iconCache.has(key)) return iconCache.get(key);
  const Comp = ICONS[icon];
  if (!Comp) throw new Error(`unknown icon: ${icon}`);
  let svg = ReactDOMServer.renderToStaticMarkup(
    React.createElement(Comp, { size: px, color })
  );
  svg = svg.replace(/currentColor/g, `#${color}`);
  const buf = await sharp(Buffer.from(svg)).resize(px, px).png().toBuffer();
  const data = "image/png;base64," + buf.toString("base64");
  iconCache.set(key, data);
  return data;
}

let IMG = {};
async function prepareIcons() {
  const needed = {};
  for (const name of Object.keys(ICONS)) {
    needed[`${name}_white`] = [name, WHITE];
    needed[`${name}_ember`] = [name, EMBER];
    needed[`${name}_ink`] = [name, INK];
    needed[`${name}_muted`] = [name, MUTED];
    needed[`${name}_green`] = [name, GREEN];
    needed[`${name}_red`] = [name, RED];
    needed[`${name}_amber`] = [name, AMBER];
  }
  for (const [k, [name, color]] of Object.entries(needed)) {
    IMG[k] = await renderIcon(name, color);
  }
}

function shadow() {
  return { type: "outer", color: "000000", opacity: 0.08, blur: 8, offset: 2, angle: 90 };
}

function txt(slide, text, x, y, w, h, opts = {}) {
  slide.addText(text, {
    x, y, w, h,
    isTextBox: true,
    margin: 0,
    fontFace: FONT,
    fontSize: 13,
    color: INK,
    valign: "top",
    ...opts,
  });
}

function line(slide, x, y, w, h, color = LINE, width = 1, dashType = "solid") {
  slide.addShape("line", {
    x, y, w, h,
    line: { color, width, dashType },
  });
}

function connector(slide, x1, y1, x2, y2, color = LINE, width = 1, dashType = "solid") {
  slide.addShape("line", {
    x: Math.min(x1, x2),
    y: Math.min(y1, y2),
    w: Math.abs(x2 - x1),
    h: Math.abs(y2 - y1),
    flipH: x2 < x1,
    flipV: y2 < y1,
    line: { color, width, dashType },
  });
}

function card(slide, x, y, w, h, opts = {}) {
  slide.addShape("roundRect", {
    x, y, w, h,
    rectRadius: 0.07,
    fill: { color: opts.fill || WHITE },
    line: { color: opts.line || LINE, width: 1 },
    shadow: opts.shadow === false ? undefined : shadow(),
  });
}

function iconCircle(slide, icon, x, y, d, opts = {}) {
  slide.addShape("ellipse", {
    x, y, w: d, h: d,
    fill: { color: opts.bg || CREAM },
    line: { color: opts.line || opts.bg || CREAM, width: 0.5 },
  });
  const pad = opts.pad || d * 0.27;
  slide.addImage({
    data: IMG[`${icon}_${opts.tone || "ember"}`],
    x: x + pad,
    y: y + pad,
    w: d - pad * 2,
    h: d - pad * 2,
  });
}

function header(slide, section, title, lede) {
  txt(slide, section, 0.72, 0.33, 8.6, 0.24, {
    fontSize: 9.5, bold: true, color: EMBER, charSpacing: 1.2,
  });
  slide.addText(title, { placeholder: "title" });
  if (lede) {
    txt(slide, lede, 0.72, 1.43, 11.2, 0.44, {
      fontSize: 12.5, color: MUTED, lineSpacingMultiple: 1.15,
    });
  }
}

function note(slide, text, y = 6.66) {
  txt(slide, text, 0.72, y, 11.9, 0.28, {
    fontSize: 10, color: MUTED, italic: true,
  });
}

function badge(slide, text, x, y, w, opts = {}) {
  slide.addShape("roundRect", {
    x, y, w, h: opts.h || 0.34,
    rectRadius: 0.05,
    fill: { color: opts.fill || CREAM },
    line: { color: opts.line || opts.fill || CREAM, width: 0.5 },
  });
  txt(slide, text, x + 0.12, y + 0.06, w - 0.24, opts.h ? opts.h - 0.1 : 0.24, {
    fontSize: opts.fontSize || 9, bold: opts.bold !== false, color: opts.color || EMBER_DARK,
    align: "center",
  });
}

async function build() {
  await prepareIcons();

  const pres = new pptxgen();
  pres.layout = "LAYOUT_WIDE";
  pres.author = "多智能体需求评审系统";
  pres.company = "Multi-Agent Requirement Review";
  pres.title = "多智能体需求评审系统 · 项目介绍";
  pres.subject = "商务风产品介绍：背景、流程、架构、创新与展望";
  pres.lang = "zh-CN";
  pres.theme = { headFontFace: FONT, bodyFontFace: FONT };

  // ---------- 母版 ----------
  pres.defineSlideMaster({
    title: "COVER",
    background: { color: INK },
    objects: [
      { text: { text: "多智能体需求评审系统", options: { x: 1.58, y: 0.76, w: 4.2, h: 0.28, fontFace: FONT, fontSize: 11, bold: true, color: WHITE, margin: 0 } } },
      { text: { text: "MULTI-AGENT REQUIREMENT REVIEW", options: { x: 1.58, y: 1.05, w: 4.6, h: 0.2, fontFace: NUM_FONT, fontSize: 6.5, color: "9A9184", charSpacing: 1.6, margin: 0 } } },
    ],
  });

  pres.defineSlideMaster({
    title: "CONTENT",
    background: { color: WHITE },
    objects: [
      { placeholder: { text: "", options: { name: "title", type: "title", x: 0.7, y: 0.62, w: 12.0, h: 0.78, fontFace: FONT, fontSize: 30, bold: true, color: INK, align: "left", valign: "middle", margin: 0 } } },
      { text: { text: "多智能体需求评审系统 · 项目介绍", options: { x: 0.72, y: 7.1, w: 6, h: 0.2, fontFace: FONT, fontSize: 8.5, color: "9A9184", margin: 0 } } },
    ],
    slideNumber: { x: 12.45, y: 7.06, color: "9A9184", fontSize: 9, fontFace: NUM_FONT },
  });

  pres.defineSlideMaster({
    title: "CLOSING",
    background: { color: INK },
    objects: [],
  });

  // ---------- 章节 ----------
  pres.addSection({ title: "开篇" });

  // ===== 1 封面 =====
  {
    const s = pres.addSlide({ masterName: "COVER", sectionTitle: "开篇" });
    s.addShape("ellipse", {
      x: 8.05, y: 1.18, w: 5.3, h: 5.3,
      fill: { color: "1A1815", transparency: 100 },
      line: { color: "3A332C", width: 1, transparency: 35 },
    });
    s.addShape("ellipse", {
      x: 8.55, y: 1.68, w: 4.3, h: 4.3,
      fill: { color: "211D19" }, line: { color: "211D19", width: 1 },
    });
    s.addShape("ellipse", {
      x: 0.76, y: 0.7, w: 0.64, h: 0.64,
      fill: { color: EMBER }, line: { color: EMBER, width: 1 },
    });
    txt(s, "评", 0.76, 0.79, 0.64, 0.46, {
      fontSize: 17, bold: true, color: WHITE, align: "center",
    });
    txt(s, "PRODUCT OVERVIEW · 2026.12", 0.78, 2.28, 6.0, 0.28, {
      fontSize: 9.5, bold: true, color: EMBER_LIGHT, charSpacing: 2.0,
    });
    s.addText([
      { text: "多智能体", options: { breakLine: true } },
      { text: "需求评审系统", options: {} },
    ], {
      x: 0.76, y: 2.62, w: 6.6, h: 1.78,
      isTextBox: true, margin: 0, fontFace: FONT, fontSize: 43, bold: true,
      color: WHITE, lineSpacingMultiple: 0.98, valign: "top",
    });
    txt(s, "让每一份需求，在开发前过四道关", 0.78, 4.53, 6.4, 0.42, {
      fontSize: 19, color: "F6D9C9", bold: false,
    });
    txt(s, "四位专业评审独立陈述、交叉辩论；主席汇总问题并模拟投票，程序按固定规则给出可追溯结论。", 0.78, 5.14, 6.15, 0.82, {
      fontSize: 12, color: "BFB6A9", lineSpacingMultiple: 1.4,
    });
    badge(s, "4 位评审 + 1 位主席", 0.78, 6.32, 2.0, { fill: "2A2520", line: "3A332C", color: "D8CFC2" });
    badge(s, "9 次模型调用", 2.9, 6.32, 1.6, { fill: "2A2520", line: "3A332C", color: "D8CFC2" });
    badge(s, "5 段结构化报告", 4.62, 6.32, 1.85, { fill: "2A2520", line: "3A332C", color: "D8CFC2" });

    // 右侧“评审圆桌”视觉
    const docX = 9.95, docY = 3.05, docW = 1.7, docH = 2.05;
    const cx = docX + docW / 2;
    const seats = [
      { label: "产品", x: 8.62, y: 2.2 },
      { label: "架构", x: 9.82, y: 1.9 },
      { label: "测试", x: 11.02, y: 1.9 },
      { label: "体验", x: 12.22, y: 2.2 },
    ];
    for (const seat of seats) {
      connector(s, cx, docY, seat.x + 0.39, seat.y + 0.39, "5A5148", 1, "dash");
    }
    s.addShape("roundRect", {
      x: docX, y: docY, w: docW, h: docH, rectRadius: 0.07,
      fill: { color: CREAM }, line: { color: "D9B9A6", width: 1 },
    });
    s.addImage({ data: IMG.file_ember, x: docX + 0.62, y: docY + 0.36, w: 0.46, h: 0.46 });
    txt(s, "需求文档", docX, docY + 1.05, docW, 0.3, {
      fontSize: 11.5, bold: true, color: INK, align: "center",
    });
    txt(s, "一份输入", docX, docY + 1.38, docW, 0.24, {
      fontSize: 8, color: MUTED, align: "center",
    });
    for (const seat of seats) {
      s.addShape("ellipse", {
        x: seat.x, y: seat.y, w: 0.78, h: 0.78,
        fill: { color: "3A342E" }, line: { color: "5A5148", width: 1 },
      });
      txt(s, seat.label, seat.x, seat.y + 0.24, 0.78, 0.3, {
        fontSize: 9, bold: true, color: "FFF6EF", align: "center",
      });
    }
    const chair = { x: cx - 0.52, y: 5.45, d: 1.04 };
    connector(s, cx, docY + docH, cx, chair.y, "5A5148", 1, "dash");
    s.addShape("ellipse", {
      x: chair.x, y: chair.y, w: chair.d, h: chair.d,
      fill: { color: EMBER }, line: { color: EMBER, width: 1 },
    });
    txt(s, "主席", chair.x, chair.y + 0.32, chair.d, 0.3, {
      fontSize: 11.5, bold: true, color: WHITE, align: "center",
    });
    s.addNotes("开场：介绍产品名称与一句话定位。强调这不是聊天机器人，而是一场被结构化的评审会：四个角色、辩论、四张票、程序结论。");
  }

  // ===== 2 目录 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "开篇" });
    header(s, "CONTENTS", "目录", "从问题到方案，从架构到展望。");

    const items = [
      { no: "01", title: "项目概览", desc: "背景、定位、卖点与业务流程" },
      { no: "02", title: "技术架构", desc: "技术栈、分层架构与选型理由" },
      { no: "03", title: "创新亮点", desc: "业务机制与技术实现" },
      { no: "04", title: "未来展望", desc: "演进路线与下一步" },
    ];
    items.forEach((it, i) => {
      const y = 2.16 + i * 1.08;
      txt(s, it.no, 0.86, y, 0.62, 0.4, {
        fontFace: NUM_FONT, fontSize: 20, bold: true, color: EMBER,
      });
      txt(s, it.title, 1.6, y - 0.03, 4.6, 0.36, {
        fontSize: 18, bold: true, color: INK,
      });
      txt(s, it.desc, 1.6, y + 0.37, 5.8, 0.28, {
        fontSize: 11.5, color: MUTED,
      });
      if (i > 0) line(s, 0.86, y - 0.14, 6.6, 0, LINE, 1);
    });

    card(s, 8.2, 2.05, 4.43, 4.6, { fill: SAND, line: SAND, shadow: false });
    txt(s, "一份文档，一场完整评审", 8.5, 2.3, 3.9, 0.3, {
      fontSize: 13, bold: true, color: INK,
    });
    const stats = [
      ["4", "评审角色", 8.5, 2.78],
      ["9", "次模型调用", 10.4, 2.78],
      ["4", "张专家票", 8.5, 4.06],
      ["5", "段报告结构", 10.4, 4.06],
    ];
    for (const [num, label, x, y] of stats) {
      txt(s, num, x, y, 1.2, 0.55, {
        fontFace: NUM_FONT, fontSize: 30, bold: true, color: EMBER,
      });
      txt(s, label, x, y + 0.58, 1.7, 0.26, {
        fontSize: 10, color: MUTED,
      });
    }
    txt(s, "上传 → 陈述 → 辩论 → 投票 → 报告", 8.5, 5.72, 3.7, 0.7, {
      fontSize: 10.5, color: CHARCOAL, lineSpacingMultiple: 1.4,
    });
    s.addNotes("说明整份材料的四段结构：先讲清楚是什么、解决什么问题，再讲技术如何支撑，最后讲创新点和路线图。");
  }

  pres.addSection({ title: "项目概览" });

  // ===== 3 背景 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "项目概览" });
    header(s, "01 · 项目概览", "需求评审是成本最低的质量关口，却最难开好", "传统评审依赖会议组织与个人经验，容易出现评审不充分、意见难汇总、结论不可追溯。");

    const pains = [
      { icon: "eye", title: "视角单一", desc: "业务、技术、测试、体验各自为战，评审容易变成“一个人说了算”。" },
      { icon: "list", title: "意见难汇总", desc: "讨论散落在聊天与文档里，风险、分歧与修改项难以沉淀。" },
      { icon: "clock", title: "组织成本高", desc: "时间难凑、角色缺席，评审常常走流程，难以形成明确结论。" },
    ];
    pains.forEach((p, i) => {
      const x = 0.7 + i * 4.09;
      card(s, x, 2.12, 3.75, 1.86);
      iconCircle(s, p.icon, x + 0.26, 2.34, 0.54);
      txt(s, p.title, x + 0.96, 2.38, 2.55, 0.3, { fontSize: 15, bold: true });
      txt(s, p.desc, x + 0.26, 2.98, 3.2, 0.82, {
        fontSize: 11, color: MUTED, lineSpacingMultiple: 1.25,
      });
    });

    s.addShape("roundRect", {
      x: 0.7, y: 4.26, w: 11.93, h: 1.7, rectRadius: 0.07,
      fill: { color: INK }, line: { color: INK, width: 1 },
    });
    txt(s, "产品不是替代人工决策，\n而是把评审过程结构化。", 1.0, 4.49, 5.0, 1.15, {
      fontSize: 17, bold: true, color: WHITE, lineSpacingMultiple: 1.2,
    });
    const points = [
      ["users", "每个角色从专业视角发言"],
      ["comments", "用交叉辩论暴露真实分歧"],
      ["balance", "用投票与规则固定结论"],
    ];
    points.forEach(([icon, text], i) => {
      const y = 4.55 + i * 0.42;
      iconCircle(s, icon, 6.55, y, 0.3, { bg: "2F2A24", line: "2F2A24", pad: 0.08 });
      txt(s, text, 6.98, y + 0.02, 5.3, 0.28, {
        fontSize: 11.5, color: "E8DFD2",
      });
    });
    note(s, "目标：在开发前发现需求漏洞，让团队拿到一份明确的修改清单。", 6.22);
    s.addNotes("先讲痛点：传统评审不是不重要，而是难组织、难汇总、难追溯。产品的立场是结构化评审过程，而不是替代人的决策。");
  }

  // ===== 4 简介与角色 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "项目概览" });
    header(s, "01 · 项目概览", "一场评审会，五位智能体，各司其职", "四个评审角色按固定顺序发言，评审主席汇总问题并模拟四位专家投票。");

    const roles = [
      { name: "产品经理", key: "PRODUCT", icon: "userTie", desc: "目标与范围\n优先级 · 验收标准", foot: "投票：主席按其发言模拟" },
      { name: "系统架构师", key: "ARCHITECT", icon: "compass", desc: "架构与性能\n安全 · 数据一致性", foot: "投票：主席按其发言模拟" },
      { name: "测试工程师", key: "TESTER", icon: "bug", desc: "可验证性\n边界 · 异常 · 回归", foot: "投票：主席按其发言模拟" },
      { name: "用户体验设计师", key: "UX", icon: "palette", desc: "用户路径\n信息架构 · 可用性", foot: "投票：主席按其发言模拟" },
      { name: "评审主席", key: "MODERATOR", icon: "gavel", desc: "汇总问题\n模拟投票 · 输出报告", foot: "输出：四段报告 + 投票 JSON" },
    ];
    roles.forEach((r, i) => {
      const x = 0.7 + i * 2.42;
      const isChair = i === roles.length - 1;
      card(s, x, 2.12, 2.24, 3.24, isChair ? { fill: INK, line: INK } : {});
      iconCircle(s, r.icon, x + 0.24, 2.38, 0.52, isChair ? { bg: EMBER, tone: "white" } : {});
      txt(s, r.name, x + 0.24, 3.08, 1.8, 0.3, {
        fontSize: 14.5, bold: true, color: isChair ? WHITE : INK,
      });
      txt(s, r.key, x + 0.24, 3.42, 1.9, 0.2, {
        fontFace: NUM_FONT, fontSize: 7, color: isChair ? "B7AC9E" : MUTED, charSpacing: 1.2,
      });
      txt(s, r.desc, x + 0.24, 3.76, 1.8, 0.85, {
        fontSize: 10.5, color: isChair ? "D8CFC2" : MUTED, lineSpacingMultiple: 1.35,
      });
      txt(s, r.foot, x + 0.24, 4.66, 1.82, 0.46, {
        fontSize: 8.5, color: isChair ? "A99C8C" : "8A8175", lineSpacingMultiple: 1.2,
      });
    });

    s.addShape("roundRect", {
      x: 0.7, y: 5.66, w: 11.93, h: 0.86, rectRadius: 0.06,
      fill: { color: CREAM }, line: { color: "EFD9CB", width: 1 },
    });
    txt(s, "一句话定位：把一份需求文档，变成一场有角色、有辩论、有投票、有结论的评审会。", 1.0, 5.94, 11.3, 0.34, {
      fontSize: 13, bold: true, color: EMBER_DARK,
    });
    s.addNotes("介绍五个角色。四个评审是独立视角，主席不参与前两轮，只在最后汇总并模拟投票。强调固定顺序是为了保证可复现。");
  }

  // ===== 5 卖点 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "项目概览" });
    header(s, "01 · 项目概览", "五个卖点，让评审从“走流程”变成“有结论”", "每一个卖点都对应一条可验收的机制，而不是一句口号。");

    const sells = [
      { icon: "users", title: "多视角评审", desc: "4 个角色独立发言，覆盖业务、技术、测试与体验", mech: "机制：4 个角色固定顺序发言" },
      { icon: "comments", title: "真辩论", desc: "第二轮强制指出认同、分歧与遗漏，拒绝拼接", mech: "机制：第 2 轮强制交叉辩论" },
      { icon: "filecheck", title: "可核对投票", desc: "4 张模拟票绑定专家立场，票型与理由全部留痕", mech: "机制：4 张票 + 理由校验" },
      { icon: "balance", title: "程序定论", desc: "模型只写报告，结论由程序按固定规则计算", mech: "机制：固定规则计算结论" },
      { icon: "rocket", title: "闭环演示", desc: "上传即评审，报告可导出，失败可重试", mech: "机制：流式评审 + 一键导出" },
    ];
    sells.forEach((it, i) => {
      const x = 0.7 + i * 2.42;
      card(s, x, 2.12, 2.24, 3.54);
      txt(s, `0${i + 1}`, x + 0.24, 2.32, 0.6, 0.22, {
        fontFace: NUM_FONT, fontSize: 9.5, bold: true, color: EMBER, charSpacing: 1.0,
      });
      iconCircle(s, it.icon, x + 0.24, 2.68, 0.56);
      txt(s, it.title, x + 0.24, 3.44, 1.85, 0.3, { fontSize: 15, bold: true });
      txt(s, it.desc, x + 0.24, 3.86, 1.8, 1.0, {
        fontSize: 10.8, color: MUTED, lineSpacingMultiple: 1.35,
      });
      txt(s, it.mech, x + 0.24, 4.92, 1.82, 0.44, {
        fontSize: 8.5, color: "8A8175", lineSpacingMultiple: 1.2,
      });
    });
    note(s, "从多视角输入，到可核对结论：卖点不是功能清单，而是评审质量的保证机制。", 6.02);
    s.addNotes("逐条讲卖点，每一条都落到机制：多角色、辩论、投票、程序计票、闭环。避免把产品讲成普通的文档总结工具。");
  }

  // ===== 6 业务流程图 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "项目概览" });
    header(s, "01 · 项目概览", "从文档到结论，五步完成一次评审闭环", "上传、陈述、辩论、投票、定论；每一步都有明确输入与输出。");

    const steps = [
      { no: "01", title: "上传文档", desc: ".md / .markdown / .txt\nUTF-8，≤ 30,000 字符", icon: "upload" },
      { no: "02", title: "依次陈述", desc: "4 位评审固定顺序\n每位可见此前全部发言", icon: "users" },
      { no: "03", title: "交叉辩论", desc: "rounds=2 时进行\n强制暴露分歧与遗漏", icon: "comments" },
      { no: "04", title: "汇总投票", desc: "主席 1 次调用\n汇总问题并生成 4 张票", icon: "gavel" },
      { no: "05", title: "程序定论", desc: "校验、计票、追加结论\n报告可导出", icon: "filecheck" },
    ];
    const cardW = 2.1, gap = 0.36;
    steps.forEach((st, i) => {
      const x = 0.7 + i * (cardW + gap);
      card(s, x, 2.26, cardW, 2.26);
      txt(s, st.no, x + 0.22, 2.44, 0.7, 0.32, {
        fontFace: NUM_FONT, fontSize: 19, bold: true, color: EMBER,
      });
      iconCircle(s, st.icon, x + cardW - 0.56, 2.42, 0.36, { pad: 0.1 });
      txt(s, st.title, x + 0.22, 2.96, 1.72, 0.28, { fontSize: 14.5, bold: true });
      txt(s, st.desc, x + 0.22, 3.38, 1.72, 0.86, {
        fontSize: 10, color: MUTED, lineSpacingMultiple: 1.35,
      });
      if (i < steps.length - 1) {
        s.addShape("rightArrow", {
          x: x + cardW + 0.07, y: 3.24, w: 0.22, h: 0.28,
          fill: { color: EMBER }, line: { color: EMBER, width: 0.5 },
        });
      }
    });

    s.addShape("roundRect", {
      x: 0.7, y: 4.88, w: 11.93, h: 0.78, rectRadius: 0.06,
      fill: { color: SAND }, line: { color: SAND, width: 1 },
    });
    txt(s, "9 次模型调用（rounds=2）  ·  4 张专家票  ·  5 段结构化报告  ·  目标端到端 ≤ 8 分钟", 1.0, 5.12, 11.35, 0.32, {
      fontSize: 11.5, bold: true, color: CHARCOAL,
    });
    note(s, "rounds=1 时跳过交叉辩论，共 5 次模型调用；报告校验失败最多重试 1 次。", 5.92);
    s.addNotes("这是业务主流程。强调固定顺序是上下文依赖，不是性能取舍：后一位评审必须看到前一位的意见，辩论才有意义。");
  }

  // ===== 7 阶段细节与结论规则 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "项目概览" });
    header(s, "01 · 项目概览", "每个阶段都有明确的输入、输出与校验", "四个阶段串起一次评审；结论规则由程序固定执行。");

    const stages = [
      { no: "01", title: "依次陈述", meta: "4 次调用", desc: "总体判断、阻断项、建议项、待确认问题、结论建议。" },
      { no: "02", title: "交叉辩论", meta: "4 次调用", desc: "认同、分歧、他人遗漏、更新后的阻断项与最终立场。" },
      { no: "03", title: "主席汇总", meta: "1 次调用", desc: "四段式报告 + 投票 JSON；主席不输出最终结论。" },
      { no: "04", title: "程序校验", meta: "0 次调用", desc: "校验 4 票与四段结构，计算结论并追加第五段。" },
    ];
    stages.forEach((st, i) => {
      const y = 2.08 + i * 1.02;
      txt(s, st.no, 0.76, y + 0.02, 0.55, 0.3, {
        fontFace: NUM_FONT, fontSize: 15, bold: true, color: EMBER,
      });
      txt(s, st.title, 1.45, y - 0.02, 2.2, 0.28, { fontSize: 13.5, bold: true });
      txt(s, st.meta, 2.95, y + 0.02, 1.3, 0.22, { fontSize: 9.5, color: EMBER, bold: true });
      txt(s, st.desc, 1.45, y + 0.34, 6.3, 0.5, { fontSize: 10.5, color: MUTED, lineSpacingMultiple: 1.2 });
      if (i < stages.length - 1) line(s, 1.45, y + 0.93, 6.35, 0, LINE, 1);
    });

    card(s, 8.35, 2.08, 4.28, 4.5, { fill: SAND, line: SAND, shadow: false });
    txt(s, "结论规则 · 程序计算", 8.6, 2.28, 3.7, 0.28, {
      fontSize: 12.5, bold: true, color: EMBER_DARK,
    });
    const rules = [
      ["01", "不通过票 ≥ 2", "不通过"],
      ["02", "不通过 < 2 且至少 1 票有条件通过", "有条件通过"],
      ["03", "4 票均为通过", "通过"],
    ];
    rules.forEach(([no, cond, out], i) => {
      const y = 2.74 + i * 0.82;
      txt(s, no, 8.6, y, 0.4, 0.22, { fontFace: NUM_FONT, fontSize: 9, bold: true, color: MUTED });
      txt(s, cond, 9.0, y - 0.03, 2.55, 0.3, { fontSize: 10.5, color: INK });
      txt(s, `→ ${out}`, 9.0, y + 0.28, 2.55, 0.28, { fontSize: 12, bold: true, color: EMBER });
    });
    line(s, 8.6, 5.2, 3.75, 0, "DCCFC2", 1);
    txt(s, "投票口径", 8.6, 5.36, 3.5, 0.24, { fontSize: 10, bold: true, color: CHARCOAL });
    txt(s, "· 专家写「阻断项：无」时，不得投不通过或有条件通过\n· 建议项、补充测试与流程优化不得作为否决理由", 8.6, 5.66, 3.75, 0.5, {
      fontSize: 9.5, color: MUTED, lineSpacingMultiple: 1.35,
    });
    txt(s, "模型不得改写票数或结论。", 8.6, 6.18, 3.7, 0.26, {
      fontSize: 10.5, bold: true, color: EMBER_DARK,
    });

    txt(s, "阻断项：不解决就无法开发、无法验收或存在不可接受风险；建议项：可以更完善，但不影响进入开发。", 0.76, 6.24, 7.2, 0.5, {
      fontSize: 9.5, color: MUTED, lineSpacingMultiple: 1.25,
    });
    s.addNotes("重点讲两件事：主席只汇总和投票，不写最终结论；结论完全由四张票和固定规则计算，模型无法改写。");
  }

  pres.addSection({ title: "技术架构" });

  // ===== 8 技术栈 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "技术架构" });
    header(s, "02 · 技术架构", "一套轻量技术栈，把评审会跑在单进程里", "不引入任务队列、ORM 与前端构建链，把复杂度留给评审逻辑本身。");

    const stack = [
      { icon: "server", cat: "后端框架", title: "FastAPI + Python 3.10+", desc: "路由、参数校验、静态托管与 SSE 响应一体。" },
      { icon: "plug", cat: "模型接入", title: "requests 直连", desc: "调用 Anthropic 兼容端点，可切换 DeepSeek 等模型。" },
      { icon: "database", cat: "数据存储", title: "SQLite / sqlite3", desc: "三张表、零运维、事务化写入，不引入 ORM。" },
      { icon: "bolt", cat: "实时输出", title: "Server-Sent Events", desc: "agent_start、delta、message、report_delta 逐段推送。" },
      { icon: "code", cat: "前端", title: "原生 HTML / CSS / JS", desc: "无构建、无第三方依赖，由 FastAPI 直接托管。" },
      { icon: "check", cat: "质量保障", title: "pytest", desc: "单元、接口、前端静态与真实模型端到端测试。" },
    ];
    stack.forEach((it, i) => {
      const col = i % 3, row = Math.floor(i / 3);
      const x = 0.7 + col * 4.08;
      const y = 2.08 + row * 2.06;
      card(s, x, y, 3.78, 1.86);
      iconCircle(s, it.icon, x + 0.24, y + 0.28, 0.54);
      txt(s, it.cat, x + 0.94, y + 0.24, 2.4, 0.2, {
        fontSize: 8, bold: true, color: EMBER, charSpacing: 1.1,
      });
      txt(s, it.title, x + 0.94, y + 0.46, 2.65, 0.3, { fontSize: 13.5, bold: true });
      txt(s, it.desc, x + 0.24, y + 1.04, 3.25, 0.65, {
        fontSize: 10.5, color: MUTED, lineSpacingMultiple: 1.3,
      });
    });
    note(s, "配置驱动：API Key、模型、超时、调用上限、文档上限全部通过环境变量管理。", 6.34);
    s.addNotes("技术栈刻意保持轻量：单进程、无 ORM、无前端构建。原因是这是一个本地单用户的教学与演示系统，复杂度应该集中在评审机制上。");
  }

  // ===== 9 架构图 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "技术架构" });
    header(s, "02 · 技术架构", "分层架构：浏览器、接口、调度、模型与数据各司其职", "上层只负责交互与展示，评审编排与结论计算集中在调度层。");

    const box = (x, y, w, h, title, sub, fill = WHITE, lineColor = LINE, titleColor = INK, subColor = MUTED) => {
      s.addShape("roundRect", {
        x, y, w, h, rectRadius: 0.06,
        fill: { color: fill }, line: { color: lineColor, width: 1 },
        shadow: fill === WHITE ? shadow() : undefined,
      });
      txt(s, title, x + 0.18, y + 0.11, w - 0.36, 0.28, {
        fontSize: 12.5, bold: true, color: titleColor, align: "center",
      });
      txt(s, sub, x + 0.16, y + 0.4, w - 0.32, h - 0.45, {
        fontSize: 8.8, color: subColor, align: "center", lineSpacingMultiple: 1.15,
      });
    };

    box(4.0, 1.92, 5.0, 0.7, "浏览器", "工作台 · 会议页 · 报告页");
    s.addShape("downArrow", { x: 6.34, y: 2.65, w: 0.32, h: 0.3, fill: { color: EMBER }, line: { color: EMBER, width: 0.5 } });
    box(3.9, 2.98, 5.2, 0.72, "FastAPI", "路由校验 · 静态托管 · SSE 流式响应");
    s.addShape("downArrow", { x: 6.34, y: 3.73, w: 0.32, h: 0.3, fill: { color: EMBER }, line: { color: EMBER, width: 0.5 } });

    s.addShape("roundRect", {
      x: 2.6, y: 4.06, w: 6.3, h: 1.38, rectRadius: 0.07,
      fill: { color: CREAM }, line: { color: "EFD9CB", width: 1 },
    });
    txt(s, "AGENT 调度层", 2.82, 4.18, 2.4, 0.2, {
      fontSize: 8.5, bold: true, color: EMBER, charSpacing: 1.4,
    });
    const chips = ["产品经理", "系统架构师", "测试工程师", "用户体验", "评审主席"];
    chips.forEach((name, i) => {
      const isChair = i === chips.length - 1;
      const cx = 2.74 + i * 1.22;
      s.addShape("roundRect", {
        x: cx, y: 4.48, w: 1.14, h: 0.62, rectRadius: 0.05,
        fill: { color: isChair ? EMBER : WHITE },
        line: { color: isChair ? EMBER : "E8D5C7", width: 1 },
      });
      txt(s, name, cx + 0.03, 4.64, 1.08, 0.26, {
        fontSize: 8.3, bold: true, color: isChair ? WHITE : INK, align: "center",
      });
    });

    s.addShape("downArrow", { x: 6.34, y: 5.47, w: 0.32, h: 0.3, fill: { color: EMBER }, line: { color: EMBER, width: 0.5 } });
    box(3.9, 5.8, 5.2, 0.74, "模型 HTTP API", "Anthropic 兼容协议 · DeepSeek deepseek-flash", INK, INK, WHITE, "BFB6A9");

    // SQLite
    s.addShape("roundRect", {
      x: 9.35, y: 3.55, w: 3.25, h: 2.05, rectRadius: 0.07,
      fill: { color: SAND }, line: { color: "E0D6C9", width: 1 },
    });
    iconCircle(s, "database", 9.55, 3.72, 0.4, { bg: WHITE, pad: 0.11 });
    txt(s, "SQLite · 三张表", 10.05, 3.74, 2.3, 0.24, { fontSize: 11.5, bold: true });
    const tables = ["review_session", "agent_message", "review_vote"];
    tables.forEach((t, i) => {
      const y = 4.22 + i * 0.38;
      s.addShape("roundRect", {
        x: 9.55, y, w: 2.82, h: 0.3, rectRadius: 0.04,
        fill: { color: WHITE }, line: { color: "ECE2D6", width: 0.75 },
      });
      txt(s, t, 9.68, y + 0.055, 2.55, 0.2, {
        fontFace: NUM_FONT, fontSize: 8.3, color: CHARCOAL,
      });
    });
    line(s, 8.92, 4.75, 0.4, 0, "A99C8C", 1, "dash");
    txt(s, "读写", 8.98, 4.48, 0.5, 0.2, { fontSize: 7.5, color: MUTED, align: "center" });

    txt(s, "单进程 Uvicorn · 无 ORM · 无任务队列 · 模型调用期间不持有数据库连接", 0.72, 6.72, 11.9, 0.24, {
      fontSize: 9.5, color: MUTED, italic: true,
    });
    s.addNotes("架构图从上到下：浏览器只做交互，FastAPI 做路由与流式响应，调度层编排五个智能体，模型 API 负责生成，SQLite 负责落库。");
  }

  // ===== 10 选型理由 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "技术架构" });
    header(s, "02 · 技术架构", "每个技术选择，都对应一个明确的取舍", "选型的标准不是“先进”，而是与单用户、可演示、可审计的目标匹配。");

    const head = (text) => ({
      text,
      options: { fill: { color: INK }, color: WHITE, bold: true, fontSize: 11.5, align: "left" },
    });
    const cell = (text, fill) => ({
      text,
      options: { fill: { color: fill }, color: INK, fontSize: 11, align: "left" },
    });
    const rows = [
      [head("选择"), head("为什么"), head("代价 / 边界")],
      [cell("FastAPI", WHITE), cell("轻量、校验与静态托管一体", WHITE), cell("单进程，不做横向扩展", WHITE)],
      [cell("requests 直连", SAND), cell("兼容任意 Anthropic 协议端点", SAND), cell("自行解析 SSE 与错误", SAND)],
      [cell("SQLite", WHITE), cell("零运维、单文件、事务简单", WHITE), cell("仅适合本地单用户", WHITE)],
      [cell("串行评审", SAND), cell("后一位必须看到前一位发言", SAND), cell("耗时更长，目标 ≤ 8 分钟", SAND)],
      [cell("程序计票", WHITE), cell("结论不可被模型改写", WHITE), cell("需要严格校验与单次重试", WHITE)],
      [cell("原生前端", SAND), cell("无构建、无依赖、易审计", SAND), cell("交互复杂度受限", SAND)],
    ];
    s.addTable(rows, {
      x: 0.7, y: 2.1, w: 11.93,
      colW: [2.25, 6.0, 3.68],
      rowH: 0.62,
      border: { type: "solid", color: LINE, pt: 1 },
      fontFace: FONT,
      fontSize: 11,
      color: INK,
      valign: "middle",
      margin: 0.1,
    });
    note(s, "取舍原则：在本地单用户场景下，优先保证可运行、可解释、可演示，而不是为不存在的规模做设计。", 6.55);
    s.addNotes("这一页体现架构判断力：每个选择都有代价。比如串行评审是为了上下文依赖，不是不知道并行更快。");
  }

  pres.addSection({ title: "创新亮点" });

  // ===== 11 业务创新 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "创新亮点" });
    header(s, "03 · 创新亮点", "业务创新：把“评审意见”变成“可计算的结论”", "不是让模型写得更长，而是让评审口径更清晰、结论更可信。");

    s.addShape("roundRect", {
      x: 0.7, y: 2.1, w: 4.35, h: 4.25, rectRadius: 0.07,
      fill: { color: INK }, line: { color: INK, width: 1 },
    });
    txt(s, "只有阻断项\n影响结论。", 1.0, 2.5, 3.75, 1.3, {
      fontSize: 27, bold: true, color: WHITE, lineSpacingMultiple: 1.15,
    });
    txt(s, "建议项不再是否决理由", 1.0, 3.95, 3.7, 0.34, {
      fontSize: 14, color: EMBER_LIGHT, bold: true,
    });
    txt(s, "把评审口径写进 Prompt，\n也写进程序校验。", 1.0, 4.7, 3.6, 0.85, {
      fontSize: 11, color: "BFB6A9", lineSpacingMultiple: 1.45,
    });
    txt(s, "模型不得改写票数或结论。", 1.0, 5.72, 3.6, 0.26, {
      fontSize: 10.5, bold: true, color: EMBER_LIGHT,
    });

    const blocks = [
      { no: "01", title: "阻断项 / 建议项双轨", desc: "四位评审分别列出阻断项与建议项；没有阻断项时，结论建议必须为「通过」。" },
      { no: "02", title: "主席模拟四票", desc: "每张票必须绑定专家在辩论中的实际立场，理由具体，不得凭空捏造。" },
      { no: "03", title: "程序定论", desc: "模型输出四段报告与投票 JSON；程序校验 4 票、计算结论并追加第五段。" },
    ];
    blocks.forEach((b, i) => {
      const y = 2.12 + i * 1.42;
      txt(s, b.no, 5.55, y, 0.55, 0.32, {
        fontFace: NUM_FONT, fontSize: 17, bold: true, color: EMBER,
      });
      txt(s, b.title, 6.15, y - 0.03, 6.2, 0.32, { fontSize: 15, bold: true });
      txt(s, b.desc, 6.15, y + 0.4, 6.3, 0.68, {
        fontSize: 11, color: MUTED, lineSpacingMultiple: 1.3,
      });
      if (i < blocks.length - 1) line(s, 5.55, y + 1.24, 6.95, 0, LINE, 1);
    });
    note(s, "效果：减少“因为可以更完善所以不通过”的伪阻断，让结论更聚焦、更可解释。", 6.55);
    s.addNotes("业务创新点有三个：双轨口径、四票绑定立场、程序定论。重点解释为什么要把“建议”和“阻断”分开。");
  }

  // ===== 12 技术创新 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "创新亮点" });
    header(s, "03 · 创新亮点", "技术创新：让流式输出、并发与成本都可控", "实时、可靠、安全与成本，四类问题各自有对应的工程解法。");

    const tech = [
      { icon: "stream", title: "SSE 流式 + JSON 过滤", desc: "报告正文逐段下发；<!--VOTES_JSON--> 之后的投票 JSON 永不下发。" },
      { icon: "lock", title: "原子状态抢占", desc: "条件 UPDATE + rowcount，并发启动只有一个成功，其余返回 409。" },
      { icon: "gauge", title: "双预算硬边界", desc: "10 次调用 / 900 秒总时长；超限立即终止并清理半成品。" },
      { icon: "shield", title: "结构化输出校验", desc: "标记切分、四段顺序、四票枚举；失败仅重试 1 次。" },
      { icon: "eye", title: "安全渲染", desc: "动态内容走 textContent / DOM，杜绝 innerHTML 与脚本执行。" },
    ];
    tech.forEach((it, i) => {
      let x, y, w;
      if (i < 3) {
        x = 0.7 + i * 4.08; y = 2.08; w = 3.78;
      } else {
        x = 0.7 + (i - 3) * 6.15; y = 4.06; w = 5.86;
      }
      card(s, x, y, w, 1.8);
      txt(s, `0${i + 1}`, x + w - 0.62, y + 0.22, 0.45, 0.22, {
        fontFace: NUM_FONT, fontSize: 9.5, bold: true, color: EMBER,
      });
      iconCircle(s, it.icon, x + 0.24, y + 0.26, 0.5);
      txt(s, it.title, x + 0.9, y + 0.24, w - 1.55, 0.3, { fontSize: 13, bold: true });
      txt(s, it.desc, x + 0.24, y + 0.92, w - 0.48, 0.72, {
        fontSize: 10.2, color: MUTED, lineSpacingMultiple: 1.3,
      });
      if (i >= 3) {
        txt(s, i === 3 ? "失败路径：缺标记 / 缺段 / 票数不足 → 重试 1 次" : "验收：含 <script> 的文档只显示为文本", x + 0.24, y + 1.44, w - 0.48, 0.26, {
          fontSize: 9, color: EMBER_DARK,
        });
      }
    });
    note(s, "技术创新的共同目标：让模型输出可被程序信任，让长任务可被用户看见。", 6.08);
    s.addNotes("技术亮点：流式输出但不下发投票 JSON；并发用原子更新；成本用调用次数和总时长双预算；输出用结构化校验。");
  }

  // ===== 13 状态机与可靠性 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "创新亮点" });
    header(s, "03 · 创新亮点", "一次评审，只有两种结局：完成，或可重试的失败", "状态机、清理与并发控制，保证数据不出现半成品。");

    const stateBox = (x, y, title, sub, fill, border, textColor) => {
      s.addShape("roundRect", {
        x, y, w: 2.2, h: 0.82, rectRadius: 0.06,
        fill: { color: fill }, line: { color: border, width: 1 },
      });
      txt(s, title, x + 0.12, y + 0.14, 1.96, 0.28, {
        fontSize: 13, bold: true, color: textColor, align: "center",
      });
      txt(s, sub, x + 0.12, y + 0.46, 1.96, 0.24, {
        fontFace: NUM_FONT, fontSize: 8, color: textColor === WHITE ? "F0E6DA" : MUTED, align: "center",
      });
    };
    stateBox(1.0, 2.3, "pending", "待评审", SAND, "DDD2C4", CHARCOAL);
    stateBox(1.0, 3.55, "running", "评审中", CREAM, "E8D5C7", EMBER_DARK);
    stateBox(1.0, 4.8, "done", "已完成", GREEN_BG, "C9E0D4", GREEN);
    stateBox(3.9, 3.55, "failed", "评审失败", RED_BG, "EBCFCA", RED);

    s.addShape("downArrow", { x: 1.92, y: 3.14, w: 0.34, h: 0.3, fill: { color: EMBER }, line: { color: EMBER, width: 0.5 } });
    txt(s, "启动 / 原子抢占", 2.42, 3.13, 1.5, 0.24, { fontSize: 8.5, color: MUTED });
    s.addShape("downArrow", { x: 1.92, y: 4.39, w: 0.34, h: 0.3, fill: { color: EMBER }, line: { color: EMBER, width: 0.5 } });
    txt(s, "成功落库", 2.42, 4.38, 1.2, 0.24, { fontSize: 8.5, color: MUTED });
    s.addShape("line", {
      x: 3.24, y: 3.7, w: 0.64, h: 0,
      line: { color: RED, width: 1.75, endArrowType: "triangle" },
    });
    txt(s, "异常", 3.3, 3.4, 0.6, 0.22, { fontSize: 8, color: RED, align: "center" });
    s.addShape("line", {
      x: 3.24, y: 4.22, w: 0.64, h: 0, flipH: true,
      line: { color: EMBER, width: 1.75, endArrowType: "triangle" },
    });
    txt(s, "重试", 3.34, 4.3, 0.6, 0.22, { fontSize: 8, color: EMBER, align: "center" });
    txt(s, "running / done 重复启动 → 409", 1.0, 5.86, 4.3, 0.24, { fontSize: 8.5, color: MUTED, italic: true });
    txt(s, "失败可以重试，半成品不可残留。", 1.0, 6.3, 5.8, 0.26, { fontSize: 10.5, color: MUTED, italic: true });

    const points = [
      ["check", "一致性", "成功后一次性写入消息、4 票、报告与结论。"],
      ["sync", "可恢复", "失败清理半成品，置为 failed 并返回 502。"],
      ["lock", "防并发", "原子条件更新抢占，只有一个请求真正开始评审。"],
      ["network", "抗断线", "SSE 断开不影响后台评审，结果仍会落库。"],
    ];
    points.forEach(([icon, title, desc], i) => {
      const y = 2.25 + i * 1.05;
      iconCircle(s, icon, 7.35, y + 0.03, 0.4, { pad: 0.11 });
      txt(s, title, 7.93, y - 0.02, 4.4, 0.28, { fontSize: 12.5, bold: true });
      txt(s, desc, 7.93, y + 0.3, 4.55, 0.5, { fontSize: 10.5, color: MUTED, lineSpacingMultiple: 1.25 });
    });
    s.addNotes("状态机是可靠性设计的核心：只有 pending/failed 可以启动，running/done 返回 409；失败必须清理干净，不能留下半成品。");
  }

  // ===== 14 交付现状 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "创新亮点" });
    header(s, "03 · 创新亮点", "从 P0 到 P1，评审闭环已经跑通", "后端流程、流式输出、三页前端与导出均已落地，并有测试覆盖。");

    const stats = [
      ["4+1", "智能体", "4 位评审 + 1 位主席"],
      ["9", "次标准调用", "rounds=2；重试上限 1 次"],
      ["30", "项验收场景", "AC-01 至 AC-30"],
      ["5", "段报告结构", "四段模型输出 + 程序结论"],
    ];
    stats.forEach(([num, label, sub], i) => {
      const x = 0.7 + i * 3.02;
      card(s, x, 2.06, 2.86, 1.38);
      txt(s, num, x + 0.22, 2.2, 1.0, 0.55, {
        fontFace: NUM_FONT, fontSize: 29, bold: true, color: EMBER,
      });
      txt(s, label, x + 1.1, 2.28, 1.65, 0.28, { fontSize: 11, bold: true });
      txt(s, sub, x + 1.1, 2.62, 1.68, 0.5, { fontSize: 8.5, color: MUTED, lineSpacingMultiple: 1.2 });
    });

    const panel = (x, w, title, items) => {
      card(s, x, 3.72, w, 2.5, { fill: WHITE });
      txt(s, title, x + 0.26, 3.9, w - 0.5, 0.3, { fontSize: 13, bold: true });
      items.forEach((item, i) => {
        const y = 4.34 + i * 0.31;
        iconCircle(s, "check", x + 0.26, y + 0.015, 0.2, { pad: 0.045, bg: GREEN_BG, line: GREEN_BG });
        txt(s, item, x + 0.58, y, w - 0.85, 0.24, { fontSize: 10.2, color: CHARCOAL });
      });
    };
    panel(0.7, 6.0, "已交付能力", [
      "文档上传、编码与字符上限校验",
      "两轮评审、主席四票与结论规则",
      "SSE 流式输出与三页可视化前端",
      "Markdown 报告导出",
      "失败清理、重试与并发 409",
      "调用预算、超时与 token 日志",
    ]);
    panel(6.93, 5.7, "验证体系", [
      "单元测试：结论、报告、状态机、上传、Prompt",
      "接口与集成：FakeAgent、并发、超时",
      "前端静态检查：XSS 与响应式",
      "真实 DeepSeek E2E（默认跳过）",
      "验收场景 AC-01 至 AC-30",
      "重启持久化与失败无残留",
    ]);
    note(s, "P0 与 P1 均已落地：从上传、评审到导出，可以完整演示。", 6.5);
    s.addNotes("这一页给出交付现状：P0 的后端闭环和 P1 的流式前端都已完成，测试覆盖结论规则、状态机、接口与安全。");
  }

  pres.addSection({ title: "未来展望" });

  // ===== 15 展望 =====
  {
    const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "未来展望" });
    header(s, "04 · 未来展望", "下一站：从“能评审”走向“可度量、可集成”", "先补齐演示与复盘的闭环，再进入团队流程与质量度量。");

    const horizons = [
      { tag: "近期 · P2", title: "补齐复盘能力", items: ["会话回放与角色切换", "结论人工复核备注", "评审记录检索与筛选"], result: "关键结果：评审可回看、结论可备注" },
      { tag: "中期", title: "进入团队流程", items: ["多模型路由与成本优化", "评审模板与知识库", "团队协作与权限"], result: "关键结果：团队可协作、模型可路由" },
      { tag: "长期", title: "成为质量门禁", items: ["需求质量度量", "CI / PRD 门禁", "多语言与多文档评审"], result: "关键结果：质量可度量、流程可集成" },
    ];
    horizons.forEach((h, i) => {
      const x = 0.7 + i * 4.08;
      card(s, x, 2.1, 3.78, 3.82, i === 1 ? { fill: INK, line: INK } : {});
      const fg = i === 1 ? WHITE : INK;
      const muted = i === 1 ? "BFB6A9" : MUTED;
      txt(s, h.tag, x + 0.28, 2.34, 2.8, 0.24, {
        fontSize: 9, bold: true, color: i === 1 ? EMBER_LIGHT : EMBER, charSpacing: 1.2,
      });
      txt(s, h.title, x + 0.28, 2.68, 3.0, 0.35, { fontSize: 16.5, bold: true, color: fg });
      h.items.forEach((item, j) => {
        const y = 3.3 + j * 0.66;
        s.addShape("ellipse", {
          x: x + 0.3, y: y + 0.09, w: 0.1, h: 0.1,
          fill: { color: i === 1 ? EMBER : EMBER }, line: { color: EMBER, width: 0 },
        });
        txt(s, item, x + 0.55, y, 2.95, 0.34, { fontSize: 11, color: muted });
      });
      txt(s, h.result, x + 0.28, 5.22, 3.25, 0.44, {
        fontSize: 9, color: i === 1 ? EMBER_LIGHT : EMBER_DARK, lineSpacingMultiple: 1.2,
      });
    });

    txt(s, "让需求评审成为研发流程中一个可自动运行的 quality gate。", 0.72, 6.28, 11.9, 0.4, {
      fontSize: 14, bold: true, color: EMBER_DARK, align: "center",
    });
    s.addNotes("展望分三层：近期是 P2 的复盘能力；中期是团队协作与模型路由；长期是需求质量度量与 CI 门禁。");
  }

  // ===== 16 结尾 =====
  {
    const s = pres.addSlide({ masterName: "CLOSING", sectionTitle: "未来展望" });
    s.addShape("ellipse", {
      x: 9.2, y: 3.9, w: 4.9, h: 4.9,
      fill: { color: "211D19" }, line: { color: "211D19", width: 1 },
    });
    s.addShape("ellipse", {
      x: 0.9, y: 0.85, w: 0.62, h: 0.62,
      fill: { color: EMBER }, line: { color: EMBER, width: 1 },
    });
    txt(s, "评", 0.9, 0.94, 0.62, 0.44, {
      fontSize: 16, bold: true, color: WHITE, align: "center",
    });
    txt(s, "THANK YOU", 0.96, 1.55, 3.2, 0.28, {
      fontFace: NUM_FONT, fontSize: 10, color: EMBER_LIGHT, charSpacing: 3.0, bold: true,
    });
    txt(s, "让评审会被看见，\n让结论有据可查。", 0.94, 2.05, 9.2, 1.55, {
      fontSize: 35, bold: true, color: WHITE, lineSpacingMultiple: 1.15,
    });
    txt(s, "多智能体需求评审系统 · 项目介绍 · 2026.12", 0.98, 3.92, 6.2, 0.3, {
      fontSize: 12, color: "BFB6A9",
    });
    txt(s, "谢谢聆听 · 欢迎交流", 0.98, 4.85, 5.0, 0.35, {
      fontSize: 16, bold: true, color: EMBER_LIGHT,
    });
    for (let i = 0; i < 5; i++) {
      s.addShape("ellipse", {
        x: 10.1 + i * 0.42, y: 6.45, w: 0.2, h: 0.2,
        fill: { color: i === 4 ? EMBER : "4A4038" }, line: { color: i === 4 ? EMBER : "4A4038", width: 0 },
      });
    }
    s.addNotes("收尾：回到一句话——让评审会被看见，让结论有据可查。留出问答时间。");
  }

  await pres.writeFile({ fileName: OUT });
  if (applyTheme && process.env.SKIP_THEME !== "1") {
    try {
      await applyTheme(OUT, THEME);
    } catch (e) {
      console.warn("theme skipped:", e.message);
    }
  }
  console.log("written:", OUT);
}

build().catch((err) => {
  console.error(err);
  process.exit(1);
});

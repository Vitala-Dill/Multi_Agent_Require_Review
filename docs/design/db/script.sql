-- =============================================================
-- 多智能体需求评审系统 数据库建库建表脚本
-- 版本：V1.0（2026-12-03）
-- 目标库：SQLite 3（MVP 阶段）
-- 上线切换：MySQL 8.0，类型映射与参考 DDL 见《数据库设计文档》§10 与附录 C
-- 需求基线：docs/PROJECT_PRD_V1.md V1.0 §7（数据设计）、§4.3（投票与计票）
-- 配套文件：init_data.sql（演示数据）、数据库设计文档.md
--
-- 使用方式：
--   sqlite3 review.db < docs/design/db/script.sql
--   或在 Python 中执行 conn.executescript(f.read())
--   说明：SQLite 没有 CREATE DATABASE；sqlite3 打开不存在的文件即创建数据库。
--
-- 设计约定：
--   1. 时间统一存 UTC ISO-8601 文本（秒级，例如 2026-12-03T09:00:00+00:00），由程序生成；
--   2. 枚举值由程序层校验，DDL 不设 CHECK 约束，便于后续迁移 MySQL 与调整取值；
--   3. 每个数据库连接都必须执行 PRAGMA foreign_keys = ON，否则外键与级联删除不生效；
--   4. 表名使用 review_ 前缀，避免与 SQLite 保留字及未来业务表冲突；
--   5. 三张表：review_session（会话）、agent_message（发言）、review_vote（表决）。
--      为保持三表结构，文档正文内联在 review_session，议题信息冗余在每个表决行。
-- =============================================================

PRAGMA foreign_keys = ON;

-- 可选：全新重建数据库。会删除全部数据，默认注释，确认后再手工执行。
-- DROP TABLE IF EXISTS review_vote;
-- DROP TABLE IF EXISTS agent_message;
-- DROP TABLE IF EXISTS review_session;

-- -------------------------------------------------------------
-- 表 1：review_session 评审会话表
-- 一次上传对应一条会话；文档正文直接存储在本表。
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS review_session (
    id                  TEXT    PRIMARY KEY,                  -- 会话 ID，32 位 UUID hex
    title               TEXT    NOT NULL,                     -- 会话标题，默认取文件名去扩展名
    file_name           TEXT    NOT NULL,                     -- 源文件名 basename（含扩展名）
    requirement_content TEXT    NOT NULL,                     -- 原始需求文档正文（UTF-8，≤30000 字符）
    status              TEXT    NOT NULL DEFAULT 'pending',   -- pending / running / done / failed
    verdict             TEXT,                                 -- 文档结论：通过 / 有条件通过 / 不通过；未完成时 NULL
    final_report        TEXT,                                 -- 主席最终报告 Markdown；未完成时 NULL
    rounds              INTEGER NOT NULL DEFAULT 2,           -- 评审轮数 1-3，默认 2
    create_time         TEXT    NOT NULL                      -- 创建时间，UTC ISO-8601
);

CREATE INDEX IF NOT EXISTS idx_review_session_create_time
    ON review_session(create_time DESC);

CREATE INDEX IF NOT EXISTS idx_review_session_status
    ON review_session(status);

-- -------------------------------------------------------------
-- 表 2：agent_message Agent 发言表
-- 每轮每位评审一条发言；主席不写发言，最终报告写入 review_session.final_report。
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agent_message (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,            -- 主键，自增
    session_id  TEXT    NOT NULL,                             -- 关联 review_session.id
    agent       TEXT    NOT NULL,                             -- 角色 key：product / architect / tester / ux
    agent_name  TEXT    NOT NULL,                             -- 角色中文名：产品经理 / 系统架构师 / 测试工程师 / 用户体验设计师
    round       INTEGER NOT NULL DEFAULT 1,                   -- 轮次：1 独立陈述 / 2 交叉辩论 / 3 追加辩论
    content     TEXT    NOT NULL,                             -- 该 Agent 输出的 Markdown 正文
    create_time TEXT    NOT NULL,                             -- 发言时间，UTC ISO-8601
    CONSTRAINT fk_agent_message_session
        FOREIGN KEY (session_id) REFERENCES review_session(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_agent_message_session
    ON agent_message(session_id, round, id);

-- 同一会话同一轮，每个角色只能有一条发言，防止重复写入
CREATE UNIQUE INDEX IF NOT EXISTS uq_agent_message_round
    ON agent_message(session_id, round, agent);

-- -------------------------------------------------------------
-- 表 3：review_vote 表决记录表
-- 一行 = 一位角色对一个议题的一张票；议题字段冗余在本表，保证三表结构。
-- 同一议题的所有行必须共用同一份 issue_* 与 vote_result，由程序写入时保证一致。
-- -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS review_vote (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,    -- 主键，自增
    session_id          TEXT    NOT NULL,                     -- 关联 review_session.id
    agent               TEXT    NOT NULL,                     -- 投票角色 key：product / architect / tester / ux / moderator
    agent_name          TEXT    NOT NULL,                     -- 投票角色中文名
    issue_seq           INTEGER NOT NULL,                     -- 议题序号，从 1 开始，1-6
    issue_title         TEXT    NOT NULL,                     -- 议题标题（冗余）
    issue_description   TEXT    NOT NULL,                     -- 议题问题描述与依据（冗余）
    severity            TEXT    NOT NULL,                     -- 严重程度：blocking / important / general
    proposed_resolution TEXT    NOT NULL,                     -- 建议处理方案（冗余）
    source_agents       TEXT    NOT NULL,                     -- 提出或支持该议题的角色 key，逗号分隔，例如 product,tester
    vote                TEXT    NOT NULL,                     -- 表决值：agree / conditional / oppose；主席票只能是 agree / oppose
    vote_comment        TEXT    NOT NULL,                     -- 投票理由，必须非空且不能只写投票标签
    is_tiebreak         INTEGER NOT NULL DEFAULT 0,           -- 0 评审票；1 主席平票裁决票
    vote_result         TEXT    NOT NULL DEFAULT '',          -- 议题计票结果：passed / conditional / rejected；未计票时为空字符串
    create_time         TEXT    NOT NULL,                     -- 投票时间，UTC ISO-8601
    CONSTRAINT fk_review_vote_session
        FOREIGN KEY (session_id) REFERENCES review_session(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_review_vote_session
    ON review_vote(session_id);

CREATE INDEX IF NOT EXISTS idx_review_vote_issue
    ON review_vote(session_id, issue_seq);

-- 同一议题下，每位评审最多一张普通票
CREATE UNIQUE INDEX IF NOT EXISTS uq_review_vote_agent
    ON review_vote(session_id, issue_seq, agent)
    WHERE is_tiebreak = 0;

-- 同一议题下最多一张主席裁决票（仅 2:2 平票时存在，由程序校验并写入）
CREATE UNIQUE INDEX IF NOT EXISTS uq_review_vote_tiebreak
    ON review_vote(session_id, issue_seq)
    WHERE is_tiebreak = 1;

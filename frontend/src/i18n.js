/**
 * i18n.js — NexusFlow frontend internationalization
 *
 * Usage:
 *   import { useLang, t, setLang } from '../i18n';
 *   const { lang, toggleLang } = useLang();
 *   const label = t('settings', lang);
 */

import { useState, useCallback } from 'react';

const LS_LANG_KEY = 'nexus_lang';

export function getLang() {
  try { return localStorage.getItem(LS_LANG_KEY) || 'en'; } catch { return 'en'; }
}
export function saveLang(l) {
  try { localStorage.setItem(LS_LANG_KEY, l); } catch {}
}

/**
 * Hook — returns { lang, toggleLang }.
 * Use once at the App root, then pass lang down as a prop.
 */
export function useLang() {
  const [lang, setLangState] = useState(getLang);
  const toggleLang = useCallback(() => {
    setLangState(prev => {
      const next = prev === 'zh' ? 'en' : 'zh';
      saveLang(next);
      return next;
    });
  }, []);
  return { lang, toggleLang };
}

// ── Static UI string dictionary ───────────────────────────────────────────────
const DICT = {
  // TopBar / general
  stop:             { zh: '停止',     en: 'Stop' },
  connected:        { zh: '已连接',   en: 'Connected' },
  disconnected:     { zh: '未连接',   en: 'Disconnected' },

  // Sidebar
  new_chat:         { zh: '新对话',   en: 'New Chat' },
  conversations:    { zh: '对话记录', en: 'Conversations' },
  projects:         { zh: '项目',     en: 'Projects' },
  settings:         { zh: '设置',     en: 'Settings' },
  settings_title:   { zh: '系统设置', en: 'Settings' },
  tools:            { zh: '工具库',   en: 'Tools' },
  tools_title:      { zh: '工具库 — 内置工具 / MCP / Skills', en: 'Tools — Built-in / MCP / Skills' },
  files:            { zh: '文件',     en: 'Files' },
  file_space:       { zh: '文件空间', en: 'File Space' },
  file_space_title: { zh: '文件空间 — WorkDatabase',          en: 'File Space — WorkDatabase' },
  upload_file:      { zh: '上传文件', en: 'Upload' },
  upload_file_title:{ zh: '上传文件', en: 'Upload File' },
  projects_title:   { zh: '项目管理', en: 'Projects' },
  skills:           { zh: '技能',     en: 'Skills' },

  // InputBar
  send:             { zh: '发送',     en: 'Send' },
  thinking:         { zh: '思考中…', en: 'Thinking…' },
  attach_file:      { zh: '附件',     en: 'Attach' },

  // Settings
  api_providers:    { zh: 'API 提供商', en: 'API Providers' },
  model_assignment: { zh: '模型分配',  en: 'Model Assignment' },
  save:             { zh: '保存',      en: 'Save' },
  cancel:           { zh: '取消',      en: 'Cancel' },
  test:             { zh: '测试',      en: 'Test' },

  // Planning card
  plan_title:       { zh: '执行计划',    en: 'Execution Plan' },
  confirm:          { zh: '确认执行',    en: 'Confirm' },
  skip_plan:        { zh: '跳过规划',    en: 'Skip Plan' },

  // Status
  status_running:   { zh: '执行中',    en: 'Running' },
  status_done:      { zh: '已完成',    en: 'Done' },
  status_error:     { zh: '出错',      en: 'Error' },
  status_stopped:   { zh: '已停止',    en: 'Stopped' },

  // Misc
  copy:             { zh: '复制',      en: 'Copy' },
  copied:           { zh: '已复制',    en: 'Copied' },
  delete:           { zh: '删除',      en: 'Delete' },
  search:           { zh: '搜索',      en: 'Search' },
  no_results:       { zh: '无结果',    en: 'No results' },
  loading:          { zh: '加载中…',  en: 'Loading…' },
};

/** Look up a key in the given language. Falls back to en, then the key. */
export function t(key, lang = 'en') {
  const entry = DICT[key];
  if (!entry) return key;
  return entry[lang] || entry['en'] || key;
}

// ── Mode starters & descriptions (bilingual) ─────────────────────────────────

export const MODE_CONTENT = {
  agent: {
    zh: {
      description: '三层架构: Coordinator → Manager → Worker',
      hint:        '多智能体编排 · 适合复杂任务',
      placeholder: '描述您的任务，Agent 将自动分析并执行…',
      welcome:     { title: '今天有什么任务？', sub: 'Coordinator → Manager → Worker · 工具执行 · MCP集成' },
      starters: [
        { icon: '🔍', label: '调研报告', text: '调研2025年大模型推理优化的主要技术方向（KV Cache、投机解码、MoE路由），整理成带参考链接的中文报告并保存' },
        { icon: '📊', label: '数据分析', text: '分析WorkDatabase中的CSV销售数据，计算月度环比增长率，用matplotlib生成折线图，输出完整的数据分析报告' },
        { icon: '🛠️', label: '代码重构', text: '审查当前目录下所有Python文件，找出重复代码、未使用的导入和过长函数，生成带具体建议的重构报告' },
        { icon: '📝', label: '文档整合', text: '读取WorkDatabase中的所有Markdown笔记，按主题分类、去重、整合为一份结构化的知识库文档' },
      ],
    },
    en: {
      description: '3-tier: Coordinator → Manager → Worker',
      hint:        'Multi-agent orchestration · Best for complex tasks',
      placeholder: 'Describe your task — Agent will analyse and execute automatically…',
      welcome:     { title: "What's your task today?", sub: 'Coordinator → Manager → Worker · Tool execution · MCP integration' },
      starters: [
        { icon: '🔍', label: 'Research', text: 'Research the main technical approaches to LLM inference optimisation in 2025 (KV Cache, speculative decoding, MoE routing) and produce a report with reference links' },
        { icon: '📊', label: 'Data analysis', text: 'Analyse the CSV sales data in WorkDatabase, compute month-over-month growth rates, generate a line chart with matplotlib, and output a full analysis report' },
        { icon: '🛠️', label: 'Code review', text: 'Review all Python files in the current directory, identify duplicate code, unused imports and oversized functions, and produce a refactoring report with concrete suggestions' },
        { icon: '📝', label: 'Docs merge', text: 'Read all Markdown notes in WorkDatabase, categorise by topic, deduplicate, and consolidate into a single structured knowledge-base document' },
      ],
    },
  },
  chat: {
    zh: {
      description: '直接单 LLM 对话',
      hint:        '直接对话 · 支持图像分析 · 可使用 Skills',
      placeholder: '直接与 NexusFlow 对话，可粘贴图片进行图像分析…',
      welcome:     { title: '有什么想聊的？', sub: '直接对话 · Skills参考 · 多模态输入 · MCP工具' },
      starters: [
        { icon: '💡', label: '概念解析', text: '用通俗的比喻解释注意力机制（Self-Attention）的工作原理，以及为什么它比RNN更适合长文本建模' },
        { icon: '🐍', label: '代码优化', text: '我的Python脚本要处理一个1000万行的CSV文件，现在用pandas一次性读取导致内存溢出，有什么分块处理的最佳实践？' },
        { icon: '📐', label: '方案设计', text: '为一个日活50万用户的实时推荐系统设计后端架构，需要支持特征实时更新和A/B实验，给出技术选型建议' },
        { icon: '🌍', label: '翻译润色', text: '将以下学术摘要翻译为流畅的英文，并调整为符合Nature子刊投稿风格（简洁、客观、数据驱动）' },
      ],
    },
    en: {
      description: 'Direct single-LLM conversation',
      hint:        'Direct chat · Image analysis · Skills support',
      placeholder: 'Chat directly with NexusFlow — paste an image for visual analysis…',
      welcome:     { title: "What's on your mind?", sub: 'Direct chat · Skills reference · Multimodal input · MCP tools' },
      starters: [
        { icon: '💡', label: 'Explain concept', text: "Explain how Self-Attention works using a plain-language analogy, and why it handles long sequences better than RNNs" },
        { icon: '🐍', label: 'Optimise code',   text: 'My Python script needs to process a 10 million-row CSV but loading it all with pandas causes an OOM error — what are the best practices for chunked processing?' },
        { icon: '📐', label: 'System design',   text: 'Design a backend architecture for a real-time recommendation system serving 500k daily active users, supporting live feature updates and A/B experiments — include tech stack recommendations' },
        { icon: '🌍', label: 'Translate & edit', text: "Translate the following academic abstract into fluent English and adapt it to the concise, objective, data-driven style of a Nature journal submission" },
      ],
    },
  },
  skill: {
    zh: {
      description: 'Skill-First 三层执行',
      hint:        'Skill 注入模式 · 多 Skill 协作 · 完整执行面板',
      placeholder: '描述任务，选择的 Skills 将注入执行上下文…',
      welcome:     { title: '选择技能，开始执行', sub: 'Skill注入上下文 · 多Skill协作 · MCP数据源' },
      starters: [
        { icon: '📄', label: '文献综述', text: '选择 report-compiler 技能，将WorkDatabase中的多份论文笔记整合为一篇完整的文献综述，包含摘要、主题分类和关键发现对比' },
        { icon: '🔎', label: '代码安全', text: '选择 code-reviewer 技能，对当前项目的所有Python文件做全面的安全审计，重点检查SQL注入、路径遍历和凭证硬编码' },
        { icon: '🧹', label: '数据清洗', text: '选择 data-cleaner 技能，处理WorkDatabase/raw_data.csv：处理空值、检测异常值、标准化列名，输出清洁后的数据集和质量报告' },
        { icon: '📋', label: '会议纪要', text: '选择 meeting-notes 技能，将上传的会议录音转录文本整理成结构化纪要，包含决策事项、待办列表和负责人分配' },
      ],
    },
    en: {
      description: 'Skill-First 3-tier execution',
      hint:        'Skill injection · Multi-skill collaboration · Full execution panel',
      placeholder: 'Describe your task — selected Skills will be injected into the execution context…',
      welcome:     { title: 'Select a skill, start executing', sub: 'Skill-injected context · Multi-skill collaboration · MCP data sources' },
      starters: [
        { icon: '📄', label: 'Literature review', text: 'Use the report-compiler skill to consolidate multiple paper notes from WorkDatabase into a full literature review with an abstract, theme classification and key-finding comparison' },
        { icon: '🔎', label: 'Security audit',    text: 'Use the code-reviewer skill to run a comprehensive security audit of all Python files in the project, focusing on SQL injection, path traversal and hardcoded credentials' },
        { icon: '🧹', label: 'Data cleaning',     text: 'Use the data-cleaner skill to process WorkDatabase/raw_data.csv: handle null values, detect outliers, standardise column names, and output a clean dataset with a quality report' },
        { icon: '📋', label: 'Meeting notes',     text: 'Use the meeting-notes skill to turn an uploaded meeting transcript into structured minutes with decisions, action items and owner assignments' },
      ],
    },
  },
  swarm_offtime: {
    zh: {
      description: 'DAG 并行执行 (Off-time)',
      hint:        'DAG 并行 Swarm · 层次摘要通信 · 节省 context',
      placeholder: '描述复杂目标，Swarm 将自动构建 DAG 并行执行…',
      welcome:     { title: 'DAG 并行 Swarm', sub: '任务有向无环图 · 层次摘要通信 · 最大化并发效率' },
      starters: [
        { icon: '📊', label: '行业对比研究', text: '用DAG Swarm并行分析新能源、AI芯片、医疗器械三个行业的龙头企业最新财报，各Worker独立分析后汇总为跨行业投资对比报告' },
        { icon: '🌐', label: '多源信息聚合', text: '用DAG Swarm同时抓取GitHub Trending、Hacker News、arXiv今日热门，并行处理后合并为一份技术动态日报' },
        { icon: '📂', label: '批量文件处理', text: '用DAG Swarm并行处理WorkDatabase中20个不同格式的数据文件，各Worker负责一个文件的清洗和摘要，最后汇总成统一数据集' },
        { icon: '🔀', label: '并行代码审查', text: '用DAG Swarm将项目的前端、后端、数据库三个模块分配给不同Worker并行审查，分别输出模块报告后合并为整体代码质量评估' },
      ],
    },
    en: {
      description: 'DAG parallel execution (Off-time)',
      hint:        'DAG Swarm · Hierarchical summary comms · Context-efficient',
      placeholder: 'Describe a complex goal — Swarm will automatically build a DAG and execute in parallel…',
      welcome:     { title: 'DAG Parallel Swarm', sub: 'Task DAG · Hierarchical summary comms · Maximum concurrency' },
      starters: [
        { icon: '📊', label: 'Industry comparison', text: 'Use DAG Swarm to analyse the latest earnings reports from leading companies in three sectors (EVs, AI chips, medical devices) in parallel, then consolidate into a cross-industry investment comparison report' },
        { icon: '🌐', label: 'Multi-source digest',  text: 'Use DAG Swarm to simultaneously scrape GitHub Trending, Hacker News and arXiv daily papers in parallel, then merge into a single technology briefing' },
        { icon: '📂', label: 'Batch file processing', text: "Use DAG Swarm to process 20 differently-formatted data files in WorkDatabase in parallel — each Worker handles one file's cleaning and summary — then consolidate into a unified dataset" },
        { icon: '🔀', label: 'Parallel code review',  text: 'Use DAG Swarm to assign the frontend, backend and database modules to separate Workers for parallel review, producing per-module reports that merge into an overall code quality assessment' },
      ],
    },
  },
  swarm_ontime: {
    zh: {
      description: 'On-time 实时通信',
      hint:        'Agent 实时收发消息 · 动态协作 · 最强推理能力',
      placeholder: '描述复杂目标，Agent 群将实时协作完成任务…',
      welcome:     { title: '实时协作 Swarm', sub: 'Agent实时收发消息 · 动态协作 · 最强推理能力' },
      starters: [
        { icon: '✍️', label: '协作创作',   text: '用On-time Swarm让多个Agent实时协作完成一份完整的技术白皮书：一个负责技术调研，一个负责竞品分析，一个负责撰写和整合，实时共享发现' },
        { icon: '🔄', label: '迭代优化',   text: '用On-time Swarm动态优化一个机器学习训练脚本：一个Agent执行实验、一个分析结果、一个调整超参数，三者实时协商直到达到目标指标' },
        { icon: '🕵️', label: '深度调查',   text: '用On-time Swarm对一家目标公司进行全面尽职调查：多个Agent实时分工调查财务、技术、团队、竞争格局，实时合并发现生成DD报告' },
        { icon: '🧠', label: '多角色辩论', text: '用On-time Swarm模拟投资委员会讨论：一个Agent扮演乐观派、一个悲观派、一个中立分析师，就某投资标的展开实时辩论并形成结论备忘录' },
      ],
    },
    en: {
      description: 'On-time real-time communication',
      hint:        'Agents send/receive messages in real time · Dynamic collaboration · Maximum reasoning',
      placeholder: 'Describe a complex goal — the Agent swarm will collaborate in real time to complete it…',
      welcome:     { title: 'Real-time Collaborative Swarm', sub: 'Agents communicate in real time · Dynamic collaboration · Maximum reasoning' },
      starters: [
        { icon: '✍️', label: 'Co-authoring',    text: 'Use On-time Swarm to collaboratively produce a full technical white paper: one Agent handles research, one handles competitive analysis, one writes and integrates — all sharing findings in real time' },
        { icon: '🔄', label: 'Iterative tuning', text: 'Use On-time Swarm to dynamically optimise an ML training script: one Agent runs experiments, one analyses results, one adjusts hyperparameters — all negotiating in real time until the target metric is reached' },
        { icon: '🕵️', label: 'Due diligence',   text: "Use On-time Swarm to conduct a full due-diligence investigation of a target company: multiple Agents concurrently investigate financials, tech, team and competitive landscape, merging findings in real time into a DD report" },
        { icon: '🧠', label: 'Panel debate',     text: 'Use On-time Swarm to simulate an investment committee: one Agent plays optimist, one pessimist, one neutral analyst — debating an investment thesis in real time and producing a consensus memo' },
      ],
    },
  },
};


/** Return the localised content block for a given mode and language. */
export function getModeContent(modeId, lang = 'en') {
  const entry = MODE_CONTENT[modeId];
  if (!entry) return null;
  return entry[lang] || entry['en'];
}

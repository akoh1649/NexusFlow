/**
 * constants/modes.js
 * Single source of truth for every execution mode.
 *
 * Previously duplicated across: ModeSelector, WelcomeScreen, App/TopBar,
 * LLMStatusWidget, ModelSettings. Now all import from here.
 */

export const MODES = [
  {
    id:    'agent',
    icon:  '🤖',
    label: 'Agent',
    color: '#c9623f',
    description: '三层架构: Coordinator → Manager → Worker',
    hint:  '多智能体编排 · 适合复杂任务',
    placeholder: '描述您的任务，Agent 将自动分析并执行…',
    welcome: { title: '今天有什么任务？', sub: 'Coordinator → Manager → Worker · 工具执行 · MCP集成' },
    features: [
      { i: '🤖', t: 'Coordinator' }, { i: '🧠', t: 'Manager' },
      { i: '⚙️', t: 'Worker' }, { i: '🔧', t: '工具库' }, { i: '🌐', t: 'MCP' },
    ],
    starters: [
      { icon: '🔍', label: '搜索整理', text: '搜索今日AI领域最新进展，整理成带摘要的中文报告并保存为Markdown文件' },
      { icon: '📝', label: '代码分析', text: '分析当前工作目录下所有Python文件，统计代码量并找出最复杂的函数' },
      { icon: '📊', label: '数据报告', text: '读取WorkDatabase中的CSV数据，进行统计分析并生成可视化图表和分析报告' },
      { icon: '🌐', label: 'Web爬取', text: '搜索并抓取最新的大语言模型评测基准排行榜，整理成结构化的对比表格' },
    ],
    modelFields: [
      { key: 'agent_coordinator', label: 'Coordinator', hint: '规划 + 路由任务' },
      { key: 'agent_manager',     label: 'Manager',     hint: 'TodoList 编排' },
      { key: 'agent_worker',      label: 'Worker',      hint: '实际执行任务' },
    ],
  },
  {
    id:    'chat',
    icon:  '💬',
    label: 'Chat',
    color: '#16a34a',
    description: '直接单 LLM 对话',
    hint:  '直接对话 · 支持图像分析 · 可使用 Skills',
    placeholder: '直接与 NexusFlow 对话，可粘贴图片进行图像分析…',
    welcome: { title: '有什么想聊的？', sub: '直接对话 · Skills参考 · 多模态输入 · MCP工具' },
    features: [
      { i: '💬', t: '直接对话' }, { i: '⚡', t: 'Skills' },
      { i: '🖼️', t: '多模态' }, { i: '🌐', t: 'MCP' },
    ],
    starters: [
      { icon: '💬', label: '学术问答', text: '请帮我解释Transformer架构中多头注意力机制的作用，并给出直观的类比' },
      { icon: '📊', label: '数据技巧', text: '我需要用Python处理一个大型CSV文件，有哪些高效读取和过滤数据的方法？' },
      { icon: '🧮', label: '算法设计', text: '帮我设计一个高效的多维时间序列异常检测算法，给出Python实现思路' },
      { icon: '📖', label: '论文解读', text: '帮我解读注意力机制的发展历程，从早期seq2seq到现在的Flash Attention' },
    ],
    modelFields: [
      { key: 'chat', label: 'Chat 模型', hint: '直接响应用户' },
    ],
  },
  {
    id:    'skill',
    icon:  '⚡',
    label: 'Skill',
    color: '#d97706',
    description: 'Skill-First 三层执行 (完全独立配置)',
    hint:  'Skill 注入模式 · 多 Skill 协作 · 完整执行面板',
    placeholder: '描述任务，选择的 Skills 将注入执行上下文…',
    welcome: { title: '选择技能，开始执行', sub: 'Skill注入上下文 · 多Skill协作 · MCP数据源' },
    features: [
      { i: '⚡', t: 'Skill注入' }, { i: '🔗', t: '多Skill链' },
      { i: '📁', t: 'WorkDatabase' }, { i: '🌐', t: 'MCP' },
    ],
    starters: [
      { icon: '📄', label: 'PDF处理',    text: '使用pdf-processing技能，提取工作目录中所有PDF文件的文本内容并合并成一份摘要报告' },
      { icon: '📊', label: '数据分析',   text: '使用data-analysis技能对工作目录中的CSV数据进行统计分析，生成可视化图表' },
      { icon: '🗄️', label: '数据库操作', text: '使用database-ops技能创建SQLite数据库，插入示例数据并运行查询分析' },
      { icon: '📁', label: '文件整理',   text: '使用file-organizer技能整理工作目录中的文件，按类型分类并生成目录清单' },
    ],
    modelFields: [
      { key: 'skill_coordinator', label: 'Coordinator', hint: '规划 + 路由' },
      { key: 'skill_manager',     label: 'Manager',     hint: 'TodoList 编排' },
      { key: 'skill_worker',      label: 'Worker',      hint: 'Skill-First 执行' },
    ],
  },
  {
    id:    'swarm_offtime',
    icon:  '⏸',
    label: 'Swarm · DAG',
    color: '#2563eb',
    description: 'DAG 并行执行 (Off-time)',
    hint:  'DAG 并行 Swarm · 层次摘要通信 · 节省 context',
    placeholder: '描述复杂目标，Swarm 将自动构建 DAG 并行执行…',
    welcome: { title: 'DAG 并行 Swarm', sub: '任务有向无环图 · 层次摘要通信 · 最大化并发效率' },
    features: [
      { i: '🔀', t: 'DAG调度' }, { i: '⏸', t: 'Off-time批量' },
      { i: '📝', t: '摘要压缩' }, { i: '🌐', t: 'MCP' },
    ],
    starters: [
      { icon: '📊', label: 'DAG并行分析', text: '用DAG Swarm并行分析5个不同行业的最新财报，每个Agent独立分析，最后汇总成综合投资报告' },
      { icon: '🔬', label: '多文档研究',  text: '将工作目录中的多份研究论文分配给不同Worker Agent并行阅读，提取关键结论后合并成综述' },
      { icon: '📰', label: '多源新闻',    text: '用DAG Swarm并行抓取5个不同新闻网站的今日头条，整合去重后生成全局新闻摘要' },
      { icon: '🔀', label: '并行处理',    text: '用DAG Swarm同时处理10个不同格式的数据文件，标准化后汇总成统一数据库' },
    ],
  },
  {
    id:    'swarm_ontime',
    icon:  '🔥',
    label: 'Swarm · Live',
    color: '#ea580c',
    description: 'On-time 实时通信',
    hint:  'Agent 实时收发消息 · 动态协作 · 最强推理能力',
    placeholder: '描述复杂目标，Agent 群将实时协作完成任务…',
    welcome: { title: '实时协作 Swarm', sub: 'Agent实时收发消息 · 动态协作 · 最强推理能力' },
    features: [
      { i: '⚡', t: 'On-time实时' }, { i: '📬', t: 'Agent收件箱' },
      { i: '🔄', t: '动态路由' }, { i: '🌐', t: 'MCP' },
    ],
    starters: [
      { icon: '⚡', label: '实时协作写作', text: '用On-time Swarm让多个Agent实时协作撰写一份完整的市场分析报告' },
      { icon: '🔄', label: '动态任务分解', text: '用On-time Swarm动态分解和执行一个复杂的数据处理管道，Agent实时沟通调整执行策略' },
      { icon: '📬', label: '实时数据汇聚', text: '用On-time Swarm让Agent群实时协作爬取和分析多个网站，动态分配任务并实时共享发现' },
      { icon: '🧩', label: '协同推理',    text: '用On-time Swarm部署推理Agent群，实时协商解决复杂的多步骤逻辑推理问题' },
    ],
  },
];

// Swarm model fields shared by both swarm modes
export const SWARM_MODEL_FIELDS = [
  { key: 'swarm_planner', label: 'Planner', hint: '规划 DAG 结构' },
  { key: 'swarm_manager', label: 'Critic',  hint: '审核规划质量 (可选，默认同 Planner)' },
  { key: 'swarm_worker',  label: 'Worker',  hint: '并行任务执行' },
];

/** Quick O(1) lookup */
export const MODE_BY_ID = Object.fromEntries(MODES.map(m => [m.id, m]));

/** Map UI mode id → { mode, commMode } that the WS bridge expects */
export function uiModeToApp(uiMode) {
  if (uiMode === 'swarm_offtime') return { mode: 'swarm', commMode: 'offtime' };
  if (uiMode === 'swarm_ontime')  return { mode: 'swarm', commMode: 'ontime' };
  return { mode: uiMode, commMode: null };
}

/** LLM execution phase display info — bilingual labels */
export const LLM_PHASES = {
  coordinating:     { icon: '🤖', zh: '协调器',         en: 'Coordinating',    color: '#c9623f' },
  planning:         { icon: '🧠', zh: '规划中',         en: 'Planning',        color: '#c9623f' },
  plan_ready:       { icon: '📋', zh: '方案就绪',       en: 'Plan ready',      color: '#d97706' },
  awaiting_confirm: { icon: '📋', zh: '等待确认',       en: 'Awaiting confirm',color: '#d97706' },
  executing:        { icon: '⚙️', zh: '工作者执行',     en: 'Executing',       color: '#16a34a' },
  summarizing:      { icon: '✍️', zh: '生成回复',       en: 'Summarising',     color: '#0ea5e9' },
  awaiting_answer:  { icon: '🚨', zh: 'Agent 需要回答', en: 'Agent needs input',color: '#d97706' },
  error:            { icon: '⚠️', zh: '出现错误',       en: 'Error',           color: '#dc2626' },
};

/** Get localised phase label */
export function getPhaseLabel(phase, lang = 'zh') {
  const entry = LLM_PHASES[phase];
  if (!entry) return phase;
  return (entry[lang] || entry['zh'] || phase);
}

/** Shorten a model name for compact display */
export function abbreviateModel(model = '') {
  return model
    // Anthropic — newest first
    .replace(/^claude-opus-4-6$/,        'opus-4.6')
    .replace(/^claude-sonnet-4-6$/,      'sonnet-4.6')
    .replace(/^claude-opus-4-5-\d+$/,    'opus-4.5')
    .replace(/^claude-sonnet-4-5-\d+$/,  'sonnet-4.5')
    .replace(/^claude-haiku-4-5-\d+$/,   'haiku-4.5')
    .replace(/^claude-3-7-sonnet-\d+$/,  'claude-3.7')
    .replace(/^claude-3-5-sonnet-\d+$/,  'claude-3.5s')
    .replace(/^claude-3-5-haiku-\d+$/,   'claude-3.5h')
    .replace(/^claude-3-haiku-\d+$/,     'claude-3h')
    .replace(/^claude-3-opus-\d+$/,      'claude-3-opus')
    .replace(/^claude-(\d)/g,            'claude-$1')
    // OpenAI GPT-5 family
    .replace(/^gpt-5\.4$/,               'gpt-5.4')
    .replace(/^gpt-5\.2$/,               'gpt-5.2')
    .replace(/^gpt-5-mini$/,             'gpt-5-mini')
    .replace(/^gpt-5$/,                  'gpt-5')
    // OpenAI GPT-4.1 family
    .replace(/^gpt-4\.1-nano$/,          'gpt-4.1-nano')
    .replace(/^gpt-4\.1-mini$/,          'gpt-4.1-mini')
    .replace(/^gpt-4\.1$/,               'gpt-4.1')
    // OpenAI GPT-4o
    .replace(/^chatgpt-4o-latest$/,      '4o-latest')
    .replace(/^gpt-4o-mini$/,            'gpt-4o-mini')
    .replace(/^gpt-4o$/,                 'gpt-4o')
    // OpenAI o-series
    .replace(/^o4-mini$/,                'o4-mini')
    .replace(/^o3-pro$/,                 'o3-pro')
    .replace(/^o([134])(-\w+)?$/,        'o$1$2')
    .replace(/^gpt-4-/,                  'gpt4-')
    // DeepSeek
    .replace(/^deepseek-chat$/,          'ds-chat')
    .replace(/^deepseek-reasoner$/,      'ds-r1')
    .replace(/^deepseek-/,              'ds-')
    // Moonshot / Kimi
    .replace(/^kimi-k2-\S+$/,           'kimi-k2')
    .replace(/^kimi-k1\.5-\S+$/,        'kimi-k1.5')
    .replace(/^moonshot-v(\d+)-(\w+)$/, 'kimi-v$1-$2')
    .replace(/^moonshot-/,              'kimi-')
    // GLM / Z.ai — dot-notation newer models first
    .replace(/^glm-z1-(\w+)$/,          'z1-$1')
    .replace(/^glm-(\d+\.\d+)-(\w+)$/,  'glm-$1-$2')
    .replace(/^glm-(\d+\.\d+)$/,        'glm-$1')
    .replace(/^glm-4-(\w+)$/,           'glm4-$1')
    .replace(/^glm-/,                   'glm-')
    // Google Gemini — handle 3.x, 2.5, 2.0 with preview suffixes
    .replace(/^gemini-3\.1-pro-preview$/,        'gem-3.1-pro')
    .replace(/^gemini-3\.1-flash-lite-preview$/,  'gem-3.1-fl-lt')
    .replace(/^gemini-3-flash-preview$/,          'gem-3-flash')
    .replace(/^gemini-(\d+\.\d+)-([\w-]+)$/,     'gem-$1-$2')
    .replace(/^gemini-/,                          'gem-')
    .slice(0, 18);
}

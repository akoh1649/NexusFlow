/**
 * App.jsx — NexusFlow v25
 * Redesigned layout: icon-rail sidebar + wider chat + rebuilt TopBar.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Sidebar }         from './components/Sidebar';
import { ChatMessage }     from './components/ChatMessage';
import { InputBar }        from './components/InputBar';
import { WelcomeScreen }   from './components/WelcomeScreen';
import { ToolSpace }       from './components/ToolSpace';
import { ToolsPanel }      from './components/ToolsPanel';
import { FileUploadPanel } from './components/FileUploadPanel';
import { PlanningCard }    from './components/PlanningCard';
import { SwarmGraph }      from './components/SwarmGraph';
import { SkillGraph }      from './components/SkillGraph';
import { ProjectPanel }    from './components/ProjectPanel';
import SettingsPanel       from './components/settings/SettingsPanel';
import { AgentMonitorPanel } from './components/AgentMonitorPanel';
import { useAgentState }   from './hooks/useAgentState';
import { useConversations } from './hooks/useConversations';
import { MODE_BY_ID, getPhaseLabel } from './constants/modes';
import { modeToAppState }  from './components/ModeSelector';
import { theme, BODY_TEXTURE } from './theme';
import { Dots }            from './ui';
import { useLang, t }      from './i18n';

const GLOBAL_CSS = `
  @keyframes bounce  { 0%,80%,100%{transform:translateY(0);opacity:.5}40%{transform:translateY(-4px);opacity:1} }
  @keyframes spin    { from{transform:rotate(0deg)}to{transform:rotate(360deg)} }
  @keyframes fadeIn  { from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:translateY(0)} }
  @keyframes slideUp { from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:translateY(0)} }
  @keyframes pulse   { 0%,100%{opacity:1}50%{opacity:.35} }
  @keyframes shimmer { 0%{background-position:-240% 0}100%{background-position:240% 0} }
  * { box-sizing:border-box; margin:0; padding:0 }
  body {
    background-color:${theme.bg};
    background-image:${BODY_TEXTURE};
    color:${theme.textPrimary};
    font-family:${theme.fontSans};
    font-size:${theme.fsMd};
    line-height:1.55;
  }
  ::-webkit-scrollbar { width:4px; height:4px }
  ::-webkit-scrollbar-track { background:transparent }
  ::-webkit-scrollbar-thumb { background:rgba(0,0,0,0.13); border-radius:99px }
  ::-webkit-scrollbar-thumb:hover { background:rgba(0,0,0,0.22) }
  ::selection { background:rgba(72,86,185,0.18); color:#1c1710 }
  textarea,button,select,input { font-family:inherit }
  a { color:${theme.textAccent} }
  li { list-style:none }
`;

// ─── Status pill ──────────────────────────────────────────────────────────────
function StatusPill({ phase, lang }) {
  const label = getPhaseLabel(phase, lang);
  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 6,
      padding: '3px 10px', borderRadius: 99,
      background: theme.bgSurface,
      border: `1px solid ${theme.border}`,
      fontSize: theme.fsXs, color: theme.textSecondary,
      flexShrink: 0,
    }}>
      <Dots color={theme.accent} />
      <span style={{ color: theme.textMuted }}>{label}</span>
    </div>
  );
}

// ─── TopBar ───────────────────────────────────────────────────────────────────
function TopBar({ title, running, uiMode, llmStatus, onStop, connected, lang, onToggleLang }) {
  const mode = MODE_BY_ID[uiMode];

  return (
    <header style={{
      height: 48, padding: '0 18px',
      borderBottom: `1px solid ${theme.border}`,
      background: theme.bg,
      display: 'flex', alignItems: 'center', gap: 10,
      flexShrink: 0,
    }}>
      {/* Title breadcrumb */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8, flex: 1, minWidth: 0,
      }}>
        {/* Mode badge — coloured dot */}
        {mode && (
          <div style={{
            width: 8, height: 8, borderRadius: '50%', flexShrink: 0,
            background: mode.color || theme.accent,
          }} />
        )}
        <span style={{
          fontSize: theme.fsMd, fontWeight: title ? 500 : 400,
          color: title ? theme.textSecondary : theme.textMuted,
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
        }}>
          {title || (lang === 'en' ? 'New chat' : '新对话')}
        </span>
        {mode && (
          <span style={{
            fontSize: theme.fsXs, color: theme.textMuted,
            padding: '1px 7px', borderRadius: 99,
            background: theme.bgSurface, border: `1px solid ${theme.border}`,
            flexShrink: 0, letterSpacing: '0.02em', fontWeight: 500,
          }}>
            {mode.label}
          </span>
        )}
      </div>

      {/* Running phase pill */}
      {running && llmStatus?.active && (
        <StatusPill phase={llmStatus.phase} lang={lang} />
      )}

      {/* Connection indicator */}
      <div title={connected ? (lang === 'en' ? 'Connected' : '已连接') : (lang === 'en' ? 'Disconnected' : '未连接')}
        style={{
          width: 7, height: 7, borderRadius: '50%', flexShrink: 0,
          background: connected ? theme.success : theme.danger,
          opacity: 0.85,
        }} />

      {/* Language toggle */}
      <button
        onClick={onToggleLang}
        title={lang === 'zh' ? 'Switch to English' : '切换到中文'}
        style={{
          padding: '3px 9px', borderRadius: theme.r,
          border: `1px solid ${theme.border}`,
          background: 'transparent',
          color: theme.textMuted, fontSize: theme.fsSm, fontWeight: 600,
          cursor: 'pointer', fontFamily: 'inherit',
          letterSpacing: '0.03em', transition: theme.transition, flexShrink: 0,
        }}
        onMouseEnter={e => { e.currentTarget.style.borderColor = theme.borderStrong; e.currentTarget.style.color = theme.textSecondary; }}
        onMouseLeave={e => { e.currentTarget.style.borderColor = theme.border; e.currentTarget.style.color = theme.textMuted; }}>
        {lang === 'zh' ? 'EN' : '中'}
      </button>

      {/* Stop button */}
      {running && (
        <button onClick={onStop}
          style={{
            padding: '5px 13px', borderRadius: theme.r,
            border: `1px solid ${theme.dangerBorder}`,
            background: theme.dangerBg,
            color: theme.danger, fontSize: theme.fsSm, fontWeight: 600,
            cursor: 'pointer', fontFamily: 'inherit',
            display: 'flex', alignItems: 'center', gap: 6,
            animation: 'pulse 1.8s ease infinite',
            transition: theme.transition, flexShrink: 0,
          }}
          onMouseEnter={e => { e.currentTarget.style.background = 'rgba(190,45,50,0.16)'; }}
          onMouseLeave={e => { e.currentTarget.style.background = theme.dangerBg; }}>
          <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
            <rect x="1.5" y="1.5" width="7" height="7" rx="1.5" fill="currentColor"/>
          </svg>
          {t('stop', lang)}
        </button>
      )}
    </header>
  );
}

// ─── App ──────────────────────────────────────────────────────────────────────
export default function App() {
  const [models, setModels] = useState({
    agent: { coordinator: '', manager: '', worker: '' },
    chat:  { coordinator: '' },
    skill: { coordinator: '', manager: '', worker: '' },
    swarm: { coordinator: '', manager: '', worker: '' },
  });
  const [uiMode, setUiMode]           = useState('agent');
  const [inputValue, setInputValue]   = useState('');
  const [selectedSkills, setSelectedSkills] = useState([]);
  const [attachedFiles, setAttachedFiles]   = useState([]);
  const [toolSpaceOpen, setToolSpaceOpen]   = useState(false);
  const [toolsPanelOpen, setToolsPanelOpen] = useState(false);
  const [uploadOpen, setUploadOpen]         = useState(false);
  const [projectsOpen, setProjectsOpen]     = useState(false);
  const [settingsOpen, setSettingsOpen]     = useState(false);
  const [agentMonOpen, setAgentMonOpen]     = useState(false);

  // ── Agent Booster toggle — persisted in localStorage ──────────────────────
  const [boostActive, setBoostActive] = useState(() => {
    try { return localStorage.getItem('nexus_boost_active') === '1'; } catch { return false; }
  });
  const toggleBoost = () => setBoostActive(prev => {
    const next = !prev;
    try { localStorage.setItem('nexus_boost_active', next ? '1' : '0'); } catch {}
    return next;
  });

  const { lang, toggleLang } = useLang();

  const modelsRef        = useRef(models);
  const uiModeRef        = useRef(uiMode);
  const modeRef          = useRef('agent');
  const activeConvRef    = useRef(null);
  const swarmCommModeRef = useRef('offtime');
  const refreshModelsRef = useRef(null);
  const bottomRef        = useRef(null);

  useEffect(() => { modelsRef.current = models; }, [models]);
  useEffect(() => { uiModeRef.current = uiMode; }, [uiMode]);

  const { mode, commMode: swarmCommMode } = modeToAppState(uiMode);
  useEffect(() => { modeRef.current = mode; }, [mode]);
  useEffect(() => { swarmCommModeRef.current = swarmCommMode; }, [swarmCommMode]);

  const {
    conversations, activeId, setActiveId, messages,
    createConversation, deleteConversation, renameConversation,
    addMessage, updateMessageById,
  } = useConversations();
  useEffect(() => { activeConvRef.current = activeId; }, [activeId]);

  const handleConfigReloaded = useCallback(() => {
    if (refreshModelsRef.current) refreshModelsRef.current();
  }, []);

  const {
    running, pendingPlan, swarmTasks, swarmStatuses, swarmResults,
    swarmWorkers, swarmInboxLog, llmStatus, taskNotifyCount, tokenStats,
    newTaskEvent, setTaskNotifyCount, setPendingPlan, resetRunState,
    skillTasks, skillStatuses, skillResults, skillSkills,
    suggestMode, setSuggestMode,
    runTask, runChat, runSkill, runSwarm, confirmPlan, skipPlanning,
    resetChat, sendAnswer, stopTask, connected,
  } = useAgentState({
    activeConvRef, modelsRef, uiModeRef, modeRef,
    addMessage, updateMessageById,
    onConfigReloaded: handleConfigReloaded, lang,
  });

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages]);

  const prevUiModeRef = useRef(uiMode);
  useEffect(() => {
    if (prevUiModeRef.current !== uiMode && mode === 'chat') resetChat();
    prevUiModeRef.current = uiMode;
    // M4: clear escalation banner whenever the user changes mode
    if (prevUiModeRef.current !== uiMode) setSuggestMode(null);
  }, [uiMode, mode, resetChat]);

  const handleSend = useCallback(async (text, images = [], skills = [], files = []) => {
    const trimmed = text.trim();
    if (!trimmed && images.length === 0 && files.length === 0) return;
    if (running) return;
    let convId = activeId;
    if (!convId) {
      const conv = await createConversation((trimmed || 'Image task').slice(0, 28));
      convId = conv.id; activeConvRef.current = convId;
    } else {
      renameConversation(convId, (trimmed || 'Image task').slice(0, 28));
    }
    addMessage(convId, {
      id: crypto.randomUUID(), role: 'user', type: 'user', content: trimmed,
      images: images.map(img => ({ dataUrl: `data:${img.mime};base64,${img.data}`, mime: img.mime })),
      skills, timestamp: Date.now(),
    });
    setInputValue('');
    const m = modelsRef.current;
    // Prepend the booster skill when Boost is active (only if not already present)
    const BOOSTER = 'nexus-agent-booster';
    const boostedSkills = boostActive && !skills.includes(BOOSTER)
      ? [BOOSTER, ...skills]
      : skills;
    if      (mode === 'chat')  runChat(trimmed, convId, m.chat, images, files, lang, boostedSkills);
    else if (mode === 'skill') runSkill(trimmed, convId, m.skill, boostedSkills, files, lang, []);
    else if (mode === 'swarm') runSwarm(trimmed, convId, m.swarm, files, false, swarmCommModeRef.current, lang, boostedSkills);
    else                       runTask(trimmed, convId, m.agent, files, lang, boostedSkills);
    setAttachedFiles([]);
  }, [running, activeId, mode, lang, createConversation, renameConversation, addMessage, runTask, runChat, runSkill, runSwarm]);

  const handleSelectConv  = useCallback(id => { setActiveId(id); activeConvRef.current = id; resetRunState(); setSuggestMode(null); }, [setActiveId, resetRunState, setSuggestMode]);
  const handleToggleSkill = useCallback(name => setSelectedSkills(p => p.includes(name) ? p.filter(n => n !== name) : [...p, name]), []);
  const handleToggleFile  = useCallback(name => setAttachedFiles(p => p.includes(name) ? p.filter(n => n !== name) : [...p, name]), []);

  const activeConv  = conversations.find(c => c.id === activeId);
  const showWelcome = messages.length === 0 && !running && !pendingPlan;
  const isSwarm     = mode === 'swarm';
  const isSkill     = mode === 'skill';

  return (
    <div style={{ display: 'flex', height: '100vh', background: theme.bg, fontFamily: theme.fontSans, overflow: 'hidden' }}>
      <style>{GLOBAL_CSS}</style>

      {/* ── Sidebar ──────────────────────────────────────────────────────── */}
      <Sidebar
        conversations={conversations} activeId={activeId}
        onSelect={handleSelectConv} onNew={() => createConversation()}
        onDelete={deleteConversation} onRename={renameConversation}
        models={models} setModels={setModels}
        uiMode={uiMode} connected={connected}
        onSettings={()     => setSettingsOpen(true)}
        onToolsPanel={()   => setToolsPanelOpen(true)}
        onToolSpace={()    => setToolSpaceOpen(true)}
        onUpload={()       => setUploadOpen(true)}
        onProjects={()     => { setProjectsOpen(true); setTaskNotifyCount(0); }}
        taskNotifyCount={taskNotifyCount}
        onAgentMonitor={() => setAgentMonOpen(true)}
        onExposeRefreshModels={fn => { refreshModelsRef.current = fn; }}
        lang={lang}
      />

      {/* ── Main ─────────────────────────────────────────────────────────── */}
      <main style={{ flex: 1, display: 'flex', flexDirection: 'column', background: theme.bg, overflow: 'hidden', position: 'relative' }}>

        <TopBar
          title={activeConv?.title}
          running={running}
          uiMode={uiMode}
          llmStatus={llmStatus}
          onStop={stopTask}
          connected={connected}
          lang={lang}
          onToggleLang={toggleLang}
        />

        {/* ── Scrollable content ───────────────────────────────────────── */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '20px 24px 8px', position: 'relative' }}>

          {/* Swarm graph */}
          {isSwarm && swarmTasks.length > 0 && (
            <div style={{ marginBottom: 18, width: '100%' }}>
              <SwarmGraph
                tasks={swarmTasks}
                taskStatuses={swarmStatuses}
                taskResults={swarmResults}
                workers={swarmWorkers}
              />
              {swarmCommMode === 'ontime' && swarmInboxLog.length > 0 && (
                <div style={{
                  marginTop: 8,
                  background: theme.bgSurface,
                  border: `1px solid ${theme.border}`,
                  borderRadius: theme.rMd,
                  padding: '8px 12px',
                  maxHeight: 140, overflowY: 'auto',
                }}>
                  <div style={{ fontSize: theme.fsXs, fontWeight: 600, color: theme.textMuted, letterSpacing: '0.08em', textTransform: 'uppercase', marginBottom: 5, fontFamily: theme.fontMono }}>
                    实时消息日志
                  </div>
                  {swarmInboxLog.map(msg => (
                    <div key={msg.id} style={{ fontSize: theme.fsSm, padding: '2px 0', display: 'flex', gap: 10, borderBottom: `1px solid ${theme.borderLight}` }}>
                      <span style={{ color: theme.textMuted, flexShrink: 0, fontSize: theme.fsXs, fontFamily: theme.fontMono }}>
                        {new Date(msg.ts).toLocaleTimeString('zh', { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
                      </span>
                      <span style={{ color: theme.textAccent }}>{msg.text}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Skill graph */}
          {isSkill && (skillSkills.length > 0 || skillTasks.length > 0) && (
            <div style={{ marginBottom: 18, maxWidth: 880, margin: '0 auto 18px' }}>
              <SkillGraph
                tasks={skillTasks}
                taskStatuses={skillStatuses}
                taskResults={skillResults}
                skillSkills={skillSkills}
              />
            </div>
          )}

          {/* Chat area */}
          <div style={{ maxWidth: 820, margin: '0 auto' }}>
            {showWelcome
              ? <WelcomeScreen uiMode={uiMode} onStarter={txt => setInputValue(txt)} lang={lang} />
              : (
                <>
                  {messages.map((msg, i) => (
                    <div key={msg.id} style={{
                      animation: 'fadeIn 0.22s ease both',
                      animationDelay: `${Math.min(i * 0.02, 0.08)}s`,
                    }}>
                      <ChatMessage msg={msg} onAnswer={sendAnswer} />
                    </div>
                  ))}
                  {pendingPlan && (
                    <div style={{ marginTop: 14, animation: 'slideUp 0.24s ease' }}>
                      <PlanningCard
                        plan={pendingPlan.plan}
                        message={pendingPlan.message}
                        lang={lang}
                        onConfirm={editedTasks => { confirmPlan(editedTasks); setPendingPlan(null); }}
                        onSkip={() => { skipPlanning(); setPendingPlan(null); }}
                      />
                    </div>
                  )}
                  <div ref={bottomRef} style={{ height: 24 }} />
                </>
              )
            }
          </div>
        </div>

        {/* ── M4: Mode escalation suggestion banner ───────────────────── */}
        {suggestMode && mode === 'chat' && (
          <div style={{
            margin: '0 20px 8px', padding: '10px 14px',
            borderRadius: 10, display: 'flex', alignItems: 'center', gap: 10,
            background: 'rgba(72,86,185,0.09)', border: '1px solid rgba(72,86,185,0.28)',
            fontSize: 13, lineHeight: 1.5, flexShrink: 0,
          }}>
            <span style={{ fontSize: 16, flexShrink: 0 }}>
              {suggestMode.mode === 'swarm' ? '🌐' : '🤖'}
            </span>
            <span style={{ flex: 1, color: 'var(--text-secondary, #555)' }}>
              {lang === 'zh' ? suggestMode.reason_zh : suggestMode.reason_en}
            </span>
            <button
              onClick={() => {
                const modeMap = { agent: 'agent_code', swarm: 'swarm_offtime' };
                setUiMode(modeMap[suggestMode.mode] || 'agent_code');
                setSuggestMode(null);
              }}
              style={{
                padding: '4px 12px', borderRadius: 6, border: 'none', cursor: 'pointer',
                background: 'rgba(72,86,185,0.85)', color: '#fff',
                fontSize: 12, fontWeight: 700, flexShrink: 0, fontFamily: 'inherit',
              }}>
              {lang === 'zh'
                ? (suggestMode.mode === 'swarm' ? '切换 Swarm' : '切换 Agent')
                : (suggestMode.mode === 'swarm' ? 'Switch to Swarm' : 'Switch to Agent')}
            </button>
            <button
              onClick={() => setSuggestMode(null)}
              style={{
                background: 'none', border: 'none', cursor: 'pointer',
                color: 'var(--text-muted, #999)', fontSize: 16, padding: '0 2px', flexShrink: 0,
              }}>×</button>
          </div>
        )}

        {/* ── InputBar ─────────────────────────────────────────────────── */}
        <InputBar
          value={inputValue} onChange={setInputValue}
          attachedFiles={attachedFiles}
          onToggleFile={handleToggleFile}
          onClearFiles={() => setAttachedFiles([])}
          onSend={handleSend}
          tokenStats={tokenStats}
          onAnswer={sendAnswer}
          selectedSkills={selectedSkills}
          onToggleSkill={handleToggleSkill}
          onClearSkills={() => setSelectedSkills([])}
          onResetChat={() => resetChat()}
          disabled={running}
          llmStatus={llmStatus}
          mode={mode}
          uiMode={uiMode}
          onUiModeChange={setUiMode}
          lang={lang}
          boostActive={boostActive}
          onToggleBoost={toggleBoost}
        />
      </main>

      {/* ── Modals / Drawers ─────────────────────────────────────────────── */}
      {settingsOpen  && <SettingsPanel onClose={() => setSettingsOpen(false)} />}
      <ToolSpace      open={toolSpaceOpen}  onClose={() => setToolSpaceOpen(false)} />
      <ToolsPanel     open={toolsPanelOpen} onClose={() => setToolsPanelOpen(false)} />
      {agentMonOpen  && <AgentMonitorPanel onClose={() => setAgentMonOpen(false)} lang={lang} />}
      <FileUploadPanel
        open={uploadOpen} onClose={() => setUploadOpen(false)}
        onQuickAttach={name => {
          if (!attachedFiles.includes(name)) setAttachedFiles(p => [...p, name]);
          setUploadOpen(false);
        }}
      />
      <ProjectPanel open={projectsOpen} onClose={() => setProjectsOpen(false)} newTaskEvent={newTaskEvent} />
    </div>
  );
}

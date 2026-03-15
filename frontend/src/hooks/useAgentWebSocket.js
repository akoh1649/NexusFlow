import { useCallback, useEffect, useRef, useState } from 'react';

const WS_BASE = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;

export function useAgentWebSocket({ onEvent }) {
  const wsRef = useRef(null);
  const sessionRef = useRef(null);
  const reconnectTimer = useRef(null);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  const [connected, setConnected] = useState(false);

  const connect = useCallback(() => {
    const sessionId = sessionRef.current || crypto.randomUUID();
    sessionRef.current = sessionId;

    const ws = new WebSocket(`${WS_BASE}/${sessionId}`);
    wsRef.current = ws;

    ws.onopen = () => {
      setConnected(true);
      if (reconnectTimer.current) {
        clearTimeout(reconnectTimer.current);
        reconnectTimer.current = null;
      }
    };

    ws.onmessage = (e) => {
      try {
        const evt = JSON.parse(e.data);
        onEventRef.current(evt);
      } catch (err) {
        console.error('WS parse error', err);
      }
    };

    ws.onclose = () => {
      setConnected(false);
      wsRef.current = null;
      reconnectTimer.current = setTimeout(connect, 2000);
    };

    ws.onerror = () => { ws.close(); };
  }, []);

  useEffect(() => {
    connect();
    return () => {
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current);
      wsRef.current?.close();
    };
  }, [connect]);

  const send = useCallback((data) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(data));
    }
  }, []);

  // ── Agent mode ──────────────────────────────────────────────────────────────
  const runTask = useCallback((content, conversationId, models, attachedFiles = [], lang = 'zh', skillNames = [], mcpNames = []) => {
    send({ type: 'run', content, conversation_id: conversationId, models,
           attached_files: attachedFiles, lang,
           skill_names: skillNames, mcp_names: mcpNames });
  }, [send]);

  // ── Chat mode ───────────────────────────────────────────────────────────────
  const runChat = useCallback((content, conversationId, models, images = [], attachedFiles = [], lang = 'zh', skillNames = [], mcpNames = []) => {
    send({
      type: 'run_chat', content,
      conversation_id: conversationId, models,
      images, attached_files: attachedFiles, lang,
      skill_names: skillNames, mcp_names: mcpNames,
    });
  }, [send]);

  const resetChat = useCallback(() => { send({ type: 'reset_chat' }); }, [send]);

  // ── Skill mode ──────────────────────────────────────────────────────────────
  const runSkill = useCallback((content, conversationId, models, skillNames = [], attachedFiles = [], lang = 'zh', mcpNames = []) => {
    send({
      type: 'run_skill', content,
      conversation_id: conversationId, models,
      skill_names: skillNames, mcp_names: mcpNames, attached_files: attachedFiles, lang,
    });
  }, [send]);

  // ── Swarm mode (multi-agent parallel DAG) ───────────────────────────────────
  const runSwarm = useCallback((content, conversationId, models, attachedFiles = [], skipPlanning = false, commMode = 'offtime', lang = 'zh', skillNames = [], mcpNames = []) => {
    send({
      type: 'run_swarm', content,
      conversation_id: conversationId, models,
      attached_files: attachedFiles, skip_planning: skipPlanning,
      comm_mode: commMode, lang,
      skill_names: skillNames, mcp_names: mcpNames,
    });
  }, [send]);

  // ── Planning confirmations ──────────────────────────────────────────────────
  const confirmPlan = useCallback((editedTasks) => {
    send({ type: 'confirm_plan', tasks: editedTasks || null });
  }, [send]);
  const skipPlanning = useCallback(() => { send({ type: 'skip_planning' }); }, [send]);

  // ── Common ──────────────────────────────────────────────────────────────────
  const sendAnswer = useCallback((answer) => { send({ type: 'answer', content: answer }); }, [send]);
  const stopTask   = useCallback(() => { send({ type: 'stop' }); }, [send]);

  return {
    connected,
    runTask, runChat, runSkill, runSwarm,
    confirmPlan, skipPlanning,
    resetChat, sendAnswer, stopTask,
  };
}

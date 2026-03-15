import { theme } from '../theme';
import { StatusIcon, ProgressBar } from '../ui';

export function TaskPanel({ tasks = [], statuses = {}, results = {} }) {
  if (!tasks.length) return null;
  const done    = tasks.filter(t => statuses[t.id] === 'completed').length;
  const failed  = tasks.filter(t => statuses[t.id] === 'failed').length;

  return (
    <div style={{ marginBottom:12 }}>
      <div style={{ display:'flex', alignItems:'center', gap:8, marginBottom:6 }}>
        <span style={{ fontSize: theme.fsSm, fontWeight:600, color:theme.textSecondary }}>任务列表</span>
        <span style={{ fontSize: theme.fsXs, color:theme.textMuted }}>{done}/{tasks.length}</span>
        {failed > 0 && <span style={{ fontSize: theme.fsXs, color:theme.danger }}>{failed} 失败</span>}
        <div style={{ flex:1 }}><ProgressBar value={done} total={tasks.length} failed={failed} /></div>
      </div>
      {tasks.map(t => {
        const st = statuses[t.id] || 'pending';
        return (
          <div key={t.id} style={{ display:'flex', alignItems:'flex-start', gap:7, padding:'4px 0', borderBottom:`1px solid ${theme.borderLight}`, fontSize: theme.fsSm }}>
            <StatusIcon status={st} />
            <span style={{ flex:1, color:theme.textSecondary, lineHeight:1.45 }}>{t.description || t.id}</span>
          </div>
        );
      })}
    </div>
  );
}

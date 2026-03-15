/**
 * ChatMessage.jsx — thin router.
 *
 * Previously 1476 lines with every message type inline.
 * Now routes to the correct component from components/messages/.
 * Adding a new message type = create one file, add one case here.
 */
import {
  UserMsg, ResponseMsg, PlanMsg, StepMsg, AskMsg,
  SwarmStepMsg, SwarmSummaryMsg, SwarmTeamMsg,
  SkillMsg, PhaseMsg, SkillEventMsg, ToolsetEventMsg,
  PlanningStatusMsg, McpCallMsg, SkillPlanMsg, ErrorMsg,
} from './messages';

export function ChatMessage({ msg, onAnswer }) {
  switch (msg.type) {
    case 'user':
      return <UserMsg msg={msg} />;
    case 'response':
    case 'chat_reply':
      return <ResponseMsg msg={msg} />;
    case 'plan':
      return <PlanMsg msg={msg} />;
    case 'step':
      return <StepMsg msg={msg} />;
    case 'ask':
      return <AskMsg msg={msg} onAnswer={onAnswer} />;
    case 'swarm_step':
      return <SwarmStepMsg msg={msg} />;
    case 'swarm_summary':
      return <SwarmSummaryMsg msg={msg} />;
    case 'swarm_team_intro':
      return <SwarmTeamMsg msg={msg} />;
    case 'skill':
    case 'skill_used':
      return <SkillMsg msg={msg} />;
    case 'agent_phase':
      return <PhaseMsg msg={msg} />;
    case 'skill_event':
      return <SkillEventMsg msg={msg} />;
    case 'skill_plan':
      return <SkillPlanMsg msg={msg} />;
    case 'toolset_event':
      return <ToolsetEventMsg msg={msg} />;
    case 'planning_status':
      return <PlanningStatusMsg msg={msg} />;
    case 'mcp_call':
      return <McpCallMsg msg={msg} />;
    case 'error':
      return <ErrorMsg msg={msg} />;
    default:
      return null;
  }
}

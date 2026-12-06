/**
 * CodeHelm 多智能体代码审计与自愈修复流水线接口类型定义
 * 对应后端：03_multi_agent_pr_guardian/backend/app.py
 */

/** 单个生产事故代码靶场模板 */
export interface ChallengeItem {
  name: string;
  buggy_code: string;
  test_code: string;
}

/** GET /api/challenges 响应结构 */
export interface ChallengesResponse {
  model: string;
  challenges: Record<string, ChallengeItem>;
}

/** 流水线所处的核心阶段状态枚举 */
export type PipelineStageKey = 'idle' | 'pre_test' | 'parallel_audit' | 'fixing' | 'done';

/** SSE event: test_report 沙箱单测执行结果 */
export interface TestReportPayload {
  phase: 'before_fix' | string;
  passed: boolean;
  returncode: number;
  output: string;
}

/** SSE event: audit_done 双专家并发会诊结果 */
export interface AuditDonePayload {
  security_report: string;
  perf_report: string;
  model: string;
}

/** SSE event: fix_attempt 单轮自动修复与沙箱回归测试结果 */
export interface FixAttemptPayload {
  attempt: number;
  fixed_code: string;
  diff: string;
  passed: boolean;
  test_output: string;
  model: string;
}

/**
 * Typed client for eval run endpoints (served by orchestrator).
 */

export interface EvalRunSummary {
  run_id: string;
  started_at: string;
  finished_at: string | null;
  total_scenarios: number;
  passed: number;
  failed: number;
  pass_rate: number;
  git_sha: string | null;
  trigger: string | null;
}

export interface EvalScenarioResult {
  scenario_id: string;
  category: string;
  passed: boolean;
  failure_reason: string | null;
  turns_used: number;
  cost_inr: number;
  expected_tools: string[];
  actual_tools: string[];
}

export interface EvalRunDetail extends EvalRunSummary {
  results: EvalScenarioResult[];
}

export async function listEvalRuns(limit: number, token: string): Promise<EvalRunSummary[]> {
  const { getAuthedJson } = await import("@/lib/api/client");
  return getAuthedJson<EvalRunSummary[]>("orchestrator", `/eval-runs?limit=${limit}`, token);
}

export async function getEvalRun(id: string, token: string): Promise<EvalRunDetail> {
  const { getAuthedJson } = await import("@/lib/api/client");
  return getAuthedJson<EvalRunDetail>("orchestrator", `/eval-runs/${id}`, token);
}

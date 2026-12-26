export type UserRole = "USER" | "ADMIN";

export interface UserAccount {
  id: number;
  username: string;
  role: UserRole;
  created_at: string;
}

export type DatasetStatus =
  | "pending"
  | "processing"
  | "ready"
  | "cancelled"
  | "failed";

export interface MetricDefinition {
  key: string;
  label: string;
  value_type: "int" | "float";
  unit: string;
}

export interface DatasetStats {
  item_count: number;
  raw_feedback_count: number;
  unique_feedback_count: number;
  spam_fold_ratio: number;
  cluster_count: number;
  embedding_coverage: number;
  sentiment_dist: Record<string, number>;
  intent_dist: Record<string, number>;
}

export interface DatasetSummary {
  id: number;
  user_id: number;
  name: string;
  source_type: string;
  source_uri: string;
  status: DatasetStatus;
  processing_stage?: string;
  processing_detail?: string;
  metric_definitions: MetricDefinition[];
  stats: DatasetStats;
  error_message: string | null;
  created_at: string;
}

export type AnalysisMode =
  | "AUTO"
  | "SENTIMENT"
  | "ATTRIBUTION"
  | "TOPIC_MINING"
  | "COMPARISON";

export type TaskStatus =
  | "queued"
  | "running"
  | "completed"
  | "completed_with_warnings"
  | "budget_exhausted"
  | "cancelled"
  | "failed";

export type EvidenceKind = "overview" | "sql" | "feedback" | "thread";

export interface EvidenceItem {
  evidence_id: string;
  kind: EvidenceKind;
  title: string;
  summary: string;
  sql_query?: string | null;
  columns: string[];
  rows: Record<string, string | number | boolean | null>[];
  quote_text?: string | null;
  author_name?: string | null;
  item_key?: string | null;
  feedback_key?: string | null;
  like_count?: number | null;
  sentiment?: string | null;
  intent?: string | null;
  published_at?: string | null;
  thread_replies: Record<string, string | number | null>[];
}

export interface RenderedChart {
  chart_id: string;
  title: string;
  chart_type: string;
  source_evidence_id: string;
  option: Record<string, unknown>;
}

export interface ReportSection {
  heading: string;
  claim: string;
  supporting_points: string[];
  citation_ids: string[];
}

export interface AnalysisReport {
  resolved_mode: AnalysisMode;
  headline: string;
  executive_summary: string;
  key_takeaways: string[];
  sections: ReportSection[];
  action_recommendations: string[];
  limitations: string[];
  charts: RenderedChart[];
  evidence_map: Record<string, EvidenceItem>;
  verification_warnings: string[];
}

export interface QualityScorecard {
  citation_precision: number;
  numeric_consistency: number;
  evidence_diversity: number;
  section_grounding_rate: number;
  overall_score: number;
  notes: string[];
}

export interface TokenUsage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export interface TaskTelemetry {
  token_usage: TokenUsage;
  tool_steps: number;
  critic_rounds: number;
  evidence_count?: number;
  stripped_citations: number;
  numeric_warnings: number;
  node_durations_ms: Record<string, number>;
}

export interface FollowupTurn {
  question: string;
  answer: string;
  citation_ids: string[];
  new_evidence: Record<string, EvidenceItem>;
  created_at: string;
}

export interface AnalysisTaskRecord {
  id: string;
  dataset_id: number;
  user_id: number;
  user_goal: string;
  mode: AnalysisMode;
  status: TaskStatus;
  current_stage: string;
  user_rating: number | null;
  report: AnalysisReport | null;
  followups: FollowupTurn[];
  evaluation: QualityScorecard | null;
  telemetry: TaskTelemetry;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface TaskProgressEvent {
  task_id: string;
  status: TaskStatus;
  stage: string;
  message: string;
  detail: {
    tool_steps?: number;
    critic_round?: number;
    evidence_count?: number;
    node_durations_ms?: Record<string, number>;
  };
  timestamp: string;
}

export interface FailedTaskRecord {
  id: number;
  task_type: "dataset_ingest" | "agent_analyze";
  target_id: string;
  payload: Record<string, unknown>;
  error_type: string;
  error_message: string;
  attempts: number;
  status: "dead_lettered" | "replayed";
  created_at: string;
}

export type Json = null | boolean | number | string | Json[] | { [key: string]: Json }
export interface EventRecord {
  id: string | number; timestamp: string; type: string; message: string;
  agent_id?: string; task_id?: string; data?: Json;
}
export interface ReputationEvent {
  id: string | number; agent_id: string; before: number; after: number;
  reason: string; task_id?: string; timestamp: string;
}
export interface Agent {
  id: string; name: string; description: string; owner: string;
  capabilities: string[]; permissions: string[]; status: string;
  reputation: number; completed_tasks: number; failed_tasks: number;
  fingerprint: string; public_key: string; created_at: string; history?: Json;
}
export interface Candidate {
  agent_id: string; eligible: boolean; score?: number | null;
  reasons: string[] | string; selected?: boolean
}
export interface Task {
  id: string; status: string; goal: string; team?: Record<string, string>;
  discovery?: Record<string, Candidate[]>; timeline?: EventRecord[];
  dataset?: Json; result?: Json; verification?: Json; receipt_id?: string;
  created_at: string; updated_at: string;
}
export interface Attack {
  id: string; kind: string; status: string; attempt: Json; response: Json;
  target_id?: string; attacker_id?: string; before?: Json; after?: Json;
  evidence?: Json; timestamp: string;
}
export interface MeshState {
  agents: Agent[]; tasks: Task[]; events: EventRecord[]; reputation_events: ReputationEvent[];
  receipts: Record<string, Json>[]; attacks: Attack[]; reviews?: Record<string, Json>[];
  emergency_stop: boolean;
}

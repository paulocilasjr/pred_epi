import type { CandidateRow } from './view-models';

export interface Tool {
  id: string; display_name: string; family: string; profile: string; category: string;
  enabled: boolean; status: string; input_types: string[];
  default_parameters: Record<string, string | number | boolean>;
  parameter_definitions?: Record<string, { type: string; enum?: (string | number | boolean)[]; minimum?: number; maximum?: number; required?: boolean; description?: string }>;
  limits?: { max_residues?: number | null }; limitations: string[];
  blockers?: { detail: string; remediation: string }[];
}
export interface Target {
  target_id: string; original_record_id: string; model_id: number | null; chain_id: string | null;
  sequence: string; coordinate_basis: string; residue_map: unknown[];
}
export interface Upload {
  upload_id: string; input_type: 'FASTA' | 'PDB'; sha256: string; targets: Target[]; warnings: string[];
}
export interface JobRequest {
  upload_id: string; target_ids: string[]; method_ids: string[];
  structure_origin: 'unknown' | 'experimental' | 'alphafold'; parameters: Record<string, Record<string, string | number | boolean>>;
}
export interface Job {
  job_id: string; upload_id: string; status: string; registry_hash: string; cancel_requested: boolean;
  counts: Record<string, number>;
  tasks: { task_id: string; method_id: string; target_id: string; status: string; failure_reason: string | null }[];
}
interface Evidence {
  target_id: string; method_ids: string[]; canonical_residue_ids: number[]; kind: string;
  evidence: { source: string; [key: string]: unknown }[]; method_family_count: number;
  [key: string]: unknown;
}
interface Report {
  rows: Record<string, string>[]; evidence: Evidence[]; total: number; offset: number;
  discontinuous_overlaps: unknown[];
}
export const TERMINAL = new Set(['completed', 'partial_success', 'failed', 'cancelled']);
export async function request<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api/v1${path}`, { ...init, headers: { ...init.headers, Authorization: `Bearer ${token}` }, cache: 'no-store' });
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: unknown } | null;
    throw new Error(body?.detail ? typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail) : `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}
export function compatibility(tool: Tool, upload: Upload | null, targets: Target[], origin: string): string | null {
  if (!upload) return 'Upload and validate a file first.';
  if (!targets.length) return 'Select at least one target / antigen chain.';
  const types = tool.input_types.map(value => value.toUpperCase());
  if (upload.input_type === 'FASTA' && !types.includes('FASTA')) return 'Requires a structure; no automatic structure prediction.';
  if (!types.includes('FASTA') && !types.includes('PDB')) return 'Unsupported input type.';
  if (upload.input_type === 'PDB' && types.includes('PDB') && origin === 'unknown') return 'Declare structure origin before enabling structure methods.';
  if (tool.limits?.max_residues && targets.every(target => target.sequence.length > tool.limits!.max_residues!)) return 'All selected targets exceed the verified residue limit.';
  return null;
}
export function blocked(tool: Tool, upload: Upload | null, targets: Target[], origin: string): string | null {
  if (!tool.enabled || tool.status !== 'ready') return `${tool.status}: ${tool.blockers?.map(item => item.detail).join(' ') || 'Not verified and enabled.'}`;
  return compatibility(tool, upload, targets, origin);
}
export async function reportRows(token: string, jobId: string, view: string, targets: Target[]): Promise<{ rows: CandidateRow[]; overlaps: unknown[] }> {
  const rows: CandidateRow[] = [];
  let offset = 0;
  let overlaps: unknown[] = [];
  do {
    const report = await request<Report>(token, `/jobs/${encodeURIComponent(jobId)}/results?view=${view}&limit=1000&offset=${offset}`);
    overlaps = report.discontinuous_overlaps;
    report.rows.forEach((row, index) => {
      // The API paginates evidence and primary rows together.
      const evidence = report.evidence[index];
      if (!evidence) throw new Error('Result evidence is missing; refusing an unauditable report.');
      const candidateLabel = row['Epitope Candidate'];
      if (typeof candidateLabel !== 'string') throw new Error('Candidate label is missing.');
      const target = targets.find(item => item.target_id === evidence.target_id);
      const sources = evidence.evidence.map(item => item.source);
      const derived = view === 'coverage' || sources.some(source => source === 'derived_positive_run');
      rows.push({ id: `${view}-${offset + index}`, targetId: evidence.target_id,
        targetLabel: target ? `${target.original_record_id}${target.chain_id !== null ? ` / model ${target.model_id} / chain ${target.chain_id || '(blank)'}` : ''}` : evidence.target_id,
        candidateLabel, methodIds: evidence.method_ids,
        annotation: derived ? (sources.some(source => source !== 'derived_positive_run') && view === 'exact' ? 'mixed' : 'derived') : 'native',
        warnings: [], evidence: [
          { label: 'Method families (not independent votes)', value: String(evidence.method_family_count) },
          { label: 'Canonical coordinates and native evidence', value: JSON.stringify(evidence, null, 2) },
          { label: 'Coordinate basis', value: target?.coordinate_basis || 'See detailed audit JSON' },
          { label: 'Author coordinates / observation map', value: target ? JSON.stringify(target.residue_map, null, 2) : 'See detailed audit JSON' },
        ],
      });
    });
    offset += report.rows.length;
    if (offset >= report.total) break;
    if (!report.rows.length) throw new Error('Pagination returned no rows before completion.');
  } while (true);
  return { rows, overlaps };
}
export async function download(token: string, jobId: string, format: string, view: string): Promise<void> {
  const response = await fetch(`/api/v1/jobs/${encodeURIComponent(jobId)}/download?format=${encodeURIComponent(format)}&view=${encodeURIComponent(view)}`, { headers: { Authorization: `Bearer ${token}` }, cache: 'no-store' });
  if (!response.ok) throw new Error(`Download failed (${response.status})`);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url; link.download = `${jobId}-${view}.${format === 'residue_tsv' ? 'residues.tsv' : format}`;
  document.body.append(link); link.click(); link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

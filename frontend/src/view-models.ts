// Presentation interfaces mapped from authoritative API results in api.ts.
// Never reconstruct coordinates or consensus in the browser.
export type ResultView = 'exact' | 'coverage';

export interface CandidateRow {
  id: string;
  targetId: string;
  targetLabel: string;
  candidateLabel: string;
  methodIds: readonly string[];
  evidence: readonly { label: string; value: string }[];
  warnings: readonly string[];
  annotation: 'native' | 'derived' | 'mixed';
}

export interface CompletedResults {
  exact: readonly CandidateRow[];
  coverage: readonly CandidateRow[];
  successful: number;
  skipped: number;
  failed: number;
  allCompatibleCoreRan: boolean;
}

export type ResultsState =
  | { status: 'unavailable' }
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; results: CompletedResults };

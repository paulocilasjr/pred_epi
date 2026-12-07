import { afterEach, expect, it, vi } from 'vitest';
import { reportRows } from './api';

afterEach(() => vi.restoreAllMocks());

const evidence = (position: number) => ({
  target_id: 'target', method_ids: ['synthetic-method'], canonical_residue_ids: [position],
  kind: 'linear', evidence: [{ source: 'native_interval' }], method_family_count: 1,
});

it('aligns page-local evidence after the first result page', async () => {
  const fetchSpy = vi.spyOn(globalThis, 'fetch');
  for (const position of [1, 2]) {
    fetchSpy.mockResolvedValueOnce(new Response(JSON.stringify({
      rows: [{ 'Epitope Candidate': `candidate-${position}`, 'Software Matching the Candidate': 'synthetic-method' }],
      evidence: [evidence(position)], total: 2, offset: position - 1, discontinuous_overlaps: [],
    }), { status: 200 }));
  }
  const result = await reportRows('synthetic-test-token', 'job', 'exact', []);
  expect(result.rows.map(row => row.candidateLabel)).toEqual(['candidate-1', 'candidate-2']);
  expect(result.rows[1]?.evidence.find(item => item.label === 'Canonical coordinates and native evidence')?.value)
    .toBe(JSON.stringify(evidence(2), null, 2));
  expect(String(fetchSpy.mock.calls[1]?.[0])).toContain('offset=1');
});

it('rejects a page missing its corresponding evidence', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({
    rows: [{ 'Epitope Candidate': 'candidate' }], evidence: [], total: 1,
    offset: 0, discontinuous_overlaps: [],
  }), { status: 200 }));
  await expect(reportRows('synthetic-test-token', 'job', 'exact', [])).rejects.toThrow('Result evidence is missing');
});

import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import { ImportResults } from './ImportResults';

const catalog = { formats: [
  { id: 'native', label: 'Native tool', hint: 'Choose a native CSV.', accept: '.csv', native: true },
  { id: 'mapped', label: 'Mapped tool', hint: 'Choose a tabular file.', accept: '.csv,.tsv', native: false },
] };
const coordinates = { target: 'test record', chain: '', model: '', coordinate_basis: 'sequence',
  kind: 'residue', start: 4, end: 4, sequence: 'A' };
const report = {
  files: [{ method_id: 'native', filename: 'out.csv', sha256: 'digest', version: 'v1', rows: 26 }],
  observations: Array.from({ length: 26 }, (_, index) => ({ ...coordinates, start: index + 1,
    end: index + 1, method_id: 'native', score: index, called: null })),
  candidates: [{ ...coordinates, methods: ['native', 'mapped'], evidence: [
    { method_id: 'native', score: 0 }, { method_id: 'mapped', score: null },
  ] }], notes: ['Synthetic report.'],
};
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
const file = (name = 'out.csv') => new File(['header\nvalue'], name, { type: 'text/csv' });

it('loads available formats after connection and requires a file for every selected tool', async () => {
  const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(catalog));
  const { rerender } = render(<ImportResults token="" />);
  expect(fetch).not.toHaveBeenCalled();
  rerender(<ImportResults token="test" />);
  await userEvent.click(await screen.findByLabelText('Native tool'));
  await userEvent.click(screen.getByLabelText('Mapped tool'));
  expect(screen.getByLabelText('Native tool output file')).toHaveAttribute('accept', '.csv');
  await userEvent.upload(screen.getByLabelText('Native tool output file'), file());
  expect(screen.getByRole('button', { name: 'Compare uploaded outputs' })).toBeDisabled();
  await userEvent.click(screen.getByLabelText('Mapped tool'));
  expect(screen.queryByLabelText('Mapped tool output file')).toBeNull();
  expect(screen.getByRole('button', { name: 'Compare uploaded outputs' })).toBeEnabled();
  await userEvent.click(screen.getByRole('button', { name: 'Clear imported files' }));
  expect(screen.getByLabelText('Native tool')).not.toBeChecked();
});

it('uploads each file under its tool ID, transmits explicit mappings and browses a complete report', async () => {
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async url =>
    json(String(url).endsWith('/formats') ? catalog : report));
  render(<ImportResults token="test" />);
  await userEvent.click(await screen.findByLabelText('Native tool'));
  await userEvent.click(screen.getByLabelText('Mapped tool'));
  await userEvent.upload(screen.getByLabelText('Native tool output file'), file());
  await userEvent.upload(screen.getByLabelText('Mapped tool output file'), file('regions.csv'));
  await userEvent.type(screen.getByLabelText('Native tool version (optional)'), 'v1');
  await userEvent.click(screen.getByText('Column mapping for Mapped tool'));
  await userEvent.type(screen.getByLabelText('Target identifier'), 'identifier');
  await userEvent.click(screen.getByLabelText('Every row is an explicitly reported candidate'));
  await userEvent.click(screen.getByRole('button', { name: 'Compare uploaded outputs' }));
  const candidates = await screen.findByRole('table', { name: 'Imported candidates' });
  expect(within(candidates).getAllByRole('columnheader')).toHaveLength(2);
  expect(within(candidates).getByText('Native tool, Mapped tool')).toBeVisible();
  const call = fetch.mock.calls.find(([url]) => String(url).endsWith('/result-imports'))!;
  const form = call[1]!.body as FormData;
  expect((form.get('native') as File).name).toBe('out.csv');
  expect((form.get('mapped') as File).name).toBe('regions.csv');
  expect(form.get('versions')).toBe('{"native":"v1"}');
  expect(JSON.parse(form.get('mappings') as string)).toEqual({
    mapped: { target: 'identifier', table_type: 'reported_candidates' },
  });
  await userEvent.click(screen.getByText('Source files'));
  expect(screen.getByText(/version v1/)).toBeVisible();
  await userEvent.click(screen.getByText('All imported observations (26)'));
  const observations = screen.getByRole('table', { name: 'Imported observations' });
  expect(within(observations).getAllByRole('row')).toHaveLength(26);
  await userEvent.click(screen.getByRole('button', { name: 'Next' }));
  expect(within(observations).getAllByRole('row')).toHaveLength(2);
  expect(within(observations).getByText('25')).toBeVisible();
  await userEvent.upload(screen.getByLabelText('Native tool output file'), file('changed.csv'));
  expect(screen.queryByRole('region', { name: 'Imported comparison' })).toBeNull();
});

it('displays parser errors and allows the user to correct and resubmit the file', async () => {
  vi.spyOn(globalThis, 'fetch')
    .mockResolvedValueOnce(json(catalog))
    .mockResolvedValueOnce(json({detail: 'Invalid column on line 2'}, 422))
    .mockResolvedValueOnce(json({...report, candidates: [], observations: []}));
  render(<ImportResults token="test" />);
  await userEvent.click(await screen.findByLabelText('Native tool'));
  await userEvent.upload(screen.getByLabelText('Native tool output file'), file());
  await userEvent.click(screen.getByRole('button', { name: 'Compare uploaded outputs' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Invalid column on line 2');
  await userEvent.upload(screen.getByLabelText('Native tool output file'), file('corrected.csv'));
  expect(screen.queryByRole('alert')).toBeNull();
  await userEvent.click(screen.getByRole('button', { name: 'Compare uploaded outputs' }));
  expect(await screen.findByText(/no explicitly reported candidates/)).toBeVisible();
});

it('allows a custom table for a native tool and displays discontinuous coordinates and native scores', async () => {
  const uploaded = { ...report, candidates: [{
    ...coordinates, kind: 'discontinuous', start: 2, end: 15, members: ['2', '7', '15'], methods: ['native'],
    evidence: [{ method_id: 'native', source_row: 3, score_name: 'native_score', score: 0.5, extra_scores: { adjusted: 0 } }],
  }] };
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async url =>
    json(String(url).endsWith('/formats') ? catalog : uploaded));
  render(<ImportResults token="test" />);
  await userEvent.click(await screen.findByLabelText('Native tool'));
  await userEvent.upload(screen.getByLabelText('Native tool output file'), file());
  await userEvent.click(screen.getByLabelText('Use a different CSV or TSV layout for Native tool'));
  expect(screen.getByRole('button', { name: 'Compare uploaded outputs' })).toBeDisabled();
  await userEvent.upload(screen.getByLabelText('Native tool output file'), file('other.tsv'));
  await userEvent.click(screen.getByRole('button', { name: 'Compare uploaded outputs' }));
  const table = await screen.findByRole('table', { name: 'Imported candidates' });
  expect(within(table).getByText(/discontinuous 2, 7, 15/)).toBeVisible();
  await userEvent.click(within(table).getByText('Reported evidence (1)'));
  expect(within(table).getByText('adjusted 0')).toBeVisible();
  const call = fetch.mock.calls.find(([url]) => String(url).endsWith('/result-imports'))!;
  expect((call[1]!.body as FormData).get('mappings')).toBe('{"native":{}}');
});

it('discards in-flight results and selections after switching accounts', async () => {
  let resolve!: (response: Response) => void;
  const pending = new Promise<Response>(done => { resolve = done; });
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async url =>
    String(url).endsWith('/formats') ? json(catalog) : pending);
  const { rerender } = render(<ImportResults token="old" />);
  await userEvent.click(await screen.findByLabelText('Native tool'));
  await userEvent.upload(screen.getByLabelText('Native tool output file'), file());
  await userEvent.click(screen.getByRole('button', { name: 'Compare uploaded outputs' }));
  const call = fetch.mock.calls.find(([url]) => String(url).endsWith('/result-imports'))!;
  rerender(<ImportResults token="new" />);
  expect(call[1]?.signal?.aborted).toBe(true);
  await act(async () => resolve(json(report)));
  expect(await screen.findByLabelText('Native tool')).not.toBeChecked();
  expect(screen.queryByRole('region', { name: 'Imported comparison' })).toBeNull();
});

it('requires target identity for native single-target tables that omit it', async () => {
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async url => json(String(url).endsWith('/formats')
    ? { formats: [{ ...catalog.formats[0], requires_target: true }] } : report));
  render(<ImportResults token="test" />);
  await userEvent.click(await screen.findByLabelText('Native tool'));
  await userEvent.upload(screen.getByLabelText('Native tool output file'), file());
  const compare = screen.getByRole('button', { name: 'Compare uploaded outputs' });
  expect(compare).toBeDisabled();
  await userEvent.type(screen.getByLabelText('Target identifier for Native tool (required)'), 'reference');
  await userEvent.click(compare);
  await screen.findByRole('table', { name: 'Imported candidates' });
  const submit = fetch.mock.calls.find(([url]) => String(url).endsWith('/result-imports'))!;
  expect((submit[1]!.body as FormData).get('targets')).toBe('{"native":"reference"}');
});

import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import type { CandidateRow, CompletedResults } from '../view-models';
import { RESULT_COLUMNS, ResultsPanel } from './ResultsPanel';

// Synthetic presentation fixtures only, not predictor readiness evidence.
const first: CandidateRow = {
  id: 'synthetic-one', targetId: 'target-1', targetLabel: 'chain A',
  candidateLabel: 'chain A | 10-20 | ACDEFGHIKLM',
  methodIds: ['synthetic-c', 'synthetic-a', 'synthetic-a'], annotation: 'native',
  evidence: [{ label: 'Coordinate basis', value: 'Canonical residues; author A:10 through A:20' }, { label: 'Method families', value: '2' }],
  warnings: ['Synthetic evidence for UI tests only.'],
};
const second: CandidateRow = {
  ...first, id: 'synthetic-two', targetId: 'target-2', targetLabel: 'chain B',
  candidateLabel: 'chain B | B:10, B:13, B:18 | discontinuous', methodIds: ['synthetic-b'],
};
const fixture: CompletedResults = {
  exact: [second, first],
  coverage: [{ ...first, id: 'synthetic-coverage', candidateLabel: 'chain A | 12-20 | DEFGHIKLM', annotation: 'derived' }],
  successful: 3, skipped: 0, failed: 0, allCompatibleCoreRan: true,
};

function show(results: CompletedResults = fixture) {
  return render(<ResultsPanel state={{ status: 'ready', results }} />);
}

describe('ResultsPanel', () => {
  it('defaults to exact view with exactly the required two columns and singleton rows', () => {
    show();
    expect(screen.getByRole('button', { name: 'Exact candidate matches' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getAllByRole('columnheader').map((header) => header.textContent)).toEqual([...RESULT_COLUMNS]);
    const rows = screen.getAllByRole('row').slice(1);
    expect(rows).toHaveLength(2);
    rows.forEach((row) => expect(within(row).getAllByRole('cell')).toHaveLength(2));
    expect(within(rows[0]!).getAllByRole('cell')[1]).toHaveTextContent('synthetic-a, synthetic-c');
    expect(screen.getByText(second.candidateLabel)).toBeVisible();
    expect(screen.getByText('All compatible core methods ran.')).toBeVisible();
  });

  it('keeps shared coverage separate and labels derived overlaps', async () => {
    show();
    await userEvent.click(screen.getByRole('button', { name: 'Shared residue coverage' }));
    expect(screen.getByText(/Derived overlaps with identical/)).toBeVisible();
    expect(screen.queryByText(first.candidateLabel)).not.toBeInTheDocument();
    expect(screen.getByText('chain A | 12-20 | DEFGHIKLM')).toBeVisible();
    expect(screen.getAllByRole('columnheader')).toHaveLength(2);
  });

  it('filters by target, searches, and distinguishes filtered emptiness', async () => {
    show();
    await userEvent.selectOptions(screen.getByLabelText('Target'), 'target-2');
    expect(screen.queryByText(first.candidateLabel)).not.toBeInTheDocument();
    expect(screen.getByText(second.candidateLabel)).toBeVisible();
    await userEvent.type(screen.getByLabelText('Search candidates or methods'), 'absent');
    expect(screen.getByRole('status')).toHaveTextContent('No candidates match the display filters');
  });

  it('filters support by distinct method IDs and preserves stored fixture', () => {
    show();
    fireEvent.change(screen.getByLabelText('Minimum distinct methods'), { target: { value: '3' } });
    expect(screen.getByLabelText('Minimum distinct methods')).toHaveValue(3);
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(fixture.exact).toHaveLength(2);
    expect(first.methodIds).toHaveLength(3);
  });

  it('expands evidence within the first cell, without a third primary column', async () => {
    show();
    await userEvent.click(screen.getByText(`Evidence for ${first.candidateLabel}`));
    expect(screen.getAllByText('Canonical residues; author A:10 through A:20')[0]).toBeVisible();
    expect(screen.getAllByRole('columnheader')).toHaveLength(2);
  });

  it('distinguishes successful empty results from zero successful predictors', () => {
    const { rerender } = show({ ...fixture, exact: [], coverage: [] });
    expect(screen.getByRole('status')).toHaveTextContent('Successful predictors returned no candidates');
    rerender(<ResultsPanel state={{ status: 'ready', results: { ...fixture, exact: [], coverage: [], successful: 0, failed: 3, allCompatibleCoreRan: false } }} />);
    expect(screen.getByRole('status')).toHaveTextContent('No predictors succeeded');
    expect(screen.getByText(/Results are incomplete/)).toBeVisible();
    expect(screen.getByText('Not all compatible core methods ran.')).toBeVisible();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
  });

  it('does not show rows from an inconsistent zero-success state', () => {
    show({ ...fixture, successful: 0 });
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('No predictors succeeded');
  });

  it('renders untrusted candidate text rather than HTML', () => {
    const label = '<img src=x onerror=alert(1)>';
    show({ ...fixture, exact: [{ ...first, candidateLabel: label }] });
    expect(screen.getByText(label)).toBeVisible();
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });

  it('shows unavailable, loading and error states without invented predictions', () => {
    const { rerender } = render(<ResultsPanel state={{ status: 'unavailable' }} />);
    expect(screen.getByRole('status')).toHaveTextContent('Results are unavailable');
    rerender(<ResultsPanel state={{ status: 'loading' }} />);
    expect(screen.getByRole('status')).toHaveTextContent('Loading committed results');
    rerender(<ResultsPanel state={{ status: 'error', message: 'Connection refused' }} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Connection refused');
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
  });
});

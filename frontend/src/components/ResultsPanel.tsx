import { useId, useState } from 'react';
import type { CandidateRow, CompletedResults, ResultsState, ResultView } from '../view-models';

export const RESULT_COLUMNS = ['Epitope Candidate', 'Software Matching the Candidate'] as const;

function methods(row: CandidateRow) {
  return [...new Set(row.methodIds)].sort();
}

function ReadyResults({ results }: { results: CompletedResults }) {
  const id = useId();
  const [view, setView] = useState<ResultView>('exact');
  const [search, setSearch] = useState('');
  const [target, setTarget] = useState('');
  const [minimumSupport, setMinimumSupport] = useState(1);
  const [sort, setSort] = useState<'support' | 'candidate'>('support');
  const targets = [...new Map([...results.exact, ...results.coverage].map((row) => [row.targetId, row.targetLabel])).entries()];
  const rows = results[view].filter((row) =>
    (!target || row.targetId === target) && methods(row).length >= minimumSupport &&
    `${row.candidateLabel} ${row.targetLabel} ${row.methodIds.join(' ')}`.toLowerCase().includes(search.toLowerCase()),
  ).sort((left, right) => {
    if (sort === 'support') {
      const difference = methods(right).length - methods(left).length;
      // Preserve authoritative backend coordinate ordering on equal support.
      if (difference) return difference;
      return 0;
    }
    return left.candidateLabel.localeCompare(right.candidateLabel);
  });

  return (
    <>
      <p>{results.successful} successful; {results.skipped} skipped; {results.failed} failed predictors.</p>
      <p>{results.allCompatibleCoreRan ? 'All compatible core methods ran.' : 'Not all compatible core methods ran.'}</p>
      {(results.failed > 0 || results.skipped > 0) && <p className="warning">Results are incomplete: review failed and skipped methods before interpreting agreement.</p>}
      {results.successful === 0 ? (
        <p role="status">No predictors succeeded. This is not evidence that the input has no epitope candidates.</p>
      ) : (
        <>
          <div role="group" aria-label="Result view" className="view-switch">
            <button type="button" aria-pressed={view === 'exact'} onClick={() => setView('exact')}>Exact candidate matches</button>
            <button type="button" aria-pressed={view === 'coverage'} onClick={() => setView('coverage')}>Shared residue coverage</button>
          </div>
          <p>{view === 'exact'
            ? 'Same target, region type and canonical residue set. Singleton candidates are included by default.'
            : 'Derived overlaps with identical positive-coverage method sets, not exact native region matches. Discontinuous sets are not converted to spans.'}</p>
          <div className="filters">
            <label htmlFor={`${id}-search`}>Search candidates or methods
              <input id={`${id}-search`} type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
            </label>
            <label htmlFor={`${id}-target`}>Target
              <select id={`${id}-target`} value={target} onChange={(event) => setTarget(event.target.value)}>
                <option value="">All targets</option>
                {targets.map(([targetId, targetLabel]) => <option key={targetId} value={targetId}>{targetLabel}</option>)}
              </select>
            </label>
            <label htmlFor={`${id}-support`}>Minimum distinct methods
              <input id={`${id}-support`} type="number" min="1" step="1" value={minimumSupport}
                onChange={(event) => setMinimumSupport(Math.max(1, Math.floor(Number(event.target.value) || 1)))} />
            </label>
            <label htmlFor={`${id}-sort`}>Sort results
              <select id={`${id}-sort`} value={sort} onChange={(event) => setSort(event.target.value as 'support' | 'candidate')}>
                <option value="support">Distinct method support (highest first)</option>
                <option value="candidate">Candidate label</option>
              </select>
            </label>
          </div>
          {results[view].length === 0 ? (
            <p role="status">Successful predictors returned no candidates in this view.</p>
          ) : rows.length === 0 ? (
            <p role="status">No candidates match the display filters. Stored evidence is unchanged.</p>
          ) : (
            <div className="table-container">
              <table>
                <caption>{view === 'exact' ? 'Exact candidate matches' : 'Shared residue coverage (derived overlaps)'}</caption>
                <thead><tr>{RESULT_COLUMNS.map((column) => <th key={column} scope="col">{column}</th>)}</tr></thead>
                <tbody>{rows.map((row) => (
                  <tr key={row.id}>
                    <td>
                      <span className="candidate">{row.candidateLabel}</span>
                      <details>
                        <summary>Evidence for {row.candidateLabel}</summary>
                        <p>Annotation: {row.annotation}. Support: {methods(row).length} distinct methods.</p>
                        <dl>{row.evidence.map((entry, index) => (
                          <div key={`${entry.label}-${index}`}><dt>{entry.label}</dt><dd>{entry.value}</dd></div>
                        ))}</dl>
                        {row.warnings.length > 0 && <ul aria-label="Evidence warnings">{row.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>}
                      </details>
                    </td>
                    <td>{methods(row).join(', ')}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}

export function ResultsPanel({ state }: { state: ResultsState }) {
  const id = useId();
  return (
    <section aria-labelledby={`${id}-heading`}>
      <h2 id={`${id}-heading`}>Candidates</h2>
      <p>Computational predictions, not experimentally validated epitopes. Method agreement is not a calibrated probability.</p>
      {state.status === 'unavailable' && <p role="status">Results are unavailable until backend integration and a successful local prediction run.</p>}
      {state.status === 'loading' && <p role="status">Loading committed results...</p>}
      {state.status === 'error' && <p role="alert">Results could not be loaded: {state.message}</p>}
      {state.status === 'ready' && <ReadyResults results={state.results} />}
    </section>
  );
}

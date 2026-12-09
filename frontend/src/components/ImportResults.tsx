import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { request } from '../api';
import { MAX_UPLOAD_BYTES } from './UploadPicker';
import { RESULT_COLUMNS } from './ResultsPanel';
import './ImportResults.css';

interface Format { id: string; label: string; hint: string; accept: string; native: boolean; requires_target?: boolean }
interface Selection { file: File | null; version: string; target: string; mapped: boolean; mapping: Record<string, string> }
interface Coordinates {
  target: string; chain: string; kind: string; start: number; end: number;
  sequence: string; coordinate_basis: string; model?: string | number | null;
  start_insertion?: string; end_insertion?: string; members?: string[];
}
interface Evidence { method_id: string; score: number | null; score_name?: string; extra_scores?: Record<string, number>; source_row?: number }
interface Observation extends Coordinates, Evidence { called: boolean | null }
interface Candidate extends Coordinates { methods: string[]; evidence: Evidence[] }
interface Report {
  files: { method_id: string; filename: string; sha256: string; rows: number; version: string | null }[];
  candidates: Candidate[]; observations: Observation[]; notes: string[];
}

const fields = [
  ['target', 'Target identifier'], ['start', 'Start position'], ['end', 'End position'],
  ['sequence', 'Sequence'], ['score', 'Reported score'], ['called', 'Reported call'],
  ['chain', 'Chain'], ['model', 'Model'], ['coordinate_basis', 'Coordinate basis'],
  ['start_insertion', 'Start insertion code'], ['end_insertion', 'End insertion code'],
  ['kind', 'Candidate kind'], ['residue_set', 'Residue set'],
] as const;

function Location({ row }: { row: Coordinates }) {
  const first = String(row.start) + (row.start_insertion || '');
  const last = String(row.end) + (row.end_insertion || '');
  return <>
    <strong>{row.target}</strong>
    {row.model != null && row.model !== '' && <> · model {row.model}</>}
    {(row.chain || row.coordinate_basis === 'author') && <> · chain {row.chain || '(blank)'}</>}
    <div>{row.kind} {row.kind === 'discontinuous' ? row.members?.join(', ') : <>{first}{first !== last && <>–{last}</>}</>} · {row.coordinate_basis}</div>
    {row.sequence && <code>{row.sequence}</code>}
  </>;
}

function PagedRows<T>({ label, rows, columns, cells }: {
  label: string; rows: T[]; columns: readonly string[]; cells: (row: T) => ReactNode;
}) {
  const [page, setPage] = useState(0);
  const size = 25;
  const offset = page * size;
  return <div className="table-container import-table">
    <table aria-label={label}>
      <thead><tr>{columns.map(name => <th scope="col" key={name}>{name}</th>)}</tr></thead>
      <tbody>{rows.slice(offset, offset + size).map((row, index) =>
        <tr key={offset + index}>{cells(row)}</tr>)}</tbody>
    </table>
    {rows.length > size && <nav aria-label={label + ' pages'}>
      <button type="button" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
      <span aria-live="polite">{offset + 1}–{Math.min(offset + size, rows.length)} of {rows.length}</span>
      <button type="button" disabled={offset + size >= rows.length} onClick={() => setPage(page + 1)}>Next</button>
    </nav>}
  </div>;
}

function Scores({ entry }: { entry: Evidence }) {
  return <>{entry.score_name && <>{entry.score_name} </>}{entry.score ?? '—'}
    {Object.entries(entry.extra_scores || {}).map(([name, value]) => <div key={name}>{name} {value}</div>)}
  </>;
}

function DownloadReport({ report }: { report: Report }) {
  function download() {
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
    const href = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = href; link.download = 'imported-tool-results.json';
    document.body.append(link); link.click(); link.remove();
    window.setTimeout(() => URL.revokeObjectURL(href), 1000);
  }
  return <button type="button" onClick={download}>Download full report (JSON)</button>;
}

function Comparison({ report, formats }: { report: Report; formats: Format[] }) {
  const names = new Map(formats.map(format => [format.id, format.label]));
  const name = (method: string) => names.get(method) || method;
  return <section aria-label="Imported comparison">
    <h2>Reported candidates</h2>
    <p>{report.candidates.length} distinct candidates across {report.files.length} imported {report.files.length === 1 ? 'file' : 'files'}.</p>
    {report.notes.map((note, index) => <p key={index}>{note}</p>)}
    {report.candidates.length ? <PagedRows label="Imported candidates" rows={report.candidates} columns={RESULT_COLUMNS}
      cells={row => <>
        <td><Location row={row} /></td>
        <td>{row.methods.map(name).join(', ')}<div>{row.methods.length} reporting {row.methods.length === 1 ? 'tool' : 'tools'}</div><details>
          <summary>Reported evidence ({row.evidence.length})</summary>
          <ul>{row.evidence.map((entry, index) => <li key={index}>
            {name(entry.method_id)}{entry.source_row != null && <> · row {entry.source_row}</>} · <Scores entry={entry} />
          </li>)}</ul>
        </details></td>
      </>} /> : <p role="status">The imported files contain no explicitly reported candidates.</p>}
    <details>
      <summary>All imported observations ({report.observations.length})</summary>
      {report.observations.length > 0 && <PagedRows label="Imported observations" rows={report.observations}
        columns={['Target and coordinates', 'Tool', 'Reported call', 'Score']}
        cells={row => <>
          <td><Location row={row} /></td><td>{name(row.method_id)}</td>
          <td>{row.called == null ? 'Unspecified' : row.called ? 'Positive' : 'Negative'}</td>
          <td><Scores entry={row} /></td>
        </>} />}
    </details>
    <details><summary>Source files</summary><ul>{report.files.map(file =>
      <li key={file.method_id}>{name(file.method_id)}{file.version && <> · version {file.version}</>} · {file.filename} · {file.rows} rows
        <div>SHA-256 <code>{file.sha256}</code></div></li>)}</ul></details>
    <DownloadReport report={report} />
  </section>;
}

function ImportSession({ token }: { token: string }) {
  const prefix = useId();
  const [formats, setFormats] = useState<Format[] | null>(null);
  const [catalogError, setCatalogError] = useState('');
  const [reload, setReload] = useState(0);
  const [selected, setSelected] = useState<Record<string, Selection>>({});
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const active = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setCatalogError('');
    request<{ formats: Format[] }>(token, '/result-imports/formats', { signal: controller.signal })
      .then(data => {
        if (!Array.isArray(data.formats)) throw new Error('Invalid import format catalog.');
        if (!controller.signal.aborted) setFormats(data.formats);
      }).catch(reason => { if (!controller.signal.aborted) setCatalogError(String(reason)); });
    return () => { controller.abort(); active.current?.abort(); };
  }, [token, reload]);

  function change(next: Record<string, Selection>) {
    active.current?.abort();
    setSelected(next); setBusy(false); setError(''); setReport(null);
  }
  function toggle({ id, native }: Format) {
    const next = { ...selected };
    if (next[id]) delete next[id];
    else next[id] = { file: null, version: '', target: '', mapping: {}, mapped: !native };
    change(next);
  }
  function mapColumn(id: string, key: string, value: string) {
    const selection = selected[id]!;
    change({ ...selected, [id]: { ...selection, mapping: { ...selection.mapping, [key]: value } } });
  }

  const entries = Object.entries(selected);
  const fileSize = entries.reduce((sum, [, selection]) => sum + (selection.file?.size || 0), 0);
  const sizeError = fileSize > MAX_UPLOAD_BYTES ? 'Selected files exceed 10 MiB in total.'
    : entries.some(([, selection]) => selection.file?.size === 0) ? 'An uploaded file is empty.' : '';
  const missingTarget = formats?.some(format => {
    const entry = selected[format.id];
    return entry && format.requires_target && !entry.mapped && !entry.target.trim();
  });
  const canCompare = entries.length > 0 && entries.every(([, selection]) => selection.file) && !sizeError && !missingTarget;

  async function compare() {
    if (!canCompare || busy) return;
    const data = new FormData();
    const mappings: Record<string, Record<string, string>> = {};
    const versions: Record<string, string> = {};
    const targets: Record<string, string> = {};
    for (const [id, selection] of entries) {
      data.append(id, selection.file!);
      const custom = Object.fromEntries(Object.entries(selection.mapping).filter(([, value]) => value.trim()));
      if (selection.mapped) mappings[id] = custom;
      if (selection.version.trim()) versions[id] = selection.version.trim();
      if (selection.target.trim()) targets[id] = selection.target.trim();
    }
    if (Object.keys(mappings).length) data.append('mappings', JSON.stringify(mappings));
    if (Object.keys(versions).length) data.append('versions', JSON.stringify(versions));
    if (Object.keys(targets).length) data.append('targets', JSON.stringify(targets));
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    setBusy(true); setError(''); setReport(null);
    try {
      const result = await request<Report>(token, '/result-imports', { method: 'POST', body: data, signal: controller.signal });
      if (!controller.signal.aborted) setReport(result);
    } catch (reason) {
      if (!controller.signal.aborted) setError(String(reason));
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return <>
    <p>Select the tools that produced your results, then attach one output file for each. Use matching target identifiers and coordinates across files. The combined limit is 10 MiB and 10,000 rows.</p>
    {catalogError ? <><p role="alert">{catalogError}</p>
      <button type="button" onClick={() => setReload(reload + 1)}>Retry loading formats</button></>
      : !formats ? <p role="status">Loading import formats…</p> : formats.length === 0 ? <p>No import formats available.</p> :
        <>
          <fieldset className="import-tools"><legend>Available tool outputs</legend>
            {formats.map(format => <label key={format.id}><input type="checkbox" checked={!!selected[format.id]}
              onChange={() => toggle(format)} />{format.label}</label>)}
          </fieldset>
          {formats.filter(format => selected[format.id]).map(format => {
            const selection = selected[format.id]!;
            const id = prefix + format.id;
            return <div key={format.id} className="tool" role="group" aria-label={format.label + ' file settings'}>
              <label htmlFor={id}>{format.label} output file</label>
              <p id={id + '-hint'}>{format.native && selection.mapped ? 'Choose a CSV or TSV file and map its column names below.' : format.hint}</p>
              {format.native && <label><input type="checkbox" checked={selection.mapped}
                onChange={event => change({ ...selected, [format.id]: { ...selection, file: null, target: '', mapped: event.target.checked, mapping: {} } })} />
                Use a different CSV or TSV layout for {format.label}</label>}
              <input key={String(selection.mapped)} id={id} type="file" accept={selection.mapped ? '.csv,.tsv,.txt' : format.accept} aria-describedby={id + '-hint'}
                onChange={event => change({ ...selected, [format.id]: { ...selection, file: event.target.files?.[0] ?? null } })} />
              <label>{format.label} version (optional)<input type="text" value={selection.version} maxLength={100}
                onChange={event => change({ ...selected, [format.id]: { ...selection, version: event.target.value } })} /></label>
              {!selection.mapped && format.requires_target && <label>Target identifier for {format.label} (required)
                <input type="text" value={selection.target} maxLength={512} required
                  onChange={event => change({ ...selected, [format.id]: { ...selection, target: event.target.value } })} /></label>}
              {selection.mapped && <details><summary>Column mapping for {format.label}</summary>
                <p>Enter the headers from your table. Blank fields use the displayed header names. Supply a target and either a start position or a residue set. Use <code>sequence</code> or <code>author</code> for coordinate basis. Author numbering requires chain and model columns.</p>
                <p>List residues from the same target, chain and model as <code>2;7;15</code>. Write an author insertion code as <code>12^A</code>.</p>
                <label>Target ID for {format.label} if the file has no target column
                  <input type="text" value={selection.target} maxLength={512}
                    onChange={event => change({ ...selected, [format.id]: { ...selection, target: event.target.value } })} /></label>
                <div className="filters">{fields.map(([key, label]) => <label key={key}>{label}
                  <input type="text" maxLength={256} placeholder={key} value={selection.mapping[key] || ''}
                    onChange={event => mapColumn(format.id, key, event.target.value)} /></label>)}</div>
                <label><input type="checkbox" checked={selection.mapping.table_type === 'reported_candidates'}
                  onChange={event => mapColumn(format.id, 'table_type', event.target.checked ? 'reported_candidates' : '')} />
                  Every row is an explicitly reported candidate</label>
              </details>}
            </div>;
          })}
          {(error || sizeError) && <p role="alert">{error || sizeError}</p>}
          <button type="button" disabled={busy || !canCompare} onClick={() => void compare()}>
            {busy ? 'Comparing outputs…' : 'Compare uploaded outputs'}
          </button>
          {entries.length > 0 && <button type="button" onClick={() => change({})}>Clear imported files</button>}
        </>}
    {report && formats && <Comparison report={report} formats={formats} />}
  </>;
}

export function ImportResults({ token }: { token: string }) {
  const id = useId();
  return <section aria-labelledby={id}>
    <h2 id={id}>Import tool outputs</h2>
    {token ? <ImportSession key={token} token={token} /> : <p>Connect to select tools and upload their results.</p>}
  </section>;
}

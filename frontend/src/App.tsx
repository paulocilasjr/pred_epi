import { useEffect, useRef, useState } from 'react';
import { UploadPicker } from './components/UploadPicker';
import { ResultsPanel } from './components/ResultsPanel';
import { ImportResults } from './components/ImportResults';
import { blocked, compatibility, download, reportRows, request, TERMINAL, type Job, type JobRequest, type Tool, type Upload } from './api';
import type { ResultsState } from './view-models';

export function App() {
  const [workflow, setWorkflow] = useState<'imports' | 'local'>('imports');
  const [tokenInput, setTokenInput] = useState('');
  const [token, setToken] = useState('');
  const [tools, setTools] = useState<Tool[]>([]);
  const [upload, setUpload] = useState<Upload | null>(null);
  const [targets, setTargets] = useState<string[]>([]);
  const [methods, setMethods] = useState<string[]>([]);
  const [origin, setOrigin] = useState<JobRequest['structure_origin']>('unknown');
  const [parameters, setParameters] = useState<JobRequest['parameters']>({});
  const [job, setJob] = useState<Job | null>(null);
  const [submitted, setSubmitted] = useState<JobRequest | null>(null);
  const [results, setResults] = useState<ResultsState>({ status: 'unavailable' });
  const [overlaps, setOverlaps] = useState<unknown[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<'idle' | 'uploading' | 'validated' | 'error'>('idle');
  const [uploadError, setUploadError] = useState('');
  const [accountRevision, setAccountRevision] = useState(0);
  const [downloadView, setDownloadView] = useState('exact');
  const generation = useRef(0);
  const selectedTargets = upload?.targets.filter(target => targets.includes(target.target_id)) || [];
  const readyToolCount = tools.filter(tool => tool.enabled && tool.status === 'ready').length;

  useEffect(() => {
    setMethods(tools.filter(tool => tool.profile === 'core' && !blocked(tool, upload, selectedTargets, origin)).map(tool => tool.id));
    setParameters({});
  }, [tools, upload, targets, origin]); // reset defaults only when routing input changes

  useEffect(() => {
    if (!job || TERMINAL.has(job.status)) return;
    let disposed = false;
    const timer = window.setInterval(() => {
      request<Job>(token, `/jobs/${encodeURIComponent(job.job_id)}`).then(value => { if (!disposed) setJob(value); }).catch(reason => { if (!disposed) setError(String(reason)); });
    }, 3000);
    return () => { disposed = true; window.clearInterval(timer); };
  }, [job?.job_id, job?.status, token]);

  useEffect(() => {
    if (!job) return;
    let disposed = false;
    Promise.all([reportRows(token, job.job_id, 'exact', upload?.targets || []), reportRows(token, job.job_id, 'coverage', upload?.targets || [])]).then(([exact, coverage]) => {
      if (disposed) return;
      const count = (states: string[]) => new Set(job.tasks.filter(task => states.includes(task.status)).map(task => task.method_id)).size;
      const executionTargets = upload?.targets.filter(target => submitted?.target_ids.includes(target.target_id)) || [];
      const compatibleCore = tools.filter(tool => tool.profile === 'core' && !compatibility(tool, upload, executionTargets, submitted?.structure_origin || 'unknown'));
      const allCore = compatibleCore.length > 0 && compatibleCore.every(tool => executionTargets.every(target => job.tasks.some(task => task.method_id === tool.id && task.target_id === target.target_id && task.status === 'succeeded')));
      setResults({ status: 'ready', results: { exact: exact.rows, coverage: coverage.rows, successful: count(['succeeded']), skipped: count(['skipped']), failed: count(['failed', 'timed_out', 'cancelled']), allCompatibleCoreRan: allCore } });
      setOverlaps(exact.overlaps);
    }).catch(reason => { if (!disposed) setResults({ status: 'error', message: String(reason) }); });
    return () => { disposed = true; };
  }, [job]);

  async function connect() {
    setBusy(true); setError('');
    try {
      const registry = await request<{ tools: Tool[] }>(tokenInput, '/tools');
      generation.current += 1;
      setAccountRevision(previous => previous + 1); setUploadStatus('idle'); setUploadError('');
      setToken(tokenInput); setTokenInput(''); setTools(registry.tools); setUpload(null); setJob(null); setSubmitted(null); setResults({ status: 'unavailable' });
    } catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  }
  async function selectFile(file: File) {
    const current = ++generation.current;
    setUploadStatus('uploading'); setUploadError('');
    setBusy(true); setError(''); setUpload(null); setJob(null); setSubmitted(null); setResults({ status: 'unavailable' });
    try {
      const form = new FormData(); form.append('file', file);
      const preview = await request<Upload>(token, '/uploads', { method: 'POST', body: form });
      if (generation.current !== current) return;
      setUploadStatus('validated');
      setUpload(preview); setTargets(preview.input_type === 'FASTA' ? preview.targets.map(target => target.target_id) : []); setOrigin('unknown');
    } catch (reason) {
      if (generation.current === current) { setUploadStatus('error'); setUploadError(String(reason)); }
    }
    finally { if (generation.current === current) setBusy(false); }
  }
  async function submit(payload?: JobRequest) {
    if (!upload) return;
    setBusy(true); setError('');
    const body = payload || { upload_id: upload.upload_id, target_ids: targets, method_ids: methods, structure_origin: origin, parameters };
    try {
      const next = await request<Job>(token, '/jobs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      setResults({ status: 'loading' }); setOverlaps([]); setSubmitted(body); setJob(next);
    } catch (reason) { setError(String(reason)); }
    finally { setBusy(false); }
  }
  const running = !!job && !TERMINAL.has(job.status);
  const uploadDisabledReason = !token ? 'Enter your access token above and click Connect to choose or drop a file.'
    : running ? 'A job is running. Wait for it to finish, or cancel it and wait for cancellation before uploading another file.'
    : busy ? 'Wait for the current request to finish before choosing or dropping another file.' : undefined;
  return <main>
    <header><h1>B-cell epitope candidates</h1><p>Compare final outputs from the tools you used. Files should use the same target identifiers and numbering for matching candidates.</p></header>
    <section aria-label="Authentication"><h2>Local account</h2>
      <p>Enter your administrator-provided bearer token. It stays in memory, not browser storage. Reloading clears it.</p>
      <label>Access token<input type="password" autoComplete="off" value={tokenInput} onChange={event => setTokenInput(event.target.value)} /></label>
      <button disabled={busy || !tokenInput || running} onClick={() => void connect()}>{token ? 'Switch account' : 'Connect'}</button>
      {token && <button disabled={busy || running} onClick={() => { generation.current += 1; setAccountRevision(previous => previous + 1); setUploadStatus('idle'); setUploadError(''); setError(''); setToken(''); setTools([]); setUpload(null); setJob(null); setSubmitted(null); setResults({ status: 'unavailable' }); }}>Clear account</button>}
    </section>
    {error && <p role="alert">{error}</p>}
    {busy && <p role="status">Working with the local API...</p>}
    <nav aria-label="Analysis workflow" className="view-switch">
      <button aria-pressed={workflow === 'imports'} onClick={() => setWorkflow('imports')}>Compare existing outputs</button>
      <button aria-pressed={workflow === 'local'} onClick={() => setWorkflow('local')}>Local prediction jobs</button>
    </nav>
    <div hidden={workflow !== 'imports'}>
      <ImportResults key={accountRevision} token={token} />
    </div>
    <div hidden={workflow !== 'local'}>
    <UploadPicker key={accountRevision} onFileSelected={file => void selectFile(file)} disabled={!token || busy || running}
      disabledReason={uploadDisabledReason} uploadStatus={uploadStatus} uploadError={uploadError} />
    {upload && <section aria-label="Validated preview"><h2>{upload.input_type} preview</h2><p>SHA-256: <code>{upload.sha256}</code></p>
      {upload.warnings.map((warning, index) => <p className="warning" key={index}>{warning}</p>)}
      {upload.input_type === 'PDB' && <><p>Select antigen chains explicitly. Model 1 is displayed first; no chains are preselected. Structural context is single-chain.</p><label>Structure origin<select aria-label="Structure origin" disabled={running} value={origin} onChange={event => setOrigin(event.target.value as JobRequest['structure_origin'])}><option value="unknown">Unknown (structure methods disabled)</option><option value="experimental">Experimental</option><option value="alphafold">AlphaFold</option></select></label></>}
      {upload.targets.map(target => <div key={target.target_id} className="target"><label><input type="checkbox" disabled={running} checked={targets.includes(target.target_id)} onChange={event => setTargets(previous => event.target.checked ? [...previous, target.target_id] : previous.filter(id => id !== target.target_id))} />{target.original_record_id}{target.chain_id !== null ? ` / model ${target.model_id} / chain ${target.chain_id || '(blank)'}` : ''} ({target.sequence.length} residues)</label><p>Coordinate basis: {target.coordinate_basis}</p><details><summary>Sequence and immutable coordinate mapping</summary><pre>{target.sequence}</pre><pre>{JSON.stringify(target.residue_map, null, 2)}</pre></details></div>)}
    </section>}
    <section aria-labelledby="execution-heading"><h2 id="execution-heading">Local predictors</h2>
      {!token && <p>Connect to load the authoritative registry.</p>}
      {token && readyToolCount === 0 && <p role="status" className="warning">
        No local predictors are ready. {upload ? 'Your file was uploaded and validated successfully. ' : 'You can upload and preview a protein file. '}
        Predictor selection and running predictions remain unavailable until at least one local predictor is installed, verified, and enabled. This is not a file or login error. Expand a method below for its blocker and required next steps.
      </p>}
      {tools.map(tool => {
        const reason = blocked(tool, upload, selectedTargets, origin);
        return <div key={tool.id} className="tool"><label><input type="checkbox" disabled={!!reason || running} checked={methods.includes(tool.id)} onChange={event => setMethods(previous => event.target.checked ? [...previous, tool.id] : previous.filter(id => id !== tool.id))} />{tool.display_name} ({tool.profile}; {tool.category})</label><p>{reason || 'Ready and compatible'}</p>
          <details><summary>Readiness, limitations and parameters</summary><p>Family: {tool.family}; status: {tool.status}</p>{tool.limitations.map((text, index) => <p key={index}>{text}</p>)}{tool.blockers?.map((item, index) => <p key={index}>{item.remediation}</p>)}
            <p>Recorded defaults: <code>{JSON.stringify(tool.default_parameters)}</code></p>
            {Object.entries(tool.parameter_definitions || {}).map(([name, definition]) => {
              const value = parameters[tool.id]?.[name] ?? tool.default_parameters[name] ?? '';
              const update = (next: string | number | boolean | undefined) => setParameters(previous => { const chosen = { ...previous[tool.id] }; if (next === undefined) { delete chosen[name]; } else { chosen[name] = next; } return { ...previous, [tool.id]: chosen }; });
              return <label key={name}>{name}{definition.required ? ' (required: choose a value)' : ''}{definition.description ? <small> {definition.description}</small> : null}{definition.enum ? <select disabled={running || !methods.includes(tool.id)} value={String(value)} onChange={event => update(definition.enum!.find(item => String(item) === event.target.value)!)}>{definition.enum.map(item => <option key={String(item)} value={String(item)}>{String(item)}</option>)}</select> : <input disabled={running || !methods.includes(tool.id)} type={definition.type === 'boolean' ? 'checkbox' : definition.type === 'string' ? 'text' : 'number'} checked={definition.type === 'boolean' ? Boolean(value) : undefined} value={definition.type === 'boolean' ? undefined : String(value)} min={definition.minimum} max={definition.maximum} step={definition.type === 'integer' ? 1 : 'any'} onChange={event => update(definition.type === 'boolean' ? event.target.checked : definition.type === 'string' ? event.target.value : event.target.value === '' ? undefined : Number(event.target.value))} />}</label>;
            })}
          </details></div>;
      })}
      {upload && readyToolCount > 0 && methods.length === 0 && <p className="warning">No compatible verified predictor selected. Submission is blocked; no substitute predictions will be generated.</p>}
      <button disabled={busy || running || !upload || !targets.length || !methods.length} onClick={() => void submit()}>Run local predictions</button>
    </section>
    {job && <section aria-label="Job progress"><h2>Job: {job.status}</h2><p><code>{job.job_id}</code></p><p>{Object.entries(job.counts).map(([state, count]) => `${state}: ${count}`).join('; ')}</p>
      {job.status === 'partial_success' && <p role="alert">Partial success: not every method/target completed successfully.</p>}
      <ul>{job.tasks.map(task => <li key={task.task_id}>{task.method_id} / {task.target_id}: {task.status}{task.failure_reason && ` - ${task.failure_reason}`}</li>)}</ul>
      <button disabled={busy || !running || job.cancel_requested} onClick={() => { setBusy(true); void request<Job>(token, `/jobs/${job.job_id}/cancel`, { method: 'POST' }).then(setJob).catch(reason => setError(String(reason))).finally(() => setBusy(false)); }}>{job.cancel_requested ? 'Cancellation requested' : 'Cancel job'}</button>
      <button disabled={busy || running || !submitted} onClick={() => void submit(submitted!)}>Rerun same configuration</button>
      <details><summary>Execution provenance</summary><p>Registry SHA-256: {job.registry_hash}</p><pre>{JSON.stringify(submitted, null, 2)}</pre></details>
      <label>Download view<select value={downloadView} onChange={event => setDownloadView(event.target.value)}><option value="exact">Exact</option><option value="coverage">Coverage</option></select></label>
      {['csv', 'tsv', 'json', 'residue_tsv'].map(format => <button key={format} onClick={() => void download(token, job.job_id, format, downloadView).catch(reason => setError(String(reason)))}>Download {format}</button>)}
      <p>Downloads include the complete selected view, not display filters. JSON includes thresholds, warnings, parameters and all committed evidence.</p>
    </section>}
    <ResultsPanel key={job?.job_id || 'none'} state={results} />
    {overlaps.length > 0 && job && <details><summary>Discontinuous pairwise intersection / Jaccard (separate evidence)</summary><pre>{JSON.stringify(overlaps, null, 2)}</pre></details>}
    </div>
  </main>;
}

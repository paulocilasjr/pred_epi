import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { App } from './App';

afterEach(() => vi.restoreAllMocks());
const tool = { id: 'verified-test', display_name: 'Synthetic test method', family: 'test', profile: 'core', category: 'predictor', enabled: true, status: 'ready', input_types: ['FASTA'], default_parameters: {}, limitations: [] };
const target = { target_id: 't1', original_record_id: 'record', sequence: 'ACDE', model_id: null, chain_id: null, coordinate_basis: 'fasta', residue_map: [] };
const response = (value: unknown) => Promise.resolve(new Response(JSON.stringify(value), { status: 200, headers: { 'Content-Type': 'application/json' } }));
async function connect() {
  await userEvent.click(screen.getByRole('button', { name: 'Local prediction jobs' }));
  await userEvent.type(screen.getByLabelText('Access token'), 'test-token-not-a-production-credential');
  await userEvent.click(screen.getByRole('button', { name: 'Connect' }));
  await screen.findByText('Synthetic test method (core; predictor)');
}
it('requires authentication and fails closed without a ready predictor', async () => {
  const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(() => response({ tools: [{ ...tool, enabled: false, status: 'needs_artifact' }] }));
  render(<App />);
  expect(screen.getByRole('button', { name: 'Compare existing outputs' })).toHaveAttribute('aria-pressed', 'true');
  await userEvent.click(screen.getByRole('button', { name: 'Local prediction jobs' }));
  expect(screen.getByRole('button', { name: 'Run local predictions' })).toBeDisabled();
  expect(screen.getByLabelText('Choose a FASTA or PDB file')).toBeDisabled();
  expect(screen.getByLabelText('Choose a FASTA or PDB file')).toHaveAccessibleDescription(/click Connect/);
  expect(fetchSpy).not.toHaveBeenCalled();
  await connect();
  expect(screen.getByRole('checkbox', { name: /Synthetic/ })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Run local predictions' })).toBeDisabled();
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
});
it('shows rejected uploads next to the picker and clears selection when signing out', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(url => String(url).endsWith('/tools')
    ? response({ tools: [tool] })
    : Promise.resolve(new Response(JSON.stringify({ detail: 'Invalid synthetic input' }), { status: 422 })));
  render(<App />); await connect();
  const picker = screen.getByLabelText('Choose a FASTA or PDB file');
  await userEvent.upload(picker, new File(['invalid'], 'synthetic.fa'));
  expect(await screen.findByRole('alert')).toHaveTextContent('Upload failed: Error: Invalid synthetic input');
  expect(picker).toBeEnabled();
  expect(screen.getByText('Not uploaded or validated: synthetic.fa.')).toBeVisible();
  expect(screen.queryByRole('heading', { name: 'FASTA preview' })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Clear account' }));
  expect(screen.queryByText(/synthetic.fa/)).not.toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(screen.getByLabelText('Choose a FASTA or PDB file')).toBeDisabled();
});
it('clears the previous file selection after switching accounts', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(url => response(String(url).endsWith('/tools')
    ? { tools: [tool] }
    : { upload_id: 'u1', input_type: 'FASTA', sha256: 'abc', targets: [target], warnings: [] }));
  render(<App />); await connect();
  await userEvent.upload(screen.getByLabelText('Choose a FASTA or PDB file'), new File(['>record\nACDE'], 'synthetic.fa'));
  await screen.findByText('Uploaded and validated: synthetic.fa. Review the preview below.');
  await userEvent.type(screen.getByLabelText('Access token'), 'another-test-token');
  await userEvent.click(screen.getByRole('button', { name: 'Switch account' }));
  await waitFor(() => expect(screen.queryByText(/synthetic.fa/)).not.toBeInTheDocument());
  expect(screen.queryByRole('heading', { name: 'FASTA preview' })).not.toBeInTheDocument();
  expect(screen.getByLabelText('Choose a FASTA or PDB file')).toBeEnabled();
});
it('uploads real multipart and submits authoritative preview IDs with core defaults', async () => {
  const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((url) => {
    if (String(url).endsWith('/tools')) return response({ tools: [tool, { ...tool, id: 'optional', display_name: 'Optional test', profile: 'optional' }] });
    if (String(url).endsWith('/uploads')) return response({ upload_id: 'u1', input_type: 'FASTA', sha256: 'abc', targets: [target], warnings: [] });
    return Promise.resolve(new Response(JSON.stringify({ detail: 'Synthetic submission rejection' }), { status: 422 }));
  });
  render(<App />); await connect();
  await userEvent.upload(screen.getByLabelText('Choose a FASTA or PDB file'), new File(['>record\nACDE'], 'test.fa'));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Run local predictions' })).toBeEnabled());
  expect(screen.getByRole('checkbox', { name: /Optional test/ })).not.toBeChecked();
  await userEvent.click(screen.getByRole('button', { name: 'Run local predictions' }));
  await screen.findByRole('alert');
  const call = fetchSpy.mock.calls.find(([url]) => String(url).endsWith('/jobs'))!;
  expect(JSON.parse(call[1]!.body as string)).toEqual({ upload_id: 'u1', target_ids: ['t1'], method_ids: ['verified-test'], structure_origin: 'unknown', parameters: {} });
  expect(fetchSpy.mock.calls.find(([url]) => String(url).endsWith('/uploads'))![1]!.body).toBeInstanceOf(FormData);
});
it('explains a successful upload separately from zero ready predictors', async () => {
  const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(url => response(
    String(url).endsWith('/tools')
      ? { tools: [{ ...tool, enabled: false, status: 'test_failed' }] }
      : { upload_id: 'u1', input_type: 'FASTA', sha256: 'abc', targets: [target], warnings: [] },
  ));
  render(<App />);
  await connect();
  expect(screen.getByText(/No local predictors are ready/)).toHaveTextContent('You can upload and preview');
  expect(screen.getByLabelText('Choose a FASTA or PDB file')).toBeEnabled();
  await userEvent.upload(screen.getByLabelText('Choose a FASTA or PDB file'), new File(['>record\nACDE'], 'test.fa'));
  await screen.findByRole('heading', { name: 'FASTA preview' });
  expect(screen.getByText(/No local predictors are ready/)).toHaveTextContent('Your file was uploaded and validated successfully');
  expect(screen.getByText(/No local predictors are ready/)).toHaveTextContent('This is not a file or login error');
  expect(screen.getByRole('checkbox', { name: /Synthetic test method/ })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Run local predictions' })).toBeDisabled();
  expect(fetchSpy.mock.calls.some(([url]) => String(url).endsWith('/jobs'))).toBe(false);
});
it('requires explicit antigen chain selection and preserves origin controls', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(url => response(String(url).endsWith('/tools') ? { tools: [tool] } : { upload_id: 'u2', input_type: 'PDB', sha256: 'abc', targets: [{ ...target, chain_id: 'A', model_id: 1, coordinate_basis: 'observed' }], warnings: ['Observed-sequence fallback'] }));
  render(<App />); await connect();
  await userEvent.upload(screen.getByLabelText('Choose a FASTA or PDB file'), new File(['HEADER test'], 'test.pdb'));
  const chain = await screen.findByRole('checkbox', { name: /record \/ model 1 \/ chain A/ });
  expect(chain).not.toBeChecked();
  expect(screen.getByRole('button', { name: 'Run local predictions' })).toBeDisabled();
  expect(screen.getByLabelText('Structure origin')).toHaveValue('unknown');
  await userEvent.click(chain);
  await waitFor(() => expect(screen.getByRole('button', { name: 'Run local predictions' })).toBeEnabled());
});

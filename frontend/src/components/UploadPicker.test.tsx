import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { MAX_UPLOAD_BYTES, UploadPicker } from './UploadPicker';

const proteinFile = () => new File(['>test\nACDEFGHIK\n'], 'protein.fasta', { type: 'text/plain' });

describe('UploadPicker', () => {
  it('supports the labelled file picker without pretending to upload', async () => {
    const selected = vi.fn();
    render(<UploadPicker onFileSelected={selected} />);
    const file = proteinFile();
    await userEvent.upload(screen.getByLabelText('Choose a FASTA or PDB file'), file);
    expect(selected).toHaveBeenCalledWith(file);
    expect(screen.getByRole('status')).toHaveTextContent('Selected locally: protein.fasta. Server validation has not completed.');
  });

  it('supports drag and drop', () => {
    const selected = vi.fn();
    render(<UploadPicker onFileSelected={selected} />);
    const file = new File(['HEADER test'], 'structure.pdb');
    fireEvent.drop(screen.getByLabelText('Choose a FASTA or PDB file'), { dataTransfer: { files: [file] } });
    expect(selected).toHaveBeenCalledWith(file);
  });

  it.each([
    [new File(['bad'], 'protein.exe'), 'Choose a FASTA'],
    [new File([], 'protein.fa'), 'The file is empty'],
  ])('rejects invalid file %s', (file, message) => {
    const selected = vi.fn();
    render(<UploadPicker onFileSelected={selected} />);
    fireEvent.change(screen.getByLabelText('Choose a FASTA or PDB file'), { target: { files: [file] } });
    expect(screen.getByRole('alert')).toHaveTextContent(message);
    expect(selected).not.toHaveBeenCalled();
  });

  it('rejects oversized files without reading their contents', () => {
    const selected = vi.fn();
    const file = proteinFile();
    Object.defineProperty(file, 'size', { value: MAX_UPLOAD_BYTES + 1 });
    render(<UploadPicker onFileSelected={selected} />);
    fireEvent.drop(screen.getByLabelText('Choose a FASTA or PDB file'), { dataTransfer: { files: [file] } });
    expect(screen.getByRole('alert')).toHaveTextContent('10 MiB');
    expect(selected).not.toHaveBeenCalled();
  });

  it('rejects a multi-file drop', () => {
    const selected = vi.fn();
    render(<UploadPicker onFileSelected={selected} />);
    fireEvent.drop(screen.getByLabelText('Choose a FASTA or PDB file'), { dataTransfer: { files: [proteinFile(), proteinFile()] } });
    expect(screen.getByRole('alert')).toHaveTextContent('one FASTA or PDB file');
    expect(selected).not.toHaveBeenCalled();
  });

  it('does not accept dropped files when disabled', () => {
    const selected = vi.fn();
    render(<UploadPicker onFileSelected={selected} disabled disabledReason="Connect before uploading." />);
    const picker = screen.getByLabelText('Choose a FASTA or PDB file');
    expect(picker).toBeDisabled();
    expect(picker).toHaveAccessibleDescription(/Connect before uploading/);
    fireEvent.drop(picker, { dataTransfer: { files: [proteinFile()] } });
    expect(selected).not.toHaveBeenCalled();
  });

  it('distinguishes pending, validated and failed server states', () => {
    const selected = vi.fn();
    const { rerender } = render(<UploadPicker onFileSelected={selected} />);
    fireEvent.change(screen.getByLabelText('Choose a FASTA or PDB file'), { target: { files: [proteinFile()] } });
    rerender(<UploadPicker onFileSelected={selected} uploadStatus="uploading" disabled />);
    expect(screen.getByRole('status')).toHaveTextContent('Uploading and validating: protein.fasta.');
    rerender(<UploadPicker onFileSelected={selected} uploadStatus="validated" />);
    expect(screen.getByRole('status')).toHaveTextContent('Uploaded and validated: protein.fasta.');
    rerender(<UploadPicker onFileSelected={selected} uploadStatus="error" uploadError="Invalid file content" />);
    expect(screen.getByRole('status')).toHaveTextContent('Not uploaded or validated: protein.fasta.');
    expect(screen.getByRole('alert')).toHaveTextContent('Invalid file content');
    expect(screen.getByLabelText('Choose a FASTA or PDB file')).toHaveAccessibleDescription(/Invalid file content/);
  });

  it('retains the accepted selection and explains a later invalid choice', () => {
    const selected = vi.fn();
    render(<UploadPicker onFileSelected={selected} />);
    const picker = screen.getByLabelText('Choose a FASTA or PDB file');
    fireEvent.change(picker, { target: { files: [proteinFile()] } });
    fireEvent.change(picker, { target: { files: [new File(['bad'], 'bad.txt')] } });
    expect(screen.getByRole('status')).toHaveTextContent('protein.fasta');
    expect(screen.getByRole('alert')).toBeVisible();
    expect(selected).toHaveBeenCalledTimes(1);
  });
});

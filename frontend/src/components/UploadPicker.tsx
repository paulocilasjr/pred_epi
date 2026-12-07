import { useId, useState, type DragEvent } from 'react';

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
const ACCEPTED_EXTENSION = /\.(fasta|fa|faa|pdb)$/i;

interface UploadPickerProps {
  onFileSelected: (file: File) => void;
  disabled?: boolean;
  disabledReason?: string;
  uploadStatus?: 'idle' | 'uploading' | 'validated' | 'error';
  uploadError?: string;
}

export function UploadPicker({ onFileSelected, disabled = false, disabledReason,
  uploadStatus = 'idle', uploadError }: UploadPickerProps) {
  const id = useId();
  const [error, setError] = useState<string | null>(null);
  const [filename, setFilename] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  function select(files: FileList | readonly File[]) {
    if (disabled || files.length === 0) return;
    if (files.length !== 1) {
      setError('Choose one FASTA or PDB file at a time.');
      return;
    }
    const file = files[0];
    if (!file) return;
    if (!ACCEPTED_EXTENSION.test(file.name)) {
      setError('Choose a FASTA (.fasta, .fa, .faa) or PDB (.pdb) file.');
    } else if (file.size === 0) {
      setError('The file is empty. Choose a file containing protein records.');
    } else if (file.size > MAX_UPLOAD_BYTES) {
      setError('The file exceeds the 10 MiB upload limit.');
    } else {
      setError(null);
      setFilename(file.name);
      onFileSelected(file);
    }
  }

  function drop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (!disabled) select(event.dataTransfer.files);
  }

  return (
    <section aria-labelledby={`${id}-heading`}>
      <h2 id={`${id}-heading`}>Protein input</h2>
      <div
        className={`dropzone${dragging ? ' dragging' : ''}`}
        aria-disabled={disabled}
        onDragOver={(event) => { event.preventDefault(); if (!disabled) setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={drop}
      >
        <label htmlFor={`${id}-file`}>Choose a FASTA or PDB file</label>
        <p id={`${id}-help`}>{disabled
          ? disabledReason || 'File selection is temporarily unavailable.'
          : 'Drop one file here or use the file picker. Maximum 10 MiB. Selecting a file starts upload and server validation.'}</p>
        <input
          id={`${id}-file`}
          type="file"
          accept=".fasta,.fa,.faa,.pdb"
          disabled={disabled}
          aria-describedby={`${id}-help ${id}-status${error ? ` ${id}-error` : ''}${uploadError ? ` ${id}-upload-error` : ''}`}
          aria-invalid={Boolean(error || uploadError)}
          onChange={(event) => {
            if (event.currentTarget.files) select(event.currentTarget.files);
            event.currentTarget.value = '';
          }}
        />
      </div>
      {error && <p id={`${id}-error`} role="alert">{error}</p>}
      {uploadError && <p id={`${id}-upload-error`} role="alert">Upload failed: {uploadError} Choose the file again to retry.</p>}
      <p id={`${id}-status`} role="status">{!filename ? 'No file selected.'
        : uploadStatus === 'uploading' ? `Uploading and validating: ${filename}.`
        : uploadStatus === 'validated' ? `Uploaded and validated: ${filename}. Review the preview below.`
        : uploadStatus === 'error' ? `Not uploaded or validated: ${filename}.`
        : `Selected locally: ${filename}. Server validation has not completed.`}</p>
    </section>
  );
}

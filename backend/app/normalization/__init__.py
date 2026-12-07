"""Bounded upload validation. Raw original bytes are never rewritten."""
from __future__ import annotations

import hashlib
from pathlib import PurePath
from typing import Literal
from uuid import uuid4

from pydantic import Field

from ..schemas import AMINO_ACIDS, Contract, Residue, Target

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_TARGETS = 20
MAX_RESIDUES = 2000


class UploadValidationError(ValueError):
    """An actionable input error safe to expose without echoing the sequence."""


class ParsedUpload(Contract):
    input_type: Literal["FASTA", "PDB"]
    original_filename: str
    original_bytes: bytes = Field(exclude=True, repr=False)
    sha256: str
    targets: tuple[Target, ...]
    warnings: tuple[str, ...] = ()


def parse_fasta(text: str) -> tuple[Target, ...]:
    records: list[tuple[str, str]] = []
    headers: set[str] = set()
    header: str | None = None
    parts: list[str] = []
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if line.startswith(">"):
            if header is not None:
                records.append((header, "".join(parts)))
            header = line[1:]
            if not header.strip() or len(header) > 1000 or any(ord(char) < 32 for char in header):
                raise UploadValidationError(f"FASTA line {line_number}: header must contain 1-1000 printable characters.")
            if header.strip() in headers:
                raise UploadValidationError(f"FASTA line {line_number}: duplicate header; give every record a unique full header.")
            headers.add(header.strip())
            if len(headers) > MAX_TARGETS:
                raise UploadValidationError(f"At most {MAX_TARGETS} FASTA records are allowed.")
            parts = []
        else:
            if header is None:
                raise UploadValidationError(f"FASTA line {line_number}: sequence appears before a >header.")
            # A warning at the upload boundary records case normalization.
            sequence = line.upper()
            if not set(sequence) <= AMINO_ACIDS:
                raise UploadValidationError(f"FASTA line {line_number}: only the 20 canonical amino-acid letters are supported; remove gaps, whitespace, digits or ambiguous symbols explicitly.")
            parts.append(sequence)
            if sum(map(len, parts)) > MAX_RESIDUES:
                raise UploadValidationError(f"Each target must contain at most {MAX_RESIDUES} residues; automatic truncation is forbidden.")
    if header is not None:
        records.append((header, "".join(parts)))
    if not records:
        raise UploadValidationError("FASTA contains no records.")
    targets = []
    for header, sequence in records:
        if not sequence:
            raise UploadValidationError("FASTA contains an empty sequence record; every header needs a sequence.")
        target_id = str(uuid4())
        residues = tuple(Residue(target_id=target_id, canonical_pos=position, amino_acid=letter,
                                 observed=False, segment_id=0) for position, letter in enumerate(sequence, 1))
        targets.append(Target(target_id=target_id, original_record_id=header, sequence=sequence,
                              coordinate_basis="fasta", residue_map=residues))
    return tuple(targets)


def parse_upload(data: bytes, filename: str) -> ParsedUpload:
    if not isinstance(data, bytes):
        raise UploadValidationError("Upload must be bytes.")
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise UploadValidationError("Upload must be nonempty and no larger than 10 MiB.")
    if not filename or "\x00" in filename:
        raise UploadValidationError("Upload needs a valid filename.")
    extension = PurePath(filename).suffix.lower()
    if extension not in {".fa", ".faa", ".fasta", ".pdb"}:
        raise UploadValidationError("Supported extensions: .fa, .faa, .fasta, .pdb.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UploadValidationError("Upload must be UTF-8 text, not binary.") from exc
    if any(ord(char) < 32 and char not in "\r\n\t" for char in text):
        raise UploadValidationError("Upload contains binary/control characters.")
    if text.lstrip().startswith(">"):
        input_type = "FASTA"
        targets = parse_fasta(text)
        warnings: tuple[str, ...] = (
            ("Lowercase FASTA amino-acid letters normalized to uppercase; original bytes retained.",)
            if any(any(char.islower() for char in line) for line in text.splitlines()
                   if not line.startswith(">")) else ()
        )
    elif any(line[:6].strip() in {"ATOM", "HETATM"} for line in text.splitlines()):
        from .pdb import parse_pdb
        input_type = "PDB"
        targets, warnings = parse_pdb(text)
    else:
        raise UploadValidationError("Content is not recognizable FASTA or PDB; extension alone is not trusted.")
    expected_type = "PDB" if extension == ".pdb" else "FASTA"
    if input_type != expected_type:
        raise UploadValidationError(f"Filename extension indicates {expected_type}, but content is {input_type}; rename the file correctly.")
    digest = hashlib.sha256(data).hexdigest()
    stable_targets = []
    for index, target in enumerate(targets):
        identifier = f"t_{digest}_{index + 1}"
        residues = tuple(residue.model_copy(update={"target_id": identifier}) for residue in target.residue_map)
        stable_targets.append(target.model_copy(update={"target_id": identifier, "residue_map": residues}))
    return ParsedUpload(input_type=input_type, original_filename=filename, original_bytes=data,
                        sha256=digest, targets=tuple(stable_targets), warnings=warnings)

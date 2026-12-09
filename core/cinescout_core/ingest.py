"""Read an uploaded frequency-scout series: DICOM parsing, de-identification,
series grouping, InstanceNumber ordering and validation.

Nothing here writes to disk. PHI is removed in memory, right after parsing,
before any other stage sees the dataset.
"""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from typing import Iterable

import numpy as np
import pydicom
from pydicom.errors import InvalidDicomError

# --- DICOM PS3.15 Annex E basic application-level confidentiality profile -------
# Attributes removed or blanked (subset that can occur in MR image objects).
# Private tags are removed separately (remove_private_tags()).
PHI_KEYWORDS: tuple[str, ...] = (
    "AccessionNumber", "AcquisitionDate", "AcquisitionDateTime", "AcquisitionTime",
    "AdditionalPatientHistory", "AdmittingDiagnosesDescription", "Allergies",
    "ConsultingPhysicianName", "ContentDate", "ContentTime", "CountryOfResidence",
    "CurrentPatientLocation", "DeviceSerialNumber", "EthnicGroup", "FrameOfReferenceUID",
    "InstanceCreationDate", "InstanceCreationTime", "InstitutionAddress",
    "InstitutionalDepartmentName", "InstitutionName", "IssuerOfPatientID",
    "MedicalRecordLocator", "MilitaryRank", "NameOfPhysiciansReadingStudy",
    "Occupation", "OperatorsName", "OtherPatientIDs", "OtherPatientIDsSequence",
    "OtherPatientNames", "PatientAddress", "PatientAge", "PatientBirthDate",
    "PatientBirthName", "PatientBirthTime", "PatientComments", "PatientID",
    "PatientInsurancePlanCodeSequence", "PatientMotherBirthName", "PatientName",
    "PatientReligiousPreference", "PatientSex", "PatientSize",
    "PatientTelephoneNumbers", "PatientWeight", "PerformedProcedureStepDescription",
    "PerformedProcedureStepID", "PerformedProcedureStepStartDate",
    "PerformedProcedureStepStartTime", "PerformingPhysicianName", "PhysiciansOfRecord",
    "ReferencedPatientSequence", "ReferencedStudySequence", "ReferringPhysicianName",
    "RequestAttributesSequence", "RequestingPhysician", "SeriesDate", "SeriesTime",
    "SourceImageSequence", "StationName", "StudyDate", "StudyDescription", "StudyID",
    "StudyTime", "PatientState", "PregnancyStatus", "SmokingStatus",
    "MedicalAlerts", "ResponsiblePerson", "ResponsibleOrganization",
)

KEEP_FOR_ANALYSIS = (
    "Modality", "MagneticFieldStrength", "SequenceName", "FlipAngle", "Rows", "Columns",
    "InstanceNumber", "SeriesInstanceUID", "PixelSpacing", "RescaleSlope",
    "RescaleIntercept", "SeriesDescription", "ImagingFrequency",
)


@dataclass
class Issue:
    code: str
    severity: str  # "block" | "warn"
    message: str
    fix: str = ""


@dataclass
class Series:
    images: list[np.ndarray]          # float32, rescaled, H×W, ordered by InstanceNumber
    instance_numbers: list[int]
    label: str                        # non-identifying label shown in the UI
    meta: dict = field(default_factory=dict)
    skipped_files: int = 0


class IngestError(Exception):
    def __init__(self, issues: list[Issue]):
        super().__init__("; ".join(i.message for i in issues))
        self.issues = issues


def deidentify(ds: pydicom.Dataset) -> pydicom.Dataset:
    """Remove PS3.15 basic-profile PHI attributes and all private tags, in place."""
    for kw in PHI_KEYWORDS:
        if kw in ds:
            delattr(ds, kw)
    ds.remove_private_tags()
    return ds


def _expand(files: Iterable[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    out: list[tuple[str, bytes]] = []
    for name, data in files:
        if name.lower().endswith(".zip") or data[:4] == b"PK\x03\x04":
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    for info in zf.infolist():
                        if not info.is_dir():
                            out.append((info.filename, zf.read(info)))
                continue
            except zipfile.BadZipFile:
                pass
        out.append((name, data))
    return out


def read_series(files: Iterable[tuple[str, bytes]]) -> tuple[Series, list[Issue]]:
    """Parse uploaded files. Raises IngestError on blocking problems.

    Returns the series plus non-blocking warnings.
    """
    issues: list[Issue] = []
    datasets: list[pydicom.Dataset] = []
    skipped = 0
    for name, data in _expand(files):
        base = name.replace("\\", "/").rsplit("/", 1)[-1]
        if base.startswith(".") or base.upper() == "DICOMDIR":
            skipped += 1
            continue
        try:
            ds = pydicom.dcmread(io.BytesIO(data))
        except (InvalidDicomError, Exception):
            skipped += 1
            continue
        if "PixelData" not in ds:
            skipped += 1
            continue
        datasets.append(deidentify(ds))

    if not datasets:
        raise IngestError([Issue("NO_DICOM", "block", "No DICOM images were found in the upload.",
                                 "Upload the folder of the frequency-scout series, or a .zip of it.")])
    if skipped:
        issues.append(Issue("SKIPPED_FILES", "warn", f"{skipped} non-image file(s) were skipped.",
                            "No action needed."))

    uids = sorted({str(getattr(d, "SeriesInstanceUID", "")) for d in datasets})
    if len(uids) > 1:
        descs = sorted({str(getattr(d, "SeriesDescription", "") or "unnamed") for d in datasets})
        raise IngestError([Issue("MIXED_SERIES", "block",
                                 f"{len(uids)} series were found in one upload ({', '.join(descs)}).",
                                 "Upload one frequency-scout series at a time.")])

    if any(str(getattr(d, "Modality", "")) != "MR" for d in datasets):
        raise IngestError([Issue("NOT_MR", "block", "The images are not MR images.",
                                 "Upload a bSSFP frequency-scout MR series.")])

    if len(datasets) < 5:
        raise IngestError([Issue("TOO_FEW", "block",
                                 f"Only {len(datasets)} image(s) were found; at least 5 are needed.",
                                 "Upload the complete frequency-scout series.")])

    # Order by InstanceNumber, never by filename or position (Patient-BVE bug).
    def inst(d):
        v = getattr(d, "InstanceNumber", None)
        return int(v) if v is not None else None

    if any(inst(d) is None for d in datasets):
        raise IngestError([Issue("NO_INSTANCE_NUMBER", "block",
                                 "Some images have no InstanceNumber, so their order is unknown.",
                                 "Export the series again from the scanner without renaming.")])
    datasets.sort(key=inst)
    numbers = [inst(d) for d in datasets]
    if len(set(numbers)) != len(numbers):
        raise IngestError([Issue("DUPLICATE_INSTANCE", "block",
                                 "Two images share the same InstanceNumber.",
                                 "Upload each image of the series once.")])

    images: list[np.ndarray] = []
    for d in datasets:
        try:
            arr = d.pixel_array.astype(np.float32)
        except Exception:
            ts = getattr(getattr(d, "file_meta", None), "TransferSyntaxUID", None)
            name = getattr(ts, "name", str(ts))
            raise IngestError([Issue("UNSUPPORTED_COMPRESSION", "block",
                                     f"Unsupported DICOM compression: {name}.",
                                     "Export the series uncompressed (Explicit VR Little Endian).")])
        if arr.ndim == 3:  # multi-frame or RGB: take luminance / first frame
            arr = arr.mean(axis=-1) if arr.shape[-1] in (3, 4) else arr[0]
        slope = float(getattr(d, "RescaleSlope", 1) or 1)
        inter = float(getattr(d, "RescaleIntercept", 0) or 0)
        images.append(arr * slope + inter)

    shapes = {im.shape for im in images}
    if len(shapes) > 1:
        raise IngestError([Issue("MIXED_SIZE", "block", "The images have different matrix sizes.",
                                 "Upload a single frequency-scout series.")])

    first = datasets[0]
    full = list(range(1, max(numbers) + 1))
    missing = sorted(set(full) - set(numbers))
    if missing:
        issues.append(Issue("MISSING_IMAGES", "warn",
                            f"Image(s) {', '.join(map(str, missing))} are missing from the series.",
                            "Results use the images present; image numbers follow the scanner's numbering."))

    fs = getattr(first, "MagneticFieldStrength", None)
    if fs is not None and abs(float(fs) - 3.0) > 0.2:
        issues.append(Issue("FIELD_STRENGTH", "warn",
                            f"Field strength is {float(fs):g} T; CineScout was developed on 3 T.",
                            "Treat the recommendation with extra care."))

    meta = {
        "sequence": str(getattr(first, "SequenceName", "") or ""),
        "flip_angle": float(getattr(first, "FlipAngle", 0) or 0),
        "rows": int(getattr(first, "Rows", images[0].shape[0])),
        "columns": int(getattr(first, "Columns", images[0].shape[1])),
        "field_strength": float(fs) if fs is not None else None,
        "pixel_spacing": [float(x) for x in getattr(first, "PixelSpacing", [1.0, 1.0])],
        "n_images": len(images),
        "max_instance": max(numbers),
    }
    label = str(getattr(first, "SeriesDescription", "") or "").strip() or "Frequency scout"
    return Series(images=images, instance_numbers=numbers, label=label, meta=meta,
                  skipped_files=skipped), issues


def read_folder(path: str) -> tuple[Series, list[Issue]]:
    """Convenience for evals/tests: read every file in a local folder."""
    from pathlib import Path
    files = [(p.name, p.read_bytes()) for p in sorted(Path(path).iterdir()) if p.is_file()]
    return read_series(files)

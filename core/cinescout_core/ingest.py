"""Read an uploaded frequency-scout series: DICOM parsing, de-identification,
series grouping, InstanceNumber ordering and validation.

Nothing here writes to disk. PHI is removed in memory, right after parsing,
before any other stage sees the dataset.
"""
from __future__ import annotations

import io
import zipfile
import zlib
from dataclasses import dataclass, field
from typing import Iterable

import numpy as np
import pydicom
from pydicom.datadict import dictionary_has_tag, dictionary_VR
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
    # free text and contact details that are not person names by type
    "ImageComments", "PatientInstitutionResidence", "PersonAddress", "PersonTelephoneNumbers",
    "ReferringPhysicianAddress", "ReferringPhysicianTelephoneNumbers", "RequestedProcedureDescription",
    "RequestedProcedureID",
)

MAX_UNZIPPED = 200 * 1024 * 1024   # bytes; a scout is about 2 MB
MAX_ZIP_ENTRIES = 2000
MAX_IMAGES = 100                   # a scout has 13; every image is segmented, and other readers wait meanwhile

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
    """Remove PS3.15 basic-profile PHI attributes, every person name and all private tags, in place, inside nested
    sequences too."""
    for kw in PHI_KEYWORDS:
        if kw in ds:
            delattr(ds, kw)
    for tag in list(ds.keys()):
        vr = ds.get_item(tag).VR
        if vr is None and not tag.is_private and dictionary_has_tag(tag):  # implicit VR files do not name the type
            vr = dictionary_VR(tag)
        if vr == "PN":  # any person, also in fields the list does not know
            del ds[tag]
        elif vr == "SQ":
            for item in ds[tag].value:
                deidentify(item)
    ds.remove_private_tags()
    return ds


def _block(code: str, message: str, fix: str) -> IngestError:
    return IngestError([Issue(code, "block", message, fix)])


def _expand(files: Iterable[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    """Unpack .zip uploads. The sizes are checked before anything is unpacked, so a small file cannot fill the memory."""
    out: list[tuple[str, bytes]] = []
    left = MAX_UNZIPPED
    for name, data in files:
        if name.lower().endswith(".zip") or data[:4] == b"PK\x03\x04":
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    entries = [i for i in zf.infolist() if not i.is_dir()]
                    left -= sum(i.file_size for i in entries)
                    if left < 0 or len(entries) > MAX_ZIP_ENTRIES:
                        raise _block("ZIP_TOO_LARGE", "The .zip unpacks to far more than one frequency scout.",
                                     "Put only the frequency-scout series in the .zip.")
                    if any(i.flag_bits & 1 for i in entries):
                        raise _block("ZIP_PASSWORD", "The .zip is protected with a password.",
                                     "Upload it without a password, or upload the folder itself.")
                    out.extend((i.filename, zf.read(i)) for i in entries)
                continue
            except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError):
                raise _block("ZIP_DAMAGED", "The .zip is damaged or uses an unsupported format, so it can't be opened.",
                             "Create the .zip again, or upload the folder itself.")
        out.append((name, data))
    return out


def _number(ds: pydicom.Dataset, keyword: str) -> float | None:
    """A numeric header value, or None when it is absent, empty or not a finite number."""
    try:
        v = getattr(ds, keyword, None)
        x = float(v) if v is not None else None
    except (TypeError, ValueError):  # free text, or several values where one is expected
        return None
    return x if x is not None and np.isfinite(x) else None


def _spacing(ds: pydicom.Dataset) -> list[float]:
    try:
        row, col = (float(x) for x in ds.PixelSpacing)
        return [row, col]
    except (AttributeError, TypeError, ValueError):
        return [1.0, 1.0]


def _rescale(ds: pydicom.Dataset, keyword: str, default: float) -> float | None:
    """None when the value is there but cannot be read: guessing it would change every measurement."""
    try:
        empty = getattr(ds, keyword, None) is None
    except (TypeError, ValueError):
        return None
    return default if empty else _number(ds, keyword)


def _repeats(images: list[np.ndarray], numbers: list[int]) -> list[list[int]]:
    """Image numbers that share exactly the same pixels. Two acquisitions never do, because of noise."""
    groups: dict[bytes, list[int]] = {}
    for im, n in zip(images, numbers):
        groups.setdefault(im.tobytes(), []).append(n)
    return [g for g in groups.values() if len(g) > 1]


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
        issues.append(Issue("SKIPPED_FILES", "warn", "1 file that is not an image was skipped." if skipped == 1 else
                            f"{skipped} files that are not images were skipped.",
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
                                 f"Only {len(datasets)} {'image was' if len(datasets) == 1 else 'images were'} found; "
                                 "at least 5 are needed.",
                                 "Upload the complete frequency-scout series.")])

    if len(datasets) > MAX_IMAGES:
        raise _block("TOO_MANY", f"{len(datasets)} images were found; a frequency scout has about 13.",
                     "Upload only the frequency-scout series.")

    # Order by InstanceNumber, never by filename or position (Patient-BVE bug).
    def inst(d):
        v = _number(d, "InstanceNumber")
        return int(v) if v is not None else None

    if any(inst(d) is None for d in datasets):
        raise IngestError([Issue("NO_INSTANCE_NUMBER", "block",
                                 "Some images have no readable InstanceNumber, so their order is unknown.",
                                 "Export the series again from the scanner without renaming.")])
    datasets.sort(key=inst)
    numbers = [inst(d) for d in datasets]
    if len(set(numbers)) != len(numbers):
        raise IngestError([Issue("DUPLICATE_INSTANCE", "block",
                                 "Two images share the same InstanceNumber.",
                                 "Upload each image of the series once.")])

    # The offset is read from the image number, so a numbering that does not start near 1 says nothing about it.
    absent = max(numbers) - len([n for n in numbers if n >= 1])
    if min(numbers) < 0 or absent > len(numbers) + 10:
        raise _block("NUMBERING", f"The images are numbered {min(numbers)} to {max(numbers)}. CineScout reads the frequency "
                                  "offset from the image number, which should start at 1.",
                     "Export the original series from the scanner without renumbering it.")

    images: list[np.ndarray] = []
    blank: list[int] = []
    for d in datasets:
        if int(getattr(d, "NumberOfFrames", None) or 1) > 1:
            raise _block("MULTI_FRAME", "The images are stored as several frames in one file, which isn't supported.",
                         "Export the series as one file per image.")
        if str(getattr(d, "PhotometricInterpretation", "")) == "MONOCHROME1":
            raise _block("INVERTED_GREY", "The images are stored with inverted grey values, so dark bands would look bright.",
                         "Export the original images from the scanner (MONOCHROME2).")
        try:
            arr = d.pixel_array.astype(np.float32)
        except Exception:
            ts = getattr(getattr(d, "file_meta", None), "TransferSyntaxUID", None)
            if not getattr(ts, "is_compressed", False):
                raise _block("DAMAGED_IMAGE", f"Image {inst(d)} is damaged or incomplete.", "Copy or export the series again.")
            raise _block("UNSUPPORTED_COMPRESSION", f"Unsupported DICOM compression: {getattr(ts, 'name', str(ts))}.",
                         "Export the series uncompressed (Explicit VR Little Endian).")
        if arr.ndim == 3:  # multi-frame or RGB: take luminance / first frame
            arr = arr.mean(axis=-1) if arr.shape[-1] in (3, 4) else arr[0]
        slope, inter = _rescale(d, "RescaleSlope", 1.0), _rescale(d, "RescaleIntercept", 0.0)
        if slope is None or inter is None:
            raise _block("DAMAGED_HEADER", f"The brightness scaling of image {inst(d)} can't be read.",
                         "Copy or export the series again.")
        if arr.min() == arr.max():
            blank.append(inst(d))
        images.append(arr * (slope or 1.0) + inter)

    if blank:  # an empty image has no uneven signal, so it would look perfect
        named = "Image " + str(blank[0]) + " is" if len(blank) == 1 else "Images " + ", ".join(map(str, blank)) + " are"
        raise _block("BLANK_IMAGE", f"{named} blank.", "Export the series again and check that every image shows the heart.")

    shapes = {im.shape for im in images}
    if len(shapes) > 1:
        raise IngestError([Issue("MIXED_SIZE", "block", "The images have different matrix sizes.",
                                 "Upload a single frequency-scout series.")])

    repeated = _repeats(images, numbers)
    if repeated:  # the numbering still advances, so at least one of them is not at the offset its number says
        named = "; ".join("images " + " and ".join(map(str, g)) for g in repeated)
        issues.append(Issue("REPEATED_IMAGE", "warn", f"The same picture is stored more than once: {named}.",
                            "Check on the scanner that each frequency offset was acquired; "
                            "the offsets of these images may be wrong."))

    first = datasets[0]
    full = list(range(1, max(numbers) + 1))
    missing = sorted(set(full) - set(numbers))
    if missing:
        issues.append(Issue("MISSING_IMAGES", "warn",
                            (f"Image {missing[0]} is" if len(missing) == 1 else
                             f"Images {', '.join(map(str, missing[:-1]))} and {missing[-1]} are") + " missing from the series.",
                            "Results use the images present; image numbers follow the scanner's numbering."))

    fs = _number(first, "MagneticFieldStrength")
    if fs is not None and abs(fs - 3.0) > 0.2:
        issues.append(Issue("FIELD_STRENGTH", "warn",
                            f"Field strength is {fs:g} T; CineScout was developed on 3 T.",
                            "Treat the recommendation with extra care."))

    meta = {
        "sequence": str(getattr(first, "SequenceName", "") or ""),
        "flip_angle": _number(first, "FlipAngle") or 0.0,
        "rows": int(getattr(first, "Rows", images[0].shape[0])),
        "columns": int(getattr(first, "Columns", images[0].shape[1])),
        "field_strength": fs,
        "pixel_spacing": _spacing(first),
        "n_images": len(images),
        "min_instance": min(numbers),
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

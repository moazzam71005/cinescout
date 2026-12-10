"""Synthetic frequency-scout DICOM series (no patient data; CI-safe, D13).

A phantom 'heart' (blood pool + myocardium ring) in a body ellipse, with bSSFP-like
dark bands whose position moves with the frequency offset. The myocardium is
band-free at image 8 (+25 Hz) by construction.
"""
from __future__ import annotations

import io

import numpy as np
import pydicom
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, generate_uid, MRImageStorage

H, W = 256, 208
PERIOD, NW = 250.0, 34.0


def _grid():
    y, x = np.mgrid[0:H, 0:W]
    return x / W, y / H


def field_hz():
    x, y = _grid()
    return -32 + 150 * (x - .5) + 60 * (y - .5)


def ring_masks():
    x, y = _grid()
    r = np.hypot((x - .5) / .9 * W / H, (y - .5))
    return (r <= .07), (r > .07) & (r < .11)          # blood, myocardium


def band(eff):
    w = ((eff % PERIOD) + PERIOD) % PERIOD - PERIOD / 2
    return 1 - .92 * np.exp(-(w * w) / (2 * NW * NW))


def phantom(offset_hz: float, seed: int = 0, heart: bool = True) -> np.ndarray:
    rng = np.random.default_rng(seed)
    x, y = _grid()
    body = ((x - .5) / .42) ** 2 + ((y - .52) / .36) ** 2 < 1
    img = 40 + 20 * rng.random((H, W))
    img[body] = 380 + 40 * rng.random(body.sum())
    if heart:
        blood, myo = ring_masks()
        img[blood] = 900 + 40 * rng.random(blood.sum())
        img[myo] = 300 + 20 * rng.random(myo.sum())
    img = img * np.where(body, band(field_hz() + offset_hz), 1)
    return img.astype(np.uint16)


def dicom_bytes(pixels: np.ndarray, instance: int, series_uid: str, *, modality="MR",
                phi=True, flip=50.0, seq="*tfi2d1_91", field_strength=3.0) -> bytes:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = MRImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
    ds.SOPClassUID = MRImageStorage
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.Modality = modality
    ds.SeriesInstanceUID = series_uid
    ds.StudyInstanceUID = "1.2.3"
    ds.InstanceNumber = instance
    ds.MagneticFieldStrength = field_strength
    ds.FlipAngle = flip
    ds.SequenceName = seq
    ds.SeriesDescription = "FreqScout_SAX"
    if phi:
        ds.PatientName = "Doe^Jane"
        ds.PatientID = "MRN123456"
        ds.PatientBirthDate = "19700101"
        ds.InstitutionName = "Test Hospital"
        ds.StudyDate = "20260101"
        ds.add_new(0x00291010, "LO", "private-secret")
    ds.Rows, ds.Columns = pixels.shape
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated = 16
    ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 0
    ds.PixelData = pixels.astype(np.uint16).tobytes()
    buf = io.BytesIO()
    pydicom.dcmwrite(buf, ds, enforce_file_format=True)
    return buf.getvalue()


def series_files(n=13, skip=(), heart=True, uid=None, **kw) -> list[tuple[str, bytes]]:
    uid = uid or generate_uid()
    out = []
    for i in range(1, n + 1):
        if i in skip:
            continue
        hz = -150 + 25 * (i - 1)
        out.append((f"img{i:04d}.dcm", dicom_bytes(phantom(hz, i, heart), i, uid, **kw)))
    return out


class FakeSegmenter:
    """Returns the phantom's true myocardium (label 2) and blood pool (label 3)."""
    from pathlib import Path
    checkpoint = Path("synthetic-phantom.pkl")

    def __init__(self, heart=True):
        self.heart = heart

    def consensus(self, images, batched=False):
        blood, myo = ring_masks()
        m = np.zeros(images[0].shape, np.uint8)
        if self.heart:
            m[myo] = 2
            m[blood] = 3
        return m

    def consensus_with_agreement(self, images, batched=False):
        m = self.consensus(images)
        agree = (m == 2).astype(np.float32)
        return m, agree, [1.0 if self.heart else 0.0] * len(images)

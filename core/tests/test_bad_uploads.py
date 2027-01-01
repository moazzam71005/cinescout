"""Uploads that used to crash, hang or, worse, give a confident answer. All series are synthetic."""
import io
import zipfile

import numpy as np
import pydicom
import pytest
from pydicom.dataelem import RawDataElement
from pydicom.tag import Tag

from cinescout_core import ingest
from cinescout_core.ingest import IngestError, read_series
from cinescout_core.pipeline import AnalysisFailed, analyse

from synth import FakeSegmenter, series_files


def edited(change):
    """The phantom series after change(dataset, position) on every image."""
    out = []
    for i, (name, data) in enumerate(series_files()):
        ds = pydicom.dcmread(io.BytesIO(data))
        change(ds, i)
        buf = io.BytesIO()
        ds.save_as(buf)
        out.append((name, buf.getvalue()))
    return out


def pixels(ds, arr):
    ds.PixelData = arr.astype(np.uint16).tobytes()


def renumber(start):
    return lambda ds, i: setattr(ds, "InstanceNumber", start + i)


def zipped(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files:
            z.writestr(name, data)
    return buf.getvalue()


def code_of(files):
    with pytest.raises(IngestError) as e:
        read_series(files)
    issue = e.value.issues[0]
    assert issue.severity == "block" and issue.message and issue.fix
    return issue.code, issue.message


def blank(which):
    def change(ds, i):
        if i in which:
            pixels(ds, np.zeros(ds.pixel_array.shape))
    return change


def test_a_blank_image_is_named_and_refused():
    assert code_of(edited(blank({2}))) == ("BLANK_IMAGE", "Image 3 is blank.")


def test_a_blank_series_never_gets_a_recommendation():
    with pytest.raises(AnalysisFailed) as e:
        analyse(edited(blank(range(13))), segmenter=FakeSegmenter(), use_llm=False, use_arbitration=False)
    assert e.value.issues[0].code == "BLANK_IMAGE"


@pytest.mark.parametrize("start", [-3, 101, 5_000_000])   # the last one used to hang the server
def test_numbering_that_says_nothing_about_the_offset_is_refused(start):
    code, message = code_of(edited(renumber(start)))
    assert code == "NUMBERING" and f"{start} to {start + 12}" in message


def test_numbering_from_zero_is_analysed_without_trusting_the_hz():
    files = edited(renumber(0))
    r = analyse(files, segmenter=FakeSegmenter(), use_llm=False, use_arbitration=False)
    assert not r.protocol.sign_confirmed and "OFFSETS_ASSUMED" in {i.code for i in r.issues}


def test_images_missing_from_the_start_are_still_accepted():
    s, issues = read_series(series_files(skip=range(1, 9)))      # only images 9 to 13
    assert s.instance_numbers == [9, 10, 11, 12, 13]
    assert "MISSING_IMAGES" in {i.code for i in issues}


def test_several_frames_in_one_file_are_refused():
    def change(ds, _):
        a = ds.pixel_array
        ds.NumberOfFrames = 2
        pixels(ds, np.stack([a * 0, a]))
    assert code_of(edited(change))[0] == "MULTI_FRAME"


def test_inverted_grey_values_are_refused():
    assert code_of(edited(lambda ds, _: setattr(ds, "PhotometricInterpretation", "MONOCHROME1")))[0] == "INVERTED_GREY"


def test_an_incomplete_image_is_not_called_a_compression_problem():
    def change(ds, i):
        if i == 5:
            ds.PixelData = ds.PixelData[:1000]
    code, message = code_of(edited(change))
    assert code == "DAMAGED_IMAGE" and "Image 6" in message


def test_empty_header_fields_do_not_crash():
    def change(ds, _):
        ds.PixelSpacing = None
        ds.MagneticFieldStrength = None
    s, _ = read_series(edited(change))
    assert len(s.images) == 13 and s.meta["pixel_spacing"] == [1.0, 1.0]


def test_zip_with_a_password_is_explained():
    data = bytearray(zipped(series_files()))
    for mark, flag in ((b"PK\x01\x02", 8), (b"PK\x03\x04", 6)):   # set the "encrypted" bit of every entry
        at = data.find(mark)
        while at >= 0:
            data[at + flag] |= 1
            at = data.find(mark, at + 4)
    assert code_of([("scout.zip", bytes(data))])[0] == "ZIP_PASSWORD"


@pytest.mark.parametrize("damage", [lambda z: z[:3000] + b"\0" * 400 + z[3400:], lambda z: z[:len(z) // 2]])
def test_damaged_zip_is_explained(damage):
    assert code_of([("scout.zip", damage(zipped(series_files())))])[0] == "ZIP_DAMAGED"


def test_zip_that_unpacks_to_too_much_is_refused_before_unpacking(monkeypatch):
    monkeypatch.setattr(ingest, "MAX_UNZIPPED", 5_000_000)
    monkeypatch.setattr(zipfile.ZipFile, "read", lambda *a, **k: pytest.fail("the .zip was unpacked"))
    assert code_of([("scout.zip", zipped([("big.bin", b"\0" * 6_000_000)]))])[0] == "ZIP_TOO_LARGE"


def with_text(keyword, vr, text):
    """The phantom series with a header value written as raw text, as a broken export would."""
    def change(ds, i):
        tag, value = Tag(keyword), text.encode() + b" " * (len(text) % 2)
        ds._dict[tag] = RawDataElement(tag, vr, len(value), value, 0, False, True)
    return edited(change)


@pytest.mark.parametrize("keyword,text", [("FlipAngle", "n/a"), ("MagneticFieldStrength", "3T"),
                                          ("MagneticFieldStrength", "3\\3"), ("PixelSpacing", "1")])
def test_unreadable_protocol_values_do_not_stop_the_analysis(keyword, text):
    series, _ = read_series(with_text(keyword, "DS", text))
    assert len(series.images) == 13 and np.isfinite(series.images[0]).all()


@pytest.mark.parametrize("keyword", ["RescaleSlope", "RescaleIntercept"])
@pytest.mark.parametrize("text", ["x", "nan", "inf"])
def test_unreadable_scaling_is_refused(keyword, text):  # nan used to give an analysed series without any signal
    code, message = code_of(with_text(keyword, "DS", text))
    assert code == "DAMAGED_HEADER" and "image 1" in message


def test_unreadable_image_number_is_refused():
    assert code_of(with_text("InstanceNumber", "IS", "abc"))[0] == "NO_INSTANCE_NUMBER"


def test_the_same_picture_twice_is_reported():
    files = series_files()
    fourth = pydicom.dcmread(io.BytesIO(files[3][1])).PixelData

    def repeat(ds, i):
        if i == 4:
            ds.PixelData = fourth
    series, issues = read_series(edited(repeat))
    assert len(series.images) == 13  # reported, not removed: the reader decides
    assert [(i.code, i.severity) for i in issues] == [("REPEATED_IMAGE", "warn")]
    assert "images 4 and 5" in issues[0].message


def test_a_normal_series_has_no_repeats():
    assert read_series(series_files())[1] == []


@pytest.mark.parametrize("implicit_vr", [False, True])
def test_patient_details_inside_sequences_are_removed_too(implicit_vr):
    inner, outer, ds = pydicom.Dataset(), pydicom.Dataset(), pydicom.Dataset()
    inner.PatientName, inner.CodeMeaning = "Doe^Jane", "kept"
    outer.PatientID, outer.ConceptCodeSequence = "MRN123456", [inner]
    ds.ReferencedImageSequence, ds.FlipAngle = [outer], 50
    buf = io.BytesIO()
    ds.save_as(buf, implicit_vr=implicit_vr, little_endian=True)  # read back, as an upload is
    buf.seek(0)
    clean = str(ingest.deidentify(pydicom.dcmread(buf, force=True)))
    assert "Doe" not in clean and "MRN" not in clean
    assert "kept" in clean and "Flip Angle" in clean


@pytest.mark.parametrize("implicit", [False, True])
def test_every_person_name_is_removed_also_from_fields_the_list_does_not_name(implicit):
    ds = pydicom.dcmread(io.BytesIO(series_files()[0][1]))
    ds.ContentCreatorName = ds.ScheduledPerformingPhysicianName = "Doe^Jane"
    ds.ImageComments = ds.ReferringPhysicianAddress = "Jane Doe"
    item = pydicom.Dataset()
    item.PersonName = "Doe^Jane"
    item.PersonAddress = "Jane Doe"
    ds.add_new(Tag("ContentSequence"), "SQ", [item])
    buf = io.BytesIO()
    if implicit:
        ds.file_meta.TransferSyntaxUID = pydicom.uid.ImplicitVRLittleEndian
    ds.save_as(buf)
    clean = ingest.deidentify(pydicom.dcmread(io.BytesIO(buf.getvalue())))
    assert "Doe" not in str(clean) and "Jane" not in str(clean)
    assert clean.InstanceNumber == 1 and clean.pixel_array.any()


def test_a_zip_with_a_whole_cine_is_refused_before_any_image_is_analysed(monkeypatch):
    """The limit on the number of files does not see inside a .zip, so one upload could block the server for everyone."""
    monkeypatch.setattr(ingest, "MAX_IMAGES", 12)
    with pytest.raises(AnalysisFailed) as e:
        analyse([("cine.zip", zipped(series_files()))], segmenter=None, use_llm=False)
    assert e.value.issues[0].code == "TOO_MANY" and "13 images" in e.value.issues[0].message
    assert len(read_series([("scout.zip", zipped(series_files(n=12)))])[0].images) == 12


@pytest.mark.parametrize("skip, text", [((3,), "Image 3 is missing"), ((3, 9), "Images 3 and 9 are missing"),
                                        ((1, 3, 9), "Images 1, 3 and 9 are missing")])
def test_missing_images_are_named_in_a_proper_sentence(skip, text):
    assert read_series(series_files(skip=skip))[1][0].message == f"{text} from the series."


def test_counts_in_messages_agree_with_their_noun():
    notes = [("a.txt", b"x"), ("b.txt", b"y")]
    assert read_series(series_files() + notes[:1])[1][0].message == "1 file that is not an image was skipped."
    assert read_series(series_files() + notes)[1][0].message == "2 files that are not images were skipped."
    for n, text in ((1, "Only 1 image was found"), (4, "Only 4 images were found")):
        with pytest.raises(IngestError) as e:
            read_series(series_files(n=n))
        assert e.value.issues[0].message.startswith(text)

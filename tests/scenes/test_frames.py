import json
from pathlib import Path

import numpy as np
import pytest

from SciQLop.components.scenes import frames
from SciQLop.components.scenes.frames import FrameError, normalise_frame, rotation

DATA = Path(__file__).parent / "data"
DAY = np.datetime64("2015-10-16", "s").astype("int64")
RECORDED = [v for f in sorted(DATA.glob("gse_gsm_*.json")) for v in json.loads(f.read_text())["values"]]


def _matrices(values, source, target):
    """What speasy 1.11 gives for cdpp3dview/Transforms/<source> to <target>: (n,3,3), v_target = M @ v_source."""
    from speasy.core.data_containers import DataContainer, VariableTimeAxis
    from speasy.products.variable import SpeasyVariable
    times = np.array([np.datetime64(v["time"].rstrip("Z"), "ns") for v in values], dtype="datetime64[ns]")
    meta = {"COORDINATE_SYSTEM": source, "TARGET_SYSTEM": target, "TENSOR_ORDER": 2}
    return SpeasyVariable(axes=[VariableTimeAxis(values=times)],
                          values=DataContainer(np.array([v["matrix"] for v in values], dtype=float).reshape(-1, 3, 3),
                                               meta=meta, name="matrix"))


def _serve(monkeypatch, answer):
    """speasy.get_data answering with *answer(product, start, stop, kwargs)*; returns the requests."""
    import speasy
    requests = []

    def get_data(product, start, stop, **kwargs):
        requests.append((product, np.datetime64(start, "s"), np.datetime64(stop, "s"), kwargs))
        return answer(product, start, stop, kwargs)

    monkeypatch.setattr(speasy, "get_data", get_data)
    return requests


@pytest.fixture
def recorded_3dview(monkeypatch):
    """3DView GSE→GSM matrices recorded for 2015-10-16 and 17, served through speasy for any span."""
    def answer(product, start, stop, kwargs):
        start, stop = (str(np.datetime64(t, "s")) for t in (start, stop))
        kept = [v for v in RECORDED if start <= v["time"].rstrip("Z") < stop]
        return _matrices(kept, product.rsplit("/", 1)[1], kwargs["coordinate_frame"])
    return _serve(monkeypatch, answer)


def test_unknown_equal_frames_are_refused(recorded_3dview):
    with pytest.raises(FrameError, match="FOO"):
        rotation("FOO", "FOO", np.array([0.0]))


def test_no_matrices_raise_a_frame_error_naming_both_frames(monkeypatch):
    _serve(monkeypatch, lambda *_: None)
    with pytest.raises(FrameError, match="GSE.*GSM"):
        rotation("GSE", "GSM", np.array([float(DAY)]))


def test_empty_times_give_no_rotations_and_no_fetch(recorded_3dview):
    assert len(rotation("GSE", "GSM", np.array([]))) == 0 and recorded_3dview == []


def test_scalar_time_is_accepted(recorded_3dview):
    assert len(rotation("GSE", "GSM", float(DAY))) == 1


def test_equal_frames_are_identity_without_network(recorded_3dview):
    r = rotation("GSM", "GSM", np.array([0.0, 1.0]))
    assert np.allclose(r.as_matrix(), np.eye(3)) and recorded_3dview == []


def test_gse_to_gsm_rotates_about_x(recorded_3dview):
    r = rotation("GSE", "GSM", DAY + np.array([0.0, 3600.0]))
    assert np.allclose(r.apply([1.0, 0.0, 0.0]), [1.0, 0.0, 0.0], atol=1e-5)
    tilt = np.degrees(np.arctan2(r.as_matrix()[:, 1, 2], r.as_matrix()[:, 1, 1]))
    assert np.allclose(tilt, [12.65, 13.81], atol=0.05)  # matrices recorded 2026-10-13


def test_interpolated_rotations_stay_orthonormal(recorded_3dview):
    m = rotation("GSE", "GSM", DAY + np.linspace(0, 86000, 997)).as_matrix()
    assert np.allclose(m @ m.transpose(0, 2, 1), np.eye(3), atol=1e-9)


def test_speasy_is_asked_for_the_transforms_of_the_source_frame_into_the_target_frame(recorded_3dview):
    rotation("GSE", "GSM", DAY + np.array([0.0, 3600.0]))
    [(product, _, _, kwargs)] = recorded_3dview
    assert product == "cdpp3dview/Transforms/GSE"
    assert kwargs["coordinate_frame"] == "GSM" and kwargs["sampling"] == "600"


@pytest.mark.parametrize("offsets", [[0.0], [100.0], [0.0, 86000.0], [599.0, 601.0]])
def test_the_request_brackets_every_time_with_a_matrix_on_each_side(recorded_3dview, offsets):
    """speasy leaves the stop out: one sample more is asked, so the last time has a matrix after it."""
    times = DAY + np.array(offsets)
    rotation("GSE", "GSM", times)
    [(_, start, stop, _)] = recorded_3dview
    start, stop = start.astype("int64"), stop.astype("int64")
    assert start <= times.min() and stop - 600 > times.max()


def test_frames_centred_on_different_bodies_are_refused():
    with pytest.raises(FrameError, match="MSO.*Mars.*MEME.*Mercury"):
        rotation("MSO", "MEME", np.array([0.0]))


def _down(*_):
    raise OSError("connection refused")


def test_unreachable_3dview_raises_frame_error(monkeypatch):
    _serve(monkeypatch, _down)
    with pytest.raises(FrameError, match="GSE.*GSM.*connection refused"):
        rotation("GSE", "GSM", np.array([float(DAY)]))


@pytest.mark.parametrize("raw, frame", [("GSE>Geocentric Solar Ecliptic", "GSE"), (" gsm ", "GSM"), ("MESO", "MESO")])
def test_frame_names_from_metadata_are_normalised(raw, frame):
    assert normalise_frame(raw) == frame


def test_unknown_frame_is_refused():
    with pytest.raises(FrameError, match="RTN"):
        normalise_frame("RTN")
    with pytest.raises(FrameError, match="RTN"):
        rotation("RTN", "GSM", np.array([0.0]))


def test_transform_matrices_serve_cross_centre_pairs_that_rotation_refuses(recorded_3dview):
    matrices = frames.transform_matrices("GSE", "HEEQ", float(DAY), float(DAY + 3600), 600)
    assert matrices.values.shape == (len(matrices), 3, 3) and len(matrices) == 6
    assert matrices.meta["COORDINATE_SYSTEM"] == "GSE" and matrices.meta["TARGET_SYSTEM"] == "HEEQ"
    assert recorded_3dview[0][3]["sampling"] == "600"
    with pytest.raises(FrameError, match="GSE.*Earth.*HEEQ.*Sun"):
        rotation("GSE", "HEEQ", np.array([float(DAY)]))


def test_transform_matrices_errors_name_both_frames(monkeypatch):
    _serve(monkeypatch, _down)
    with pytest.raises(FrameError, match="GSE.*HEEQ.*connection refused"):
        frames.transform_matrices("GSE", "HEEQ", 0.0, 1.0, 600)

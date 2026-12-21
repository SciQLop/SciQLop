"""Frame conversions through 3DView rotation matrices, read with speasy.

The one place SciQLop gets rotation matrices: scenes and the agent's transform tool both come here.
https://3dview.irap.omp.eu/pages/restServices.html
"""
import functools
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

TRANSFORMS = "cdpp3dview/Transforms/"
_SAMPLING_S = 600
_FRAMES_FILE = Path(__file__).parent / "resources" / "threedview_frames.json"


class FrameError(ValueError):
    pass


@functools.cache
def frame_centres() -> dict[str, str]:
    """Frame name → body it is centred on, from a bundled snapshot of 3DView's get_frames."""
    frames = json.loads(_FRAMES_FILE.read_text())["frames"]
    return {f["name"]: f["center"] for f in frames}


def normalise_frame(name: str) -> str:
    frame = name.split(">", 1)[0].strip().upper()
    if frame not in frame_centres():
        raise FrameError(f"3DView does not know the frame {name!r}")
    return frame


def _check_same_centre(from_frame: str, to_frame: str) -> None:
    # Rotation-only matrices across centres are valid for directions (a B vector GSE→HEEQ), not for positions.
    centres = frame_centres()
    unknown = [f for f in (from_frame, to_frame) if f not in centres]
    if unknown:
        raise FrameError(f"3DView does not know the frame {unknown[0]!r}")
    if centres[from_frame] != centres[to_frame]:
        raise FrameError(f"{from_frame} is centred on {centres[from_frame]} and {to_frame} on "
                         f"{centres[to_frame]}: 3DView matrices are rotations only")


def _datetime64(epoch_s: float) -> np.datetime64:
    return np.datetime64(round(epoch_s * 1e9), "ns")


def transform_matrices(from_frame: str, to_frame: str, start: float, stop: float, sampling: float):
    """3DView rotation matrices over [start, stop[ epoch seconds, as speasy gives them: values (n,3,3)
    with v_to = M @ v_from, and both frames in the meta (COORDINATE_SYSTEM, TARGET_SYSTEM)."""
    import speasy
    try:
        matrices = speasy.get_data(f"{TRANSFORMS}{from_frame}", _datetime64(start), _datetime64(stop),
                                   coordinate_frame=to_frame, sampling=str(int(sampling)))
    except Exception as e:
        raise FrameError(f"could not get {from_frame} → {to_frame} matrices from 3DView: {e}") from e
    if matrices is None or len(matrices) == 0:
        raise FrameError(f"3DView gave no {from_frame} → {to_frame} matrices for this time range")
    return matrices


def _rotations(from_frame: str, to_frame: str, times: np.ndarray) -> tuple[np.ndarray, Rotation]:
    """Matrices on the 3DView grid around *times*: one sample before the first and one after the last,
    so every time can be interpolated (speasy leaves the stop out, hence one more step)."""
    first = np.floor(times.min() / _SAMPLING_S) * _SAMPLING_S
    last = (np.floor(times.max() / _SAMPLING_S) + 2) * _SAMPLING_S
    matrices = transform_matrices(from_frame, to_frame, first, last, _SAMPLING_S)
    stamps, first = np.unique(matrices.time.astype("datetime64[ns]").astype("int64") / 1e9, return_index=True)
    return stamps, Rotation.from_matrix(np.asarray(matrices.values, dtype=float).reshape(-1, 3, 3)[first])


def rotation(from_frame: str, to_frame: str, times: np.ndarray) -> Rotation:
    """Rotations taking vectors from *from_frame* to *to_frame* at *times* (epoch seconds)."""
    times = np.atleast_1d(np.asarray(times, dtype=float))
    _check_same_centre(from_frame, to_frame)
    if from_frame == to_frame or len(times) == 0:
        return Rotation.identity(len(times))
    stamps, rots = _rotations(from_frame, to_frame, times)
    if len(stamps) == 1:
        return Rotation.concatenate([rots] * len(times))
    return Slerp(stamps, rots)(np.clip(times, stamps[0], stamps[-1]))

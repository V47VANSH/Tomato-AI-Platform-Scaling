"""Opens the file of a model, for both of them in the same way."""

from pathlib import Path

import onnxruntime  # type: ignore[import-untyped]


def open_model(file: Path, threads: int) -> onnxruntime.InferenceSession:
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    # Otherwise its threads keep a core busy while they wait for each other. In a container that may use only one core,
    # Linux then stops all of them until the next tenth of a second, and one question took three times as long.
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return onnxruntime.InferenceSession(file, options, providers=["CPUExecutionProvider"])

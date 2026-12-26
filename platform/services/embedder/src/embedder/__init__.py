"""Our own small language models. No text leaves the house for them."""

import os

# onnxruntime reports to its makers when it starts, unless this is set before it is imported. Its own function for that,
# disable_telemetry_events(), does not stop these reports in version 1.32: we have counted them.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"

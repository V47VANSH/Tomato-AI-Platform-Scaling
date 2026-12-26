# docker build -f platform/services/embedder/Dockerfile platform
# Like ../../Dockerfile, and with the files of the two models. They come from fixed versions, and Docker stops if a single letter differs.

FROM python:3.13.18-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.7.3 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable --package embedder

FROM python:3.13.18-slim-bookworm
# First, so that the folder can be opened: --chmod below would also count for a folder that Docker makes itself.
WORKDIR /model
ADD --checksum=sha256:f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193 --chmod=444 \
    https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/onnx/model_quantized.onnx /model/
ADD --checksum=sha256:0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39 --chmod=444 \
    https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/tokenizer.json /model/
WORKDIR /judge
ADD --checksum=sha256:03c2221313dc0c3eac9cec1f746d1319d33f2c2901fcce1c0f08f4daac9b6dae --chmod=444 \
    https://huggingface.co/cross-encoder/nli-deberta-v3-small/resolve/fa2804872c3b4bd748f38c0185cc85775361e735/onnx/model_quint8_avx2.onnx /judge/
ADD --checksum=sha256:5124ef2ead1a10a717703bc436de7f353da76d6340e4587719b42b1693707964 --chmod=444 \
    https://huggingface.co/cross-encoder/nli-deberta-v3-small/resolve/fa2804872c3b4bd748f38c0185cc85775361e735/tokenizer.json /judge/
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
# onnxruntime would report to its makers. The program switches that off too, for whoever starts it in another way.
ENV PATH=/app/.venv/bin:$PATH ORT_DISABLE_TELEMETRY=1
USER 10001:10001
CMD ["python", "-m", "embedder"]

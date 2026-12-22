# One recipe for every Python service here:  docker build --build-arg SERVICE=control-plane platform

# Stage 1 installs the service and exactly the libraries in uv.lock into one folder, /app/.venv.
FROM python:3.13.18-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.7.3 /uv /usr/local/bin/uv
ARG SERVICE
WORKDIR /app
# Use the Python of this image, prepare the code for a quick start, and copy files out of the cache.
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY . .
# --locked: stop if uv.lock does not fit. --no-editable: copy our code in, so the source folder is not needed later.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable --package ${SERVICE}

# Stage 2 is what runs: the same Python, without uv and without the source folder.
FROM python:3.13.18-slim-bookworm
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH
# Not root. If somebody breaks into the service, they are a user without rights.
USER 10001:10001

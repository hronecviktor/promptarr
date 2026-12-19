FROM python:3.14-slim-trixie

COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_DEV=1

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-install-project
COPY src ./src
RUN uv sync --locked

RUN useradd --system --uid 1000 promptarr
USER promptarr

ENV PATH="/app/.venv/bin:$PATH" PROMPTARR_TRANSPORT=http PROMPTARR_HOST=0.0.0.0 PROMPTARR_PORT=8000
EXPOSE 8000
ENTRYPOINT ["promptarr"]

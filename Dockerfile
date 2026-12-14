FROM python:3.12-slim AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /build
COPY pyproject.toml README.md ./
COPY backend ./backend
RUN python -m pip install --prefix=/install .

FROM python:3.12-slim AS runtime
# Apply Debian fixes released since the base image was published.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend
WORKDIR /app
COPY --from=build /install /usr/local
COPY backend ./backend
RUN addgroup --system --gid 10001 seccrm \
    && adduser --system --uid 10001 --ingroup seccrm --no-create-home seccrm \
    && mkdir -p /data \
    && chown seccrm:seccrm /data
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "seccrm.main:app", "--host", "0.0.0.0", "--port", "8000"]

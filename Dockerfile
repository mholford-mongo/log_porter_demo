# h/t https://medium.com/@albertazzir/blazing-fast-python-docker-builds-with-poetry-a78a66f5aed0

FROM python:3.11-buster as builder
RUN pip install poetry==1.8.1
ENV POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_IN_PROJECT=1 \
    POETRY_VIRTUALENVS_CREATE=1 \
    POETRY_CACHE_DIR=/tmp/poetry_cache
WORKDIR /app
COPY pyproject.toml poetry.lock ./
RUN touch README.md
RUN poetry install --no-root

FROM python:3.11-slim-buster as runtime
ENV VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY --from=builder ${VIRTUAL_ENV} ${VIRTUAL_ENV}

COPY log_porter ./log_porter

EXPOSE 5432:5432

# Have to run these things b/c dockerignore not working
RUN rm -rf /app/log_porter/.dl

RUN rm -rf /app/log_porter/.tracking

RUN rm /app/log_porter/lp.log

ENV PYTHONPATH=..

ENV TZ="America/Los_Angeles"

WORKDIR /app/log_porter

ENTRYPOINT [ "python", "../log_porter/scheduler.py" ]
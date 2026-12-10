FROM python:3.12.13-alpine@sha256:6d43704baacd1bfbe7c295d7f13079d5d8104ed33568873133f8fc69980419df

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt ./
RUN apk upgrade --no-cache \
    && python -m pip install --no-cache-dir --require-hashes -r requirements.txt
COPY app.py alembic.ini ./
COPY pycin ./pycin
COPY pycinwa ./pycinwa
COPY migrations ./migrations
COPY templates ./templates
COPY static ./static
ARG APP_VERSION=development
ENV APP_VERSION=${APP_VERSION}
LABEL org.opencontainers.image.revision=${APP_VERSION}
USER 10001:10001
EXPOSE 8000
CMD ["gunicorn", "--bind=0.0.0.0:8000", "--workers=2", "--threads=2", "--timeout=120", "--access-logfile=-", "--error-logfile=-", "--worker-tmp-dir=/tmp", "app:create_app()"]

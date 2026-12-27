FROM python:3.12.12-slim-bookworm@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c

ENV PYTHONUNBUFFERED=1 \
    PORT=8080
WORKDIR /app
COPY mock_ai.py ./
USER 10001:10001
EXPOSE 8080
CMD ["python", "mock_ai.py"]

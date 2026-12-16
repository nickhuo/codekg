FROM python:3.13-slim-bookworm
ARG CLAUDE_CODE_VERSION
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates procps && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- ${CLAUDE_CODE_VERSION}
ENV PATH="/root/.local/bin:${PATH}"
WORKDIR /workspace
COPY repos/ /workspace/

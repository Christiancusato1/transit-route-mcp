FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml README.md ./
COPY src ./src
COPY data ./data
RUN pip install --no-cache-dir . && useradd --create-home app
USER app
ENV TRANSIT_DATA_DIR=/app/data
# stdio by default (for Claude Desktop / Claude Code). Set MCP_TRANSPORT=streamable-http to serve over HTTP.
ENTRYPOINT ["transit-route-mcp"]

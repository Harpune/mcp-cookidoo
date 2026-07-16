FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py cookidoo_service.py schemas.py config.py ./

RUN useradd --create-home appuser
USER appuser

ENV MCP_TRANSPORT=http
EXPOSE 8000

CMD ["python", "server.py"]

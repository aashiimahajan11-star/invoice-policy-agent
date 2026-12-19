FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8501

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py ./
COPY sample_invoices ./sample_invoices
COPY policies ./policies

# Run as a non-root user.
RUN useradd --create-home appuser
USER appuser

EXPOSE 8501

# OPENAI_API_KEY must be passed in at run time; it is never baked into the image.
# PORT lets platforms such as Google Cloud Run choose the port.
CMD ["sh", "-c", "streamlit run app.py --server.port=${PORT} --server.address=0.0.0.0 --server.headless=true"]

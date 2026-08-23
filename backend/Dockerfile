FROM python:3.10-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY backend/ backend/

# Run the application on the provided PORT or default to 8000
CMD uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}

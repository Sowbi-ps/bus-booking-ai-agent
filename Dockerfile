# The recipe for packing the app into a box that runs the same anywhere.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

# Packages first: this layer is reused when only our code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY *.py *.sql ./
COPY policies ./policies
COPY deploy/start.sh ./start.sh

# Don't run as the all-powerful root user.
RUN useradd --create-home app
USER app

EXPOSE 8501
CMD ["bash", "start.sh"]

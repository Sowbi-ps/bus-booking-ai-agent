#!/usr/bin/env bash
# Starts everything inside the box. Only the chat page can be reached from outside.
set -euo pipefail

# Refuse to start online without these.
: "${DATABASE_URL:?is missing}"
: "${OPENAI_API_KEY:?is missing}"
: "${APP_PASSWORD:?is missing}"
: "${DAILY_MESSAGE_LIMIT:?is missing}"

python setup_database.py

# 127.0.0.1 means the booking API answers only to programs inside this box.
python -m uvicorn main:app --host 127.0.0.1 --port 8000 &
python -m streamlit run chat.py --server.address 0.0.0.0 --server.port 8501 \
    --server.headless true --browser.gatherUsageStats false &

# If either one stops, stop the box, so that Azure starts a fresh one.
wait -n
exit 1

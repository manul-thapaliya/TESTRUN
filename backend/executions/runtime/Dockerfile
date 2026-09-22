FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Browser + virtual display runtime
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        chromium \
        xvfb \
        xauth \
        ca-certificates \
        fonts-liberation \
        fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

# Selenium
RUN pip install --no-cache-dir selenium

WORKDIR /testrun

COPY runner/runner.py /testrun/runner.py
COPY entrypoint.sh /testrun/entrypoint.sh

RUN chmod +x /testrun/entrypoint.sh

ENTRYPOINT ["/testrun/entrypoint.sh"]
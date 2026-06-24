#!/usr/bin/env bash
# Start multiple Scrapy workers locally (Linux/macOS). Uses Redis URL and language.
LANG=${1:-ace_Arab}
WORKERS=${2:-2}
REDIS_URL=${REDIS_URL:-redis://127.0.0.1:6379}

echo "Starting $WORKERS scrapy workers for lang=$LANG with REDIS_URL=$REDIS_URL"
for i in $(seq 1 $WORKERS); do
  echo "Starting worker $i"
  (REDIS_URL=$REDIS_URL scrapy crawl multilang -a lang=$LANG &)
done

echo "Workers started. Use 'ps' to inspect processes or run under tmux/screen for persistence."

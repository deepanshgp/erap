#!/usr/bin/env bash
# Render build script — runs during every deploy
set -o errexit  # exit on error

pip install --upgrade pip
pip install -r requirements.txt

# Run database migrations
flask db upgrade

# Seed demo data (idempotent — skips if data already exists)
flask seed-db

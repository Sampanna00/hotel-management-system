#!/usr/bin/env bash
# Run by the host on every deploy, before the site starts.
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input

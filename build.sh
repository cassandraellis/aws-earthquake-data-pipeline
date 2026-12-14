#!/bin/sh
set -eu
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
mkdir -p .bundle
.venv/bin/python -m pip install --target .bundle pg8000==1.31.8
curl -fsS https://truststore.pki.rds.amazonaws.com/us-east-2/us-east-2-bundle.pem -o .bundle/ca.pem
.venv/bin/python -m unittest -v

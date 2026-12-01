#!/usr/bin/env bash
# Deploy the hosted copy: Cloud Run (the site, the API and the stores in one container) behind Firebase Hosting.
# Google Cloud project provenome-2026, region europe-west1. Every command names the project, so the
# active gcloud configuration does not matter. Scales to zero: no requests, no cost.
set -euo pipefail
cd "$(dirname "$0")/.."
P=provenome-2026
R=europe-west1

# Once: the services Cloud Run and Cloud Build need (Vertex AI, for Ask, is already on).
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  firebasehosting.googleapis.com --project="$P"

# Build from source with the Dockerfile, then serve it. One instance at most keeps the Ask cap exact and the bill small.
gcloud run deploy provenome --source . --project="$P" --region="$R" \
  --allow-unauthenticated --min-instances=0 --max-instances=1 --memory=2Gi --cpu=1 --timeout=600 \
  --set-env-vars=PROVENOME_GCP_PROJECT=$P,PROVENOME_GCP_REGION=global,PROVENOME_PROVIDER=gemini,PROVENOME_GEMINI_MODEL=gemini-4-neon,PROVENOME_ASK_DAILY=40

# The friendlier address, https://provenome-2026.web.app, rewrites every path to the Cloud Run service.
firebase projects:list 2>/dev/null | grep -q "$P" || firebase projects:addfirebase "$P"
firebase deploy --only hosting --project "$P"

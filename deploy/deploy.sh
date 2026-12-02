#!/usr/bin/env bash
# Deploy the hosted copy: Cloud Run (the site, the API and the stores in one container) behind Firebase Hosting at
# https://provenome.web.app. Google Cloud project provenome-2026, region europe-west1. Every command
# names the project, so the active gcloud configuration does not matter. Scales to zero: no requests, no cost.
# First deployed 1 Dec 2026 at Faith's yes.
set -euo pipefail
cd "$(dirname "$0")/.."
P=provenome-2026
N=946834252213   # the project's number, which Google puts in the default service accounts' names
R=europe-west1
RUN_SA="provenome-run@$P.iam.gserviceaccount.com"

# Once: the services, the build account's role (new projects give it none), and the site's own account, which can
# only call Vertex AI (Gemini, for Ask).
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  firebase.googleapis.com firebasehosting.googleapis.com --project="$P"
gcloud projects add-iam-policy-binding "$P" --member="serviceAccount:$N-compute@developer.gserviceaccount.com" \
  --role=roles/cloudbuild.builds.builder --condition=None --quiet > /dev/null
gcloud iam service-accounts describe "$RUN_SA" --project="$P" > /dev/null 2>&1 || {
  gcloud iam service-accounts create provenome-run --display-name="Provenome on Cloud Run (calls Gemini for Ask)" --project="$P"
  sleep 20
}
gcloud projects add-iam-policy-binding "$P" --member="serviceAccount:$RUN_SA" --role=roles/aiplatform.user \
  --condition=None --quiet > /dev/null
# It also reads Google's meter (Cloud Monitoring) before each answer, to stop Ask at a euro figure a day (2 Dec 2026).
gcloud projects add-iam-policy-binding "$P" --member="serviceAccount:$RUN_SA" --role=roles/monitoring.viewer \
  --condition=None --quiet > /dev/null

# Build from source with the Dockerfile, then serve it. One instance at most keeps the Ask cap exact and the bill
# small. Long work (Ask, Add a paper) runs in the background and the pages follow it with 25-second long polls, which
# keep the CPU on (Cloud Run gives it only while a request is open) and stay inside Firebase Hosting's 60-second limit.
gcloud run deploy provenome --source . --project="$P" --region="$R" --service-account="$RUN_SA" \
  --allow-unauthenticated --min-instances=0 --max-instances=1 --memory=2Gi --cpu=1 --timeout=600 --cpu-boost \
  --set-env-vars=PROVENOME_GCP_PROJECT=$P,PROVENOME_GCP_REGION=global,PROVENOME_PROVIDER=gemini,PROVENOME_GEMINI_MODEL=gemini-4-neon,PROVENOME_ASK_DAILY=40,PROVENOME_ASK_DAILY_EUR=2,PROVENOME_MAX_EUR_PER_ANSWER=0.5 \
  --quiet

# The address people use, https://provenome.web.app: a Firebase Hosting site (firebase.json "site") whose every path
# is rewritten to the Cloud Run service. Cloud Run's own address, https://provenome-946834252213.europe-west1.run.app,
# serves the same thing.
firebase projects:list 2>/dev/null | grep -q "$P" || firebase projects:addfirebase "$P"
firebase hosting:sites:list --project "$P" 2>/dev/null | grep -q "provenome.web.app" || firebase hosting:sites:create provenome --project "$P"
firebase deploy --only hosting --project "$P"

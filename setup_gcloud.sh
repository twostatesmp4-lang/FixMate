#!/usr/bin/env bash
# Run on your own machine with gcloud installed. Edit the first three lines.
set -e
PROJECT_ID="fixmate-meja-001"        # must be globally unique
BILLING_ACCOUNT="XXXXXX-XXXXXX-XXXXXX"  # gcloud billing accounts list  (or use the hackathon credit project)
REGION="asia-south1"                 # Mumbai

gcloud auth login
gcloud projects create "$PROJECT_ID"
gcloud config set project "$PROJECT_ID"
gcloud billing projects link "$PROJECT_ID" --billing-account="$BILLING_ACCOUNT"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  firestore.googleapis.com aiplatform.googleapis.com storage.googleapis.com generativelanguage.googleapis.com
gcloud firestore databases create --location="$REGION" --type=firestore-native
echo "Done. Next: add Mehak with  gcloud projects add-iam-policy-binding $PROJECT_ID --member=user:EMAIL --role=roles/editor"

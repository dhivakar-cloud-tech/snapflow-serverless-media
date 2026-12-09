# GitHub Actions OIDC Setup Guide (Zero Static AWS Access Keys)

Follow these 3 quick steps once in your AWS account so GitHub Actions can deploy SnapFlow securely using short-lived OIDC tokens:

## Step 1: Add GitHub as an OIDC Identity Provider in AWS IAM
1. Open **AWS IAM Console → Identity providers → Add provider**.
2. Choose **OpenID Connect**:
   - **Provider URL:** `https://token.actions.githubusercontent.com`
   - **Audience:** `sts.amazonaws.com`
3. Click **Add provider** *(skip if you already created it for another repo)*.

## Step 2: Create the IAM Role for SnapFlow GitHub Actions
1. Go to **IAM → Roles → Create role → Web identity**.
2. Select Identity provider: `token.actions.githubusercontent.com` and Audience: `sts.amazonaws.com`.
3. Under **GitHub organization**, enter your GitHub username; under **GitHub repository**, enter your SnapFlow repo name (e.g. `aws-snapflow`); under **GitHub branch**, enter `main`.
4. Attach the permissions needed for Terraform (`PowerUserAccess` + `IAMFullAccess` for learning/dev, or a scoped SnapFlow deploy policy).
5. Name the role `snapflow-github-oidc-role` and copy its **Role ARN** (e.g., `arn:aws:iam::123456789012:role/snapflow-github-oidc-role`).

## Step 3: Add `AWS_ROLE_ARN` Secret in GitHub
1. Open your SnapFlow GitHub repository → **Settings → Secrets and variables → Actions → New repository secret**.
2. **Name:** `AWS_ROLE_ARN`
3. **Secret:** paste the Role ARN from Step 2 and save.

Now every push to `main` (or manual run under the **Actions** tab) will automatically build the Linux Pillow Lambda ZIP, bootstrap an S3 remote Terraform state bucket (`snapflow-tfstate-<account-id>-ap-southeast-2`), deploy Terraform in `ap-southeast-2`, sync the frontend with live AWS config, seed the 6 default showcase images, and print your live CloudFront HTTPS URL!

> **Note on Terraform State in CI/CD:** `terraform/versions.tf` uses `backend "s3" {}` and both `deploy.yml` and `destroy.yml` automatically configure the remote S3 state bucket `snapflow-tfstate-<account-id>-ap-southeast-2` so infrastructure state persists across GitHub Actions runs.

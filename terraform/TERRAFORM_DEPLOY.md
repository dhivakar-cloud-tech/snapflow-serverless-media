# SnapFlow — Cost-Safe Terraform Deployment Guide (`ap-southeast-2`)

## 1. Extract into `project-2`
Extract `snapflow-terraform.zip` directly into your `project-2` folder so you have:
- `terraform/` (`versions.tf`, `variables.tf`, `storage.tf`, `auth.tf`, `messaging.tf`, `compute.tf`, `api_gateway.tf`, `cdn.tf`, `outputs.tf`)
- `scripts/build_worker_lambda.ps1`

## 2. Build the Linux-Compatible Worker Lambda (No Docker Needed)
From `project-2` in VS Code PowerShell:
```powershell
.\scripts\build_worker_lambda.ps1
```

## 3. Deploy to AWS (`ap-southeast-2`)
Make sure `aws sts get-caller-identity` succeeds, then run:
```powershell
cd terraform
terraform init -backend-config="bucket=snapflow-tfstate-<your-account-id>-ap-southeast-2" -backend-config="key=snapflow/v3/terraform.tfstate" -backend-config="region=ap-southeast-2"
terraform plan
terraform apply
```

## 4. Upload Frontend to Private S3 Bucket
```powershell
aws s3 sync ..\frontend s3://<frontend_bucket_name> --delete
```
*(Replace `<frontend_bucket_name>` with the `frontend_bucket_name` printed by `terraform apply`.)*

## 5. Tear Down Cleanly (Zero Leftover Costs)
All 3 S3 buckets have `force_destroy = true`, CloudWatch logs retain for 1 day, and DynamoDB is `PAY_PER_REQUEST`:
```powershell
terraform destroy
```

# SecureOps — Operations Runbook

**Version:** 1.0  
**Owner:** DevOps / Platform Engineering  
**Last Updated:** May 2026

---

## Table of Contents
1. [Day-0: Prerequisites & Environment Setup](#1-day-0-prerequisites--environment-setup)
2. [Day-1: First Deployment](#2-day-1-first-deployment)
3. [Day-2: Routine Operations](#3-day-2-routine-operations)
4. [Scaling & Capacity](#4-scaling--capacity)
5. [EKS Version Upgrades](#5-eks-version-upgrades)
6. [Secret Rotation](#6-secret-rotation)
7. [Incident Response](#7-incident-response)
8. [Troubleshooting Guide](#8-troubleshooting-guide)
9. [Disaster Recovery Procedures](#9-disaster-recovery-procedures)
10. [Cost Management](#10-cost-management)
11. [Decommission / Teardown](#11-decommission--teardown)

---

## 1. Day-0: Prerequisites & Environment Setup

### 1.1 Required Tools (WSL Ubuntu 22.04)

```bash
# Run once — installs all tools
chmod +x scripts/setup-wsl.sh && ./scripts/setup-wsl.sh
```

Installs: Java 17, Maven 3.9, AWS CLI v2, Terraform ≥ 1.7, kubectl, Helm 3, jq

### 1.2 AWS Credentials

```bash
# Option A: Environment variables (session-only)
export AWS_ACCESS_KEY_ID=AKIAxxxxxxxxxxxxxxxx
export AWS_SECRET_ACCESS_KEY=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
export AWS_DEFAULT_REGION=us-east-1

# Option B: AWS profile (persists across sessions — recommended)
aws configure --profile secureops
# Enter: key, secret, us-east-1, json

export AWS_PROFILE=secureops
```

### 1.3 Verify Access

```bash
aws sts get-caller-identity
# Expected: {"Account": "548039716453", "UserId": "...", "Arn": "..."}
```

### 1.4 GitHub CLI Setup

```bash
sudo apt-get install -y gh
gh auth login
# Choose: GitHub.com → HTTPS → authenticate via browser
```

---

## 2. Day-1: First Deployment

### 2.1 Bootstrap Terraform State

```bash
cd /mnt/c/Users/dilip/java-secure-pipeline/terraform/environments/aws
terraform init
terraform plan -var="region=us-east-1" -out=tfplan
# Review plan output
terraform apply tfplan
```

**Expected duration:** ~15-20 minutes (EKS provisioning dominates)

**Expected resources created:** ~35 (VPC, subnets, IGW, NAT, EKS, RDS, ECR ×3, S3, IAM roles ×5, Secrets Manager)

### 2.2 Configure kubectl

```bash
aws eks update-kubeconfig \
  --region us-east-1 \
  --name secureops-eks

kubectl cluster-info
kubectl get nodes
# Expected: 2 nodes in Ready state
```

### 2.3 Build & Push Docker Images

```bash
# Login to ECR
aws ecr get-login-password --region us-east-1 | \
  docker login --username AWS --password-stdin \
  548039716453.dkr.ecr.us-east-1.amazonaws.com

# Build Java app
mvn --batch-mode package -DskipTests -q
docker build -t 548039716453.dkr.ecr.us-east-1.amazonaws.com/java-secure-pipeline:latest .
docker push 548039716453.dkr.ecr.us-east-1.amazonaws.com/java-secure-pipeline:latest

# Build API
docker build -t 548039716453.dkr.ecr.us-east-1.amazonaws.com/secureops-api:latest secureops-api/
docker push 548039716453.dkr.ecr.us-east-1.amazonaws.com/secureops-api:latest

# Build Dashboard
docker build -t 548039716453.dkr.ecr.us-east-1.amazonaws.com/secureops-dashboard:latest -f nginx/Dockerfile nginx/
docker push 548039716453.dkr.ecr.us-east-1.amazonaws.com/secureops-dashboard:latest
```

### 2.4 Deploy to Kubernetes

```bash
# Namespace + secrets
kubectl apply -f k8s/namespace.yaml

APP_SECRETS=$(aws secretsmanager get-secret-value \
  --secret-id "/secureops/app-secrets" \
  --region us-east-1 \
  --query SecretString --output text)

DB_HOST=$(echo "$APP_SECRETS" | python3 -c "import sys,json;d=json.loads(sys.stdin.read());print(d['db_host'])")
DB_PORT=$(echo "$APP_SECRETS" | python3 -c "import sys,json;d=json.loads(sys.stdin.read());print(d['db_port'])")
DB_NAME=$(echo "$APP_SECRETS" | python3 -c "import sys,json;d=json.loads(sys.stdin.read());print(d['db_name'])")
DB_PASS=$(echo "$APP_SECRETS" | python3 -c "import sys,json;d=json.loads(sys.stdin.read());print(d['db_password'])")
API_KEY=$(echo "$APP_SECRETS" | python3 -c "import sys,json;d=json.loads(sys.stdin.read());print(d['api_secret_key'])")

kubectl create secret generic secureops-secrets \
  --namespace secureops \
  --from-literal=database_url="postgresql://secureops:${DB_PASS}@${DB_HOST}:${DB_PORT}/${DB_NAME}" \
  --from-literal=api_secret_key="${API_KEY}" \
  --dry-run=client -o yaml | kubectl apply -f -

# Deploy applications
kubectl apply -f k8s/
```

### 2.5 Install AWS Load Balancer Controller

```bash
helm repo add eks https://aws.github.io/eks-charts && helm repo update

VPC_ID=$(aws eks describe-cluster --name secureops-eks \
  --region us-east-1 \
  --query 'cluster.resourcesVpcConfig.vpcId' --output text)

helm upgrade --install aws-load-balancer-controller \
  eks/aws-load-balancer-controller \
  --namespace kube-system \
  --set clusterName=secureops-eks \
  --set serviceAccount.create=true \
  --set region=us-east-1 \
  --set vpcId="${VPC_ID}" \
  --wait --timeout=5m
```

### 2.6 Verify Deployment

```bash
# Check pods
kubectl get pods -n secureops
# Expected: 6 pods Running (2 × each service)

# Wait for ALB
kubectl get ingress -n secureops --watch
# Wait until ADDRESS column shows an ALB hostname

ALB=$(kubectl get ingress secureops-ingress -n secureops \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')

# Smoke tests
curl -sf http://${ALB}/healthz          # Dashboard
curl -sf http://${ALB}/health           # API
curl -sf http://${ALB}/app/actuator/health  # Java app
```

### 2.7 Run Security Scans

```bash
SECUREOPS_API_URL=http://${ALB} ./scripts/run-local-scan.sh
```

### 2.8 Collect Deployment Proof

```bash
./scripts/generate-proof.sh
# Output: docs/proof/<timestamp>/
```

---

## 3. Day-2: Routine Operations

### 3.1 Check Cluster Health

```bash
# Node status
kubectl get nodes -o wide

# Pod status across all namespaces
kubectl get pods --all-namespaces

# Resource usage
kubectl top nodes
kubectl top pods -n secureops
```

### 3.2 Check Application Logs

```bash
# API logs (last 100 lines)
kubectl logs -n secureops -l app=secureops-api --tail=100

# Java app logs
kubectl logs -n secureops -l app=java-app --tail=100

# Follow live logs
kubectl logs -n secureops -l app=secureops-api -f
```

### 3.3 Roll Out New Application Version

```bash
# 1. Build and push new image
mvn package -DskipTests
docker build -t 548039716453.dkr.ecr.us-east-1.amazonaws.com/java-secure-pipeline:v1.2 .
docker push 548039716453.dkr.ecr.us-east-1.amazonaws.com/java-secure-pipeline:v1.2

# 2. Update deployment
kubectl set image deployment/java-app \
  java-app=548039716453.dkr.ecr.us-east-1.amazonaws.com/java-secure-pipeline:v1.2 \
  -n secureops

# 3. Monitor rollout
kubectl rollout status deployment/java-app -n secureops

# 4. Rollback if needed
kubectl rollout undo deployment/java-app -n secureops
```

### 3.4 Restart a Deployment

```bash
kubectl rollout restart deployment/secureops-api -n secureops
kubectl rollout restart deployment/dashboard -n secureops
```

### 3.5 View Security Dashboard

```bash
ALB=$(kubectl get ingress secureops-ingress -n secureops \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')
echo "Dashboard: http://${ALB}/"
echo "API docs:  http://${ALB}/api/docs"
```

---

## 4. Scaling & Capacity

### 4.1 Scale Application Replicas

```bash
# Scale up
kubectl scale deployment/secureops-api --replicas=3 -n secureops

# Scale down
kubectl scale deployment/dashboard --replicas=1 -n secureops
```

### 4.2 Scale Node Group (via Terraform)

```bash
# Edit terraform/environments/aws/variables.tf
# Change node_desired, node_min, node_max

terraform apply -var="region=us-east-1"
```

### 4.3 Manual Node Group Scaling (AWS CLI)

```bash
aws eks update-nodegroup-config \
  --cluster-name secureops-eks \
  --nodegroup-name secureops-eks-nodes \
  --scaling-config minSize=1,maxSize=6,desiredSize=3 \
  --region us-east-1
```

---

## 5. EKS Version Upgrades

> EKS supports one minor version upgrade at a time only (e.g. 1.31 → 1.32, not 1.31 → 1.33)

### 5.1 Upgrade Cluster

```bash
# Step 1: Update variable
sed -i 's/default = "1.31"/default = "1.32"/' \
  terraform/modules/eks/variables.tf

# Step 2: Apply (upgrades control plane — ~10 min)
cd terraform/environments/aws
terraform apply -var="region=us-east-1"

# Step 3: Verify control plane
aws eks describe-cluster --name secureops-eks \
  --region us-east-1 \
  --query 'cluster.version'
```

### 5.2 Upgrade Node Group

```bash
# After control plane upgrade, update node group AMI
aws eks update-nodegroup-version \
  --cluster-name secureops-eks \
  --nodegroup-name secureops-eks-nodes \
  --region us-east-1

# Monitor upgrade
aws eks wait nodegroup-active \
  --cluster-name secureops-eks \
  --nodegroup-name secureops-eks-nodes \
  --region us-east-1
```

### 5.3 Upgrade Add-ons

```bash
# List current addon versions
aws eks describe-addon-versions \
  --cluster-version 1.32 \
  --region us-east-1 \
  --query 'addons[].{Name:addonName,Latest:addonVersions[0].addonVersion}'

# Terraform will update addons on next apply (no version pinned)
terraform apply -var="region=us-east-1"
```

---

## 6. Secret Rotation

### 6.1 Rotate Database Password

```bash
# 1. Generate new password
NEW_PASS=$(openssl rand -base64 24 | tr -d '/+=' | head -c 24)

# 2. Update RDS password
aws rds modify-db-instance \
  --db-instance-identifier secureops-postgres \
  --master-user-password "${NEW_PASS}" \
  --apply-immediately \
  --region us-east-1

# 3. Update Secrets Manager
aws secretsmanager put-secret-value \
  --secret-id "/secureops/app-secrets" \
  --secret-string "{\"db_password\":\"${NEW_PASS}\",...}" \
  --region us-east-1

# 4. Recreate Kubernetes secret
kubectl delete secret secureops-secrets -n secureops
kubectl create secret generic secureops-secrets \
  --namespace secureops \
  --from-literal=database_url="postgresql://secureops:${NEW_PASS}@<host>:5432/secureops"

# 5. Restart pods to pick up new secret
kubectl rollout restart deployment/secureops-api -n secureops
```

---

## 7. Incident Response

### 7.1 Pod CrashLoopBackOff

```bash
# Identify affected pod
kubectl get pods -n secureops | grep -v Running

# Get crash reason
kubectl describe pod <pod-name> -n secureops
kubectl logs <pod-name> -n secureops --previous

# Common causes and fixes:
# OOMKilled     → increase memory limit in k8s manifest
# Error 1       → check env vars / secrets mounted correctly
# Liveness fail → check /health endpoint is responding
```

### 7.2 ALB Not Provisioning

```bash
# Check ALB controller logs
kubectl logs -n kube-system \
  -l app.kubernetes.io/name=aws-load-balancer-controller

# Check ingress events
kubectl describe ingress secureops-ingress -n secureops

# Common causes:
# - ALB controller not installed / not running
# - Missing subnet tags (kubernetes.io/role/internal-elb=1)
# - IAM permissions on ALB controller role
```

### 7.3 Database Connection Failures

```bash
# Test from a pod
kubectl run debug --rm -it --image=postgres:16-alpine \
  --restart=Never -n secureops -- \
  psql "postgresql://secureops:<pass>@<rds-host>:5432/secureops" -c "SELECT 1"

# Check security group
aws ec2 describe-security-groups \
  --filters "Name=group-name,Values=secureops-rds-sg" \
  --region us-east-1

# Check RDS status
aws rds describe-db-instances \
  --db-instance-identifier secureops-postgres \
  --region us-east-1 \
  --query 'DBInstances[0].DBInstanceStatus'
```

### 7.4 SPOT Instance Interrupted

```bash
# EKS automatically replaces SPOT nodes via ASG
# Monitor replacement
kubectl get nodes --watch

# Check ASG activity
aws autoscaling describe-scaling-activities \
  --auto-scaling-group-name <asg-name> \
  --region us-east-1 \
  --max-items 5
```

### 7.5 Terraform State Locked

```bash
# Check lock
aws s3api head-object \
  --bucket secureops-tf-state-548039716453 \
  --key secureops/aws/terraform.tfstate.tflock

# Force unlock (use only if process is confirmed dead)
terraform force-unlock <lock-id>
```

---

## 8. Troubleshooting Guide

| Symptom | First Check | Command |
|---------|-------------|---------|
| Pod not starting | Events | `kubectl describe pod <n> -n secureops` |
| Service unreachable | Endpoints | `kubectl get endpoints -n secureops` |
| ALB 502 | Pod health | `kubectl get pods -n secureops` |
| DB connection refused | SG + RDS status | `aws rds describe-db-instances ...` |
| Image pull error | ECR auth / repo exists | `aws ecr describe-repositories` |
| Terraform apply fails | State lock / credentials | `aws sts get-caller-identity` |
| kubectl: no server | kubeconfig stale | `aws eks update-kubeconfig ...` |
| OOMKilled pods | Memory limits | `kubectl top pods -n secureops` |

### Useful One-Liners

```bash
# All events sorted by time
kubectl get events -n secureops --sort-by='.lastTimestamp'

# Pod resource usage
kubectl top pods -n secureops --sort-by=memory

# Exec into running pod
kubectl exec -it deployment/secureops-api -n secureops -- /bin/bash

# Port-forward API locally (bypass ALB)
kubectl port-forward svc/secureops-api-svc 8080:8080 -n secureops

# Decode a Kubernetes secret
kubectl get secret secureops-secrets -n secureops \
  -o jsonpath='{.data.database_url}' | base64 -d

# Get ALB URL
kubectl get ingress secureops-ingress -n secureops \
  -o jsonpath='{.status.loadBalancer.ingress[0].hostname}'
```

---

## 9. Disaster Recovery Procedures

### 9.1 Full Infrastructure Rebuild

```bash
# Prerequisite: Terraform state intact in S3
cd terraform/environments/aws
terraform init
terraform apply -var="region=us-east-1"
# ~20 minutes

# Reconfigure kubectl
aws eks update-kubeconfig --region us-east-1 --name secureops-eks

# Redeploy applications
./scripts/deploy-aws.sh
```

### 9.2 Recover from Accidental `terraform destroy`

```bash
# 1. Recreate state bucket (bootstrap)
aws s3api create-bucket \
  --bucket secureops-tf-state-548039716453 \
  --region us-east-1
aws s3api put-bucket-versioning \
  --bucket secureops-tf-state-548039716453 \
  --versioning-configuration Status=Enabled

# 2. Re-init and apply from scratch
terraform init
terraform apply -var="region=us-east-1"
```

### 9.3 Database Recovery

```bash
# List available snapshots
aws rds describe-db-snapshots \
  --db-instance-identifier secureops-postgres \
  --region us-east-1

# Restore from snapshot (creates new instance)
aws rds restore-db-instance-from-db-snapshot \
  --db-instance-identifier secureops-postgres-restored \
  --db-snapshot-identifier <snapshot-id> \
  --region us-east-1
```

---

## 10. Cost Management

### 10.1 Stop All Workloads (Save ~$25/day without destroying infra)

```bash
# Scale down to 0 replicas
kubectl scale deployment --all --replicas=0 -n secureops

# Scale down node group to 0
aws eks update-nodegroup-config \
  --cluster-name secureops-eks \
  --nodegroup-name secureops-eks-nodes \
  --scaling-config minSize=0,maxSize=4,desiredSize=0 \
  --region us-east-1

# Note: EKS control plane ($0.10/hr) and RDS ($0.017/hr) still run
```

### 10.2 Resume After Stop

```bash
# Scale up nodes
aws eks update-nodegroup-config \
  --cluster-name secureops-eks \
  --nodegroup-name secureops-eks-nodes \
  --scaling-config minSize=1,maxSize=4,desiredSize=2 \
  --region us-east-1

# Wait for nodes
kubectl wait --for=condition=Ready nodes --all --timeout=5m

# Scale up workloads
kubectl scale deployment/secureops-api --replicas=2 -n secureops
kubectl scale deployment/dashboard --replicas=2 -n secureops
kubectl scale deployment/java-app --replicas=2 -n secureops
```

### 10.3 Current Month Cost Check

```bash
aws ce get-cost-and-usage \
  --time-period Start=$(date +%Y-%m-01),End=$(date +%Y-%m-%d) \
  --granularity MONTHLY \
  --metrics BlendedCost \
  --region us-east-1
```

---

## 11. Decommission / Teardown

```bash
# 1. Delete Kubernetes resources first (prevents ALB orphan)
kubectl delete namespace secureops
kubectl delete -f k8s/

# 2. Uninstall Helm releases
helm uninstall aws-load-balancer-controller -n kube-system

# 3. Terraform destroy (all AWS resources)
cd terraform/environments/aws
terraform destroy -var="region=us-east-1"
# Type 'yes' when prompted
# Takes ~10 minutes

# 4. Delete state bucket (manual — Terraform doesn't delete its own backend)
aws s3 rb s3://secureops-tf-state-548039716453 --force --region us-east-1

# 5. Verify no resources remain
aws eks list-clusters --region us-east-1
aws rds describe-db-instances --region us-east-1
aws ec2 describe-vpcs --filters "Name=tag:Project,Values=java-secure-pipeline" --region us-east-1
```

> After full teardown, AWS cost drops to $0.

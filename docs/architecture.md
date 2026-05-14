# SecureOps — Cloud Architecture Document

**Version:** 1.0  
**Author:** Cloud Architecture & DevOps  
**Date:** May 2026  
**Classification:** Internal

---

## Table of Contents
1. [Architecture Overview](#1-architecture-overview)
2. [Design Principles](#2-design-principles)
3. [AWS Infrastructure Architecture](#3-aws-infrastructure-architecture)
4. [Network Architecture](#4-network-architecture)
5. [Security Architecture](#5-security-architecture)
6. [Kubernetes / EKS Architecture](#6-kubernetes--eks-architecture)
7. [Container Architecture](#7-container-architecture)
8. [CI/CD Pipeline Architecture](#8-cicd-pipeline-architecture)
9. [GitOps Architecture](#9-gitops-architecture)
10. [Data Architecture](#10-data-architecture)
11. [Observability Architecture](#11-observability-architecture)
12. [Disaster Recovery & High Availability](#12-disaster-recovery--high-availability)
13. [Cost Architecture](#13-cost-architecture)
14. [Architecture Decision Records](#14-architecture-decision-records)

---

## 1. Architecture Overview

SecureOps is a cloud-native DevSecOps platform built on AWS, designed to demonstrate shift-left security practices. The platform embeds automated security scanning into the CI/CD pipeline, aggregates findings into a real-time dashboard, and deploys to a production-grade EKS cluster managed through GitOps.

### High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        DEVELOPER WORKFLOW                                │
│                                                                          │
│   Developer  ──push──▶  GitHub/GitLab  ──trigger──▶  CI Pipeline        │
│      │                       │                           │               │
│      │                       │ ArgoCD polls              │ Maven scans   │
│      │                       ▼                           ▼               │
│      │                   ArgoCD Sync              SpotBugs/OWASP/PMD     │
│      │                       │                           │               │
│      └───────────────────────┼───────────────────────────┘               │
│                              │ findings POST /api/findings                │
│                              ▼                                           │
└──────────────────────────────────────────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         AWS — us-east-1                                  │
│                                                                          │
│  ┌─────────────────────────────────────────────────────────────────┐    │
│  │  VPC  10.0.0.0/16                                               │    │
│  │                                                                  │    │
│  │  ┌──────────────────────────────────────────────────────────┐   │    │
│  │  │  EKS Cluster  (secureops-eks  v1.31)                     │   │    │
│  │  │                                                           │   │    │
│  │  │   ┌────────────┐  ┌────────────┐  ┌──────────────────┐  │   │    │
│  │  │   │  java-app  │  │  api (FA) │  │  dashboard (nx)  │  │   │    │
│  │  │   │  :8080     │  │  :8080    │  │  :80             │  │   │    │
│  │  │   └────────────┘  └────────────┘  └──────────────────┘  │   │    │
│  │  │          ▲                ▲                 ▲             │   │    │
│  │  │          └────────────────┴─────────────────┘            │   │    │
│  │  │                    ALB Ingress                            │   │    │
│  │  │              /app  /api  /                                │   │    │
│  │  └──────────────────────────┬───────────────────────────────┘   │    │
│  │                             │                                    │    │
│  │  ┌────────────────┐  ┌──────────────────┐  ┌──────────────────────┐  │ │
│  │  │  RDS Postgres  │  │ Fargate (10 VMs) │  │  Private Subnets     │  │ │
│  │  │  db.t3.micro   │  │ secureops-apps   │  │  us-east-1a/1b       │  │ │
│  │  │  secureops-db  │  │ kube-system      │  │  10.0.11.0/24        │  │ │
│  │  └────────────────┘  └──────────────────┘  │  10.0.12.0/24        │  │ │
│  │                                             └──────────────────────┘  │ │
│  └─────────────────────────────────────────────────────────────────┘    │
│                                                                          │
│  ┌──────────┐  ┌──────────────┐  ┌──────────┐  ┌────────────────────┐  │
│  │   ECR    │  │     S3       │  │   IAM    │  │  Secrets Manager   │  │
│  │  3 repos │  │ reports-bkt  │  │  IRSA    │  │  /secureops/app    │  │
│  └──────────┘  └──────────────┘  └──────────┘  └────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Design Principles

| Principle | Implementation |
|-----------|---------------|
| **Security by Default** | No public subnet workloads; Secrets Manager for all credentials; IRSA for pod-level IAM |
| **Infrastructure as Code** | 100% Terraform — no manual console changes; state in S3 with locking |
| **GitOps** | ArgoCD is the single source of truth for cluster state; no direct `kubectl apply` in production |
| **Immutable Infrastructure** | Every deployment builds a new Docker image from source; no SSH into nodes |
| **Least Privilege** | Each workload has its own IAM role/service account with minimum permissions |
| **Cost Awareness** | SPOT instances, single NAT GW, right-sized RDS, S3 lifecycle policies |
| **Observability First** | Structured logging, EKS audit logs, health endpoints on every service |
| **Shift-Left Security** | Scanners run at build time, not post-deployment |

---

## 3. AWS Infrastructure Architecture

### Services Inventory

| Service | Configuration | Purpose |
|---------|--------------|---------|
| **EKS** | v1.31.14-eks-d6694b8, Fargate (serverless) | Kubernetes control plane + worker orchestration |
| **Fargate** | Serverless pods — no EC2 to manage | EKS worker compute (10 micro-VMs, 2 profiles) |
| **ALB** | AWS Load Balancer Controller | Ingress for all services, path-based routing |
| **RDS** | PostgreSQL 16, db.t3.micro, single-AZ | Application + findings database |
| **ECR** | 3 repositories | Container image registry (java-app, api, dashboard) |
| **S3** | 1 bucket | Pipeline security scan reports (90-day lifecycle) |
| **Secrets Manager** | `/secureops/app-secrets` | DB creds, API keys — injected at pod startup |
| **IAM** | IRSA roles | EBS CSI driver, ALB controller, EKS cluster/nodes |
| **VPC** | 10.0.0.0/16, 4 subnets | Network isolation |
| **NAT Gateway** | Single, public subnet A | Outbound internet for private workloads |

### Terraform Module Dependency Graph

```
environments/aws/main.tf
        │
        ├── module.s3          (no deps)
        ├── module.ecr         (no deps)
        ├── module.vpc         (no deps)
        ├── module.eks ────────depends on──▶ module.vpc
        ├── module.rds ────────depends on──▶ module.vpc, module.eks
        └── aws_secretsmanager ─depends on──▶ module.rds, module.s3
```

---

## 4. Network Architecture

### VPC Design

```
VPC: 10.0.0.0/16  (65,536 addresses)
│
├── PUBLIC SUBNETS (internet-routable)
│   ├── public-a  10.0.1.0/24  us-east-1a  ← NAT Gateway, ALB nodes
│   └── public-b  10.0.2.0/24  us-east-1b  ← ALB nodes
│
└── PRIVATE SUBNETS (no direct internet)
    ├── private-a  10.0.3.0/24  us-east-1a  ← EKS nodes, RDS
    └── private-b  10.0.4.0/24  us-east-1b  ← EKS nodes
```

### Traffic Flow

```
Internet
    │
    ▼
Internet Gateway (IGW)
    │
    ▼ (port 80/443)
ALB (public subnets — managed by AWS LB Controller)
    │
    ├── /        ──▶  dashboard-svc:80    (ClusterIP)
    ├── /api/*   ──▶  secureops-api:8080  (ClusterIP)
    └── /app/*   ──▶  java-app:8080       (ClusterIP)
                           │
                           ▼ (port 5432, SG restricted)
                      RDS PostgreSQL
                      (private subnet)

Outbound (EKS nodes → internet):
  Private Subnet ──▶ Route Table ──▶ NAT Gateway ──▶ IGW ──▶ Internet
  (ECR pull, Secrets Manager API, package downloads)
```

### Security Groups

| Security Group | Inbound | Outbound |
|----------------|---------|----------|
| ALB SG | 0.0.0.0/0 :80,:443 | EKS node SG :all |
| EKS Node SG | ALB SG :all, self | 0.0.0.0/0 :all |
| RDS SG | EKS Node SG :5432 | — |

---

## 5. Security Architecture

### Layered Security Model

```
Layer 7 — Application
  └── OWASP findings, SpotBugs, hardened Spring Security

Layer 6 — Container
  └── Non-root user, read-only filesystem (dashboard), minimal base images

Layer 5 — Kubernetes
  └── Network policies, RBAC, secrets from Secrets Manager (not ConfigMaps)

Layer 4 — EKS / IAM
  └── IRSA (pod-level IAM), OIDC provider, no node-level IAM over-permissions

Layer 3 — Network
  └── Private subnets, Security Groups (least-privilege), no 0.0.0.0 inbound to nodes

Layer 2 — Infrastructure
  └── Terraform IaC, S3 state encryption, no hardcoded credentials in code

Layer 1 — AWS Account
  └── IAM policies, Secrets Manager rotation-ready, CloudTrail audit logs
```

### Secrets Management Flow

```
Terraform apply
    │
    ▼
AWS Secrets Manager
  /secureops/app-secrets
  {db_host, db_port, db_name, db_password,
   reports_bucket, sonar_token, api_secret_key}
    │
    ▼ (deploy-aws.sh pulls at deploy time)
kubectl create secret generic secureops-secrets
  --from-literal=database_url=...
  --from-literal=api_secret_key=...
    │
    ▼ (mounted as env vars)
Pod environment
  DATABASE_URL=postgresql://...
  API_SECRET_KEY=...
```

### IAM / IRSA Architecture

```
EKS OIDC Provider
    │
    ├── EBS CSI Driver Role
    │   └── Trust: system:serviceaccount:kube-system:ebs-csi-controller-sa
    │   └── Policy: AmazonEBSCSIDriverPolicy
    │
    └── ALB Controller Role (Helm install)
        └── Trust: system:serviceaccount:kube-system:aws-load-balancer-controller
        └── Policy: AWSLoadBalancerControllerIAMPolicy
```

---

## 6. Kubernetes / EKS Architecture

### Cluster Components

```
secureops-eks (EKS v1.31)
│
├── kube-system (managed addons)
│   ├── aws-vpc-cni          ← Pod networking (VPC-native IPs)
│   ├── coredns              ← Cluster DNS
│   ├── kube-proxy           ← Service networking
│   ├── aws-ebs-csi-driver   ← Persistent volume support
│   └── aws-load-balancer-controller (Helm)  ← ALB provisioning
│
└── secureops (application namespace)
    ├── Deployments
    │   ├── java-app         (2 replicas, 500m CPU, 512Mi RAM)
    │   ├── secureops-api    (2 replicas, 250m CPU, 256Mi RAM)
    │   └── dashboard        (2 replicas, 100m CPU, 64Mi RAM)
    ├── Services (ClusterIP)
    │   ├── java-app-svc     :8080
    │   ├── secureops-api-svc :8080
    │   └── dashboard-svc    :80
    ├── Ingress
    │   └── secureops-ingress (ALB, path-based)
    └── Secrets
        └── secureops-secrets
```

### Pod Scheduling & Node Affinity

```
Node Group: secureops-eks-nodes
  Instance: t3.medium (2 vCPU, 4 GB RAM) — SPOT
  Min: 1  Desired: 2  Max: 4
  Availability Zones: us-east-1a, us-east-1b
  Labels: role=secureops

Kubernetes Scheduler places:
  - java-app  replicas across both AZs (anti-affinity implicit)
  - api       replicas across both AZs
  - dashboard replicas across both AZs
```

---

## 7. Container Architecture

### Image Build Chain

```
Source Code (Git)
    │
    ▼
Maven Build (pom.xml)
  mvn package -DskipTests
    │
    ▼ target/*.jar
Dockerfile (multi-stage)
  FROM maven:3.9 AS build    ← compile
  FROM eclipse-temurin:17    ← runtime (slim)
  COPY --from=build app.jar
    │
    ▼
Docker Image
    │
    ▼
ECR Push
  <account>.dkr.ecr.us-east-1.amazonaws.com/java-secure-pipeline:latest
    │
    ▼
EKS Pull (private, IRSA not needed — node role has ECR ReadOnly)
```

### Image Registry (ECR)

| Repository | Lifecycle Policy |
|------------|-----------------|
| `java-secure-pipeline` | Keep last 10 tagged; expire untagged after 7 days |
| `secureops-api` | Keep last 10 tagged; expire untagged after 7 days |
| `secureops-dashboard` | Keep last 10 tagged; expire untagged after 7 days |

---

## 8. CI/CD Pipeline Architecture

### GitHub Actions Pipeline

```
on: push (main), pull_request
│
├── JOB: validate
│   └── Checkstyle, PMD lint
│
├── JOB: build
│   └── mvn package -DskipTests
│
├── JOB: test
│   └── mvn test + JaCoCo coverage report
│   └── Fail if line coverage < 50%
│
├── JOB: security
│   ├── mvn spotbugs:spotbugs   → parse XML → POST /api/findings
│   ├── mvn dependency-check    → parse JSON → POST /api/findings
│   └── SonarQube analysis      → POST /api/findings (if SONAR_TOKEN set)
│
└── JOB: scheduled-scan (cron: weekly)
    └── Full scan + report upload to S3
```

### GitLab CI Pipeline

```
stages: validate → build → test → security → package → deploy → notify
│
├── validate:checkstyle
├── validate:pmd
├── build:maven
├── test:unit + jacoco
├── security:spotbugs  ──▶ POST findings to SecureOps API
├── security:owasp     ──▶ POST findings to SecureOps API
├── security:sonar     ──▶ POST findings to SecureOps API
├── package:docker     ──▶ ECR push (main branch only)
├── deploy:eks         ──▶ kubectl rollout (main branch only)
└── notify:mattermost  ──▶ Alert on scan results
```

### Security Scan Data Flow

```
Maven Scan Output
    │
    ├── target/spotbugsXml.xml
    │       └── parse: <BugInstance type="..." priority="...">
    │
    ├── target/dependency-check/dependency-check-report.json
    │       └── parse: {vulnerabilities: [{name: "CVE-...", severity: "..."}]}
    │
    └── target/pmd.xml
            └── parse: <violation rule="..." priority="...">
                        │
                        ▼
              POST http://<API>/api/findings
              {
                "tool": "spotbugs|owasp|pmd",
                "severity": "CRITICAL|HIGH|MEDIUM|LOW",
                "title": "...",
                "description": "...",
                "file": "src/main/java/..."
              }
                        │
                        ▼
              PostgreSQL: findings table
                        │
                        ▼
              Dashboard: live chart update
```

---

## 9. GitOps Architecture

### ArgoCD Deployment Flow

```
Developer
  │
  │ git push (helm/java-secure-pipeline/values-prod.yaml)
  ▼
GitHub (Helm repo)
  │
  │ ArgoCD polls every 3 minutes
  ▼
ArgoCD Application Controller
  │ detects diff between desired (Git) and live (EKS)
  ▼
Sync Operation
  │ helm template + kubectl apply
  ▼
EKS Cluster
  │ rolling update
  ▼
New pods running
```

### ArgoCD Application Structure

```
AppProject: secureops
  └── sourceRepos: [github.com/gunasekhar501/Helm]
  └── destinations: [secureops-eks, namespace: secureops]
  └── clusterResourceWhitelist: [Namespace, ClusterRole]

Applications:
  ├── secureops-dev
  │   └── source: helm/java-secure-pipeline @ main
  │   └── values: values-dev.yaml
  │   └── syncPolicy: automated (prune=true, selfHeal=true)
  │
  ├── secureops-staging
  │   └── source: helm/java-secure-pipeline @ main
  │   └── values: values-staging.yaml
  │   └── syncPolicy: automated
  │
  └── secureops-prod
      └── source: helm/java-secure-pipeline @ tags/v*
      └── values: values-prod.yaml
      └── syncPolicy: manual (prod requires approval)
```

---

## 10. Data Architecture

### Database Schema (PostgreSQL 16)

```
Database: secureops
│
├── findings
│   ├── id          UUID PRIMARY KEY
│   ├── tool        VARCHAR (spotbugs|owasp|pmd|sonar)
│   ├── severity    VARCHAR (CRITICAL|HIGH|MEDIUM|LOW|INFO)
│   ├── title       TEXT
│   ├── description TEXT
│   ├── file_path   VARCHAR
│   ├── line_number INTEGER
│   ├── rule_id     VARCHAR
│   ├── cve_id      VARCHAR (nullable — OWASP only)
│   ├── cvss_score  FLOAT   (nullable)
│   ├── status      VARCHAR DEFAULT 'OPEN'
│   ├── created_at  TIMESTAMPTZ DEFAULT now()
│   └── updated_at  TIMESTAMPTZ
│
└── scan_runs
    ├── id          UUID PRIMARY KEY
    ├── branch      VARCHAR
    ├── commit_sha  VARCHAR
    ├── triggered_by VARCHAR
    ├── started_at  TIMESTAMPTZ
    └── completed_at TIMESTAMPTZ
```

### Data Flow

```
Maven Scan ──POST──▶ SecureOps API ──write──▶ PostgreSQL (RDS)
                            │
                     Dashboard polls
                     GET /api/findings
                     GET /api/dashboard/summary
                            │
                     Browser renders charts
```

### S3 Reports Bucket

```
secureops-pipeline-reports-<account_id>/
├── <run_id>/
│   ├── spotbugs-report.xml
│   ├── owasp-report.json
│   └── pmd-report.xml
└── (90-day lifecycle expiry)
```

---

## 11. Observability Architecture

### Current State

| Layer | Tooling | Status |
|-------|---------|--------|
| Application logs | stdout → CloudWatch (EKS log group) | EKS audit logs enabled |
| Infrastructure metrics | AWS CloudWatch | Node CPU/memory via CloudWatch agent |
| Health checks | `/health`, `/healthz` endpoints on all services | Kubernetes liveness/readiness probes |
| Security findings | SecureOps Dashboard | Live — populated by scan pipeline |
| Pipeline status | GitHub Actions / GitLab CI | Native CI dashboards |

### EKS Logging (Enabled)

```
aws_eks_cluster enabled_cluster_log_types:
  ├── api          ← API server audit trail
  ├── audit        ← kubectl/API access logs
  └── authenticator ← IAM auth logs

Log destination: CloudWatch Logs
  /aws/eks/secureops-eks/cluster
```

### Health Endpoints

| Service | Endpoint | Expected Response |
|---------|----------|------------------|
| java-app | `/app/actuator/health` | `{"status":"UP"}` |
| secureops-api | `/health` | `{"status":"healthy"}` |
| dashboard | `/healthz` | `200 OK` |

---

## 12. Disaster Recovery & High Availability

### Current HA Profile

| Component | HA Level | RPO | RTO |
|-----------|----------|-----|-----|
| EKS Control Plane | AWS-managed, multi-AZ | 0 | ~5 min |
| EKS Worker Nodes | 2 nodes across 2 AZs | 0 (stateless) | ~3 min (SPOT replacement) |
| ALB | AWS-managed, multi-AZ | 0 | 0 |
| RDS PostgreSQL | Single-AZ (cost-optimised) | ~5 min (backup) | ~20 min (restore) |
| Container Images | ECR (regional, replicated) | 0 | 0 |
| Terraform State | S3 (versioned) | 0 | 0 |
| Secrets | Secrets Manager (regional) | 0 | 0 |

### SPOT Instance Interruption Handling

```
AWS sends 2-minute interruption notice
        │
        ▼
EKS Node Termination Handler (recommended addon)
        │ cordons + drains node
        ▼
Kubernetes reschedules pods to remaining node
        │
        ▼
ASG replaces terminated node (new SPOT or fallback ON_DEMAND)
```

> **Production Recommendation:** Enable `aws-node-termination-handler` Helm chart for graceful SPOT handling.

### Backup Strategy

| Resource | Backup Method | Retention |
|----------|--------------|-----------|
| RDS | Automated snapshots disabled (demo) | — |
| Terraform State | S3 versioning | Indefinite |
| ECR Images | Tagged releases retained (lifecycle: keep 10) | Per policy |
| Scan Reports | S3 lifecycle | 90 days |

---

## 13. Cost Architecture

### Monthly Estimate (us-east-1, 730 hours)

| Resource | Configuration | $/month |
|----------|--------------|---------|
| EKS Control Plane | $0.10/hr × 730 | $73 |
| EC2 SPOT t3.medium × 2 | ~$0.008/hr × 2 × 730 | $12 |
| RDS db.t3.micro | $0.017/hr × 730 | $12 |
| NAT Gateway | $0.045/hr + data | $35 |
| ALB | $0.008/hr + LCU | $18 |
| ECR | $0.10/GB storage | $1 |
| S3 | $0.023/GB | $1 |
| Secrets Manager | $0.40/secret/month | $2 |
| Data Transfer | Varies | $5 |
| **Total Estimate** | | **~$159/month** |

### Cost Optimisation Applied

- SPOT instances → saves ~70% on EC2 vs ON_DEMAND
- Single NAT Gateway → saves $35/month vs one per AZ
- Single-AZ RDS → saves ~50% vs Multi-AZ
- `backup_retention_period = 0` → no automated snapshot storage cost
- S3 lifecycle (90 days) → prevents unbounded storage growth
- ECR lifecycle (keep 10) → prevents unbounded image storage

### Tear-down Command
```bash
cd terraform/environments/aws
terraform destroy -var="region=us-east-1"
# Saves ~$159/month when not in use
```

---

## 14. Architecture Decision Records

### ADR-001 — EKS over ECS
**Decision:** Use EKS (Kubernetes) instead of ECS  
**Rationale:** Kubernetes is the industry standard; enables GitOps with ArgoCD; Helm chart portability to any cloud; richer ecosystem (NetworkPolicies, RBAC, admission controllers)  
**Trade-off:** Higher operational complexity; EKS costs $72/month for control plane regardless of workload size  

### ADR-002 — Terraform over CloudFormation
**Decision:** Terraform with modular structure  
**Rationale:** Cloud-agnostic; superior module reuse; better state management; larger community; works with non-AWS resources (GitHub, Kubernetes)  
**Trade-off:** Requires separate state backend; HCL learning curve  

### ADR-003 — S3 Native Locking over DynamoDB
**Decision:** `use_lockfile = true` in S3 backend instead of `dynamodb_table`  
**Rationale:** Eliminates a separate DynamoDB resource; AWS deprecated DynamoDB locking; simpler configuration  
**Trade-off:** Requires Terraform >= 1.7  

### ADR-004 — SPOT Instances for Worker Nodes
**Decision:** `capacity_type = "SPOT"` for managed node group  
**Rationale:** 70% cost reduction; acceptable for stateless demo workloads  
**Trade-off:** 2-minute interruption notice; not suitable for stateful production workloads without node termination handler  

### ADR-005 — Single NAT Gateway
**Decision:** One NAT Gateway in public-a rather than one per AZ  
**Rationale:** Saves $35/month; acceptable for demo/non-production  
**Trade-off:** If us-east-1a goes down, private subnets in us-east-1b lose internet egress  

### ADR-006 — FastAPI for SecureOps API
**Decision:** Python FastAPI backend over Spring Boot for the findings API  
**Rationale:** Rapid development; automatic OpenAPI docs at `/api/docs`; lighter container than JVM  
**Trade-off:** Mixed language stack (Java app + Python API); separate Dockerfile and build process  

### ADR-007 — GitOps with ArgoCD over Flux
**Decision:** ArgoCD for GitOps  
**Rationale:** Rich UI; ApplicationSet support; multi-cluster capable; wider adoption for demos  
**Trade-off:** Higher memory footprint than Flux; requires separate ArgoCD installation  

### ADR-008 — Vanilla HTML Dashboard over React/Vue
**Decision:** No frontend framework for the security dashboard  
**Rationale:** Zero build step; no Node.js dependency; served as static files from nginx; instantly viewable  
**Trade-off:** Less maintainable at scale; no component reuse  

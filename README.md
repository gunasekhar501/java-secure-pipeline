# SecureOps — DevSecOps Platform on AWS EKS

A production-grade DevSecOps platform that embeds automated security scanning into a Java CI/CD pipeline, surfaces findings in a real-time dashboard, and deploys to AWS EKS using Terraform IaC and ArgoCD GitOps.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        DEVELOPER WORKFLOW                            │
│  git push ──▶ CI Pipeline ──▶ SpotBugs/OWASP/PMD ──▶ Findings API  │
│                    │                                      │          │
│                 ArgoCD sync                          Dashboard       │
└────────────────────┼──────────────────────────────────────┼─────────┘
                     ▼                                      ▼
┌─────────────────────────────────────────────────────────────────────┐
│  AWS us-east-1                                                       │
│                                                                      │
│  VPC 10.0.0.0/16                                                     │
│  ├── Public Subnets  (ALB, NAT Gateway)                              │
│  └── Private Subnets (EKS nodes, RDS)                                │
│                                                                      │
│  EKS v1.31 (secureops-eks)                                           │
│  ├── java-app      ← Spring Boot + intentional vulnerabilities        │
│  ├── secureops-api ← FastAPI findings backend                        │
│  └── dashboard     ← nginx security findings dashboard               │
│                                                                      │
│  Supporting: RDS PostgreSQL │ ECR ×3 │ S3 │ Secrets Manager │ IAM   │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Repository Structure

| Repository | Contents |
|-----------|---------|
| [Terraform](https://github.com/gunasekhar501/Terraform) | VPC, EKS, RDS, ECR, S3 modules + environments |
| [Kubernetes](https://github.com/gunasekhar501/Kubernetes) | K8s manifests — deployments, services, ALB ingress |
| [Helm](https://github.com/gunasekhar501/Helm) | java-secure-pipeline chart with dev/staging/prod values |
| [ArgoCD](https://github.com/gunasekhar501/ArgoCD) | GitOps application manifests |
| [AWS-Cloud](https://github.com/gunasekhar501/AWS-Cloud) | Java app, FastAPI API, nginx, CI/CD pipelines, scripts |
| [Documents](https://github.com/gunasekhar501/Documents) | Architecture, runbook, implementation guide, PPT |

---

## Security Findings Demonstrated

| Vulnerability | Location | Scanner | Severity |
|--------------|----------|---------|----------|
| MD5/SHA1 weak hashing | `CryptoUtils.java` | SpotBugs | HIGH |
| SQL injection | `SqlQueryBuilder.java` | SpotBugs | CRITICAL |
| Hardcoded password | `SqlQueryBuilder.java`, `AuthController.java` | SpotBugs | HIGH |
| Path traversal | `ReportController.java` | SpotBugs | HIGH |
| CVE-2017-15708 (CVSS 9.8) | `commons-collections:3.2.1` | OWASP | CRITICAL |
| CVE-2015-6420 (CVSS 7.5) | `commons-collections:3.2.1` | OWASP | HIGH |

> These vulnerabilities are intentional for demonstration purposes. Do not use in production.

---

## Quick Start

### Prerequisites
```bash
chmod +x scripts/setup-wsl.sh && ./scripts/setup-wsl.sh
```

### Deploy to AWS
```bash
export AWS_ACCESS_KEY_ID=...
export AWS_SECRET_ACCESS_KEY=...
export AWS_DEFAULT_REGION=us-east-1
./scripts/deploy-aws.sh
```

### Run Security Scans
```bash
SECUREOPS_API_URL=http://<ALB_URL> ./scripts/run-local-scan.sh
```

### Collect Deployment Proof
```bash
./scripts/generate-proof.sh
```

---

## Cost Estimate

| Component | Monthly |
|-----------|---------|
| EKS control plane | $73 |
| 2× t3.medium SPOT | $12 |
| RDS db.t3.micro | $12 |
| NAT Gateway | $35 |
| ALB + misc | $27 |
| **Total** | **~$159/month** |

```bash
# Destroy when not in use
cd terraform/environments/aws && terraform destroy -var="region=us-east-1"
```

---

## Documentation

| Document | Description |
|----------|-------------|
| [Architecture](docs/architecture.md) | Full cloud + network + security + CI/CD architecture |
| [Runbook](docs/runbook.md) | Day-0/1/2 operations, scaling, upgrades, incident response |
| [Implementation Guide](docs/implementation-guide.html) | Step-by-step deployment guide with screenshot slots |
| [Project Scope](docs/project-scope.md) | Objectives, deliverables, timeline |
| [Benefits & Considerations](docs/benefits-and-cons.md) | Trade-offs, cost breakdown, limitations |

---

## Stack

`Java 17` · `Spring Boot 3` · `Python FastAPI` · `PostgreSQL 16` · `nginx`  
`Terraform 1.7` · `EKS 1.31` · `Helm 3` · `ArgoCD` · `Docker`  
`SpotBugs` · `OWASP Dependency-Check` · `PMD` · `SonarQube`  
`GitHub Actions` · `GitLab CI` · `AWS ECR/EKS/RDS/S3/Secrets Manager`

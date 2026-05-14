# SecureOps — Benefits and Considerations

## Benefits

### Security
| Benefit | Detail |
|---------|--------|
| Shift-left security | Vulnerabilities caught at build time, not in production |
| OWASP Top 10 coverage | SQL injection, path traversal, hardcoded secrets, weak crypto all detected |
| Known CVE detection | OWASP Dependency-Check flags vulnerable third-party libraries with CVE IDs |
| Centralised findings | All scanner outputs aggregated into one dashboard — no context switching |
| Automated evidence | `generate-proof.sh` captures CLI proof for compliance audits in seconds |

### Infrastructure
| Benefit | Detail |
|---------|--------|
| Fully reproducible | Terraform IaC means the entire AWS stack can be torn down and rebuilt identically |
| Modular Terraform | Reusable vpc/eks/rds/ecr/s3 modules — drop into any project |
| Cost-optimised | SPOT instances, single NAT GW, db.t3.micro RDS — minimal spend |
| Secrets management | No credentials in code; all secrets in AWS Secrets Manager + K8s secrets |
| State locking | S3 native locking (`use_lockfile`) prevents concurrent Terraform runs |

### Developer Experience
| Benefit | Detail |
|---------|--------|
| One-command deploy | `./scripts/deploy-aws.sh` handles bootstrap → infra → build → deploy |
| GitOps | ArgoCD auto-syncs on Git push — no manual `kubectl apply` in production |
| Multi-environment | dev/staging/prod Helm values + Terraform environments — consistent promotion |
| Local stack | Full `docker-compose.yml` stack for offline development |

### Compliance & Audit
| Benefit | Detail |
|---------|--------|
| Documented vulnerabilities | Each finding is intentional and documented — ideal for training |
| Proof collection | 15-category evidence bundle (JSON + text) generated automatically |
| Structured documentation | HTML implementation guide with screenshot slots for auditors |

---

## Considerations / Limitations

### Cost
| Item | Monthly Estimate |
|------|-----------------|
| EKS control plane | ~$73 |
| AWS Fargate — 6 app pods (avg 0.5 vCPU, 1 GB) | ~$85 |
| AWS Fargate — 4 system pods (CoreDNS, ALB ctrl) | ~$18 |
| RDS db.t3.micro (PostgreSQL 16) | ~$15 |
| NAT Gateway | ~$33 |
| ALB | ~$20 |
| ECR, S3, Secrets Manager | ~$5 |
| **Total (Fargate — no EC2 nodes)** | **~$249/month** |

> EKS Fargate eliminates EC2 node management but costs more than SPOT instances for sustained workloads. Destroy with `terraform destroy` when not in use to stop all charges.

### Operational
| Consideration | Detail |
|---------------|--------|
| Fargate cold starts | New pods take 60-90s to start (Fargate provisions a new micro-VM per pod) |
| Single NAT Gateway | Cost saving but single point of failure for private subnet egress |
| Fargate cost at scale | For sustained high-load workloads, EC2 managed node groups are more cost-effective |
| No HA for RDS | Single-AZ RDS — acceptable for demo, not for production |
| EKS version upgrades | Must upgrade one minor version at a time (e.g. 1.30 → 1.31 → 1.32) |

### Security (Intentional — Demo Purposes)
| Item | Detail |
|------|--------|
| Hardcoded credentials in Java code | Intentional — demonstrates HARD_CODE_PASSWORD finding |
| MD5/SHA1 hashing | Intentional — demonstrates WEAK_MESSAGE_DIGEST finding |
| SQL injection vector | Intentional — demonstrates SQL_NONCONSTANT_STRING finding |
| commons-collections 3.2.1 | Intentional — CVE-2015-6420, CVE-2017-15708 (CVSS 9.8) |

> **These vulnerabilities are demo artifacts. Do not use this code in production.**

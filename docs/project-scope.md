# SecureOps — Project Scope

## Overview
SecureOps is an end-to-end DevSecOps platform that embeds automated security scanning directly into the CI/CD pipeline of a Java Spring Boot application, surfaces findings in a real-time dashboard, and deploys the entire stack to AWS EKS using GitOps principles.

---

## Objectives

| # | Objective |
|---|-----------|
| 1 | Demonstrate real-world security vulnerabilities in a Java application (OWASP Top 10) |
| 2 | Automate detection via SpotBugs, OWASP Dependency-Check, PMD, and SonarQube |
| 3 | Centralise findings in a live dashboard with severity classification |
| 4 | Deploy production-grade infrastructure on AWS using Terraform IaC |
| 5 | Implement GitOps continuous delivery with ArgoCD |
| 6 | Provide auditable deployment proof for compliance evidence |

---

## Scope

### In Scope
- Java Spring Boot application with intentional, documented security vulnerabilities
- Maven-based security scan pipeline (SpotBugs, OWASP, PMD, Checkstyle, JaCoCo)
- SonarQube static analysis integration
- SecureOps FastAPI backend — receives findings via REST, stores in PostgreSQL
- React-free dashboard (vanilla HTML/JS) served via nginx
- AWS infrastructure: VPC, EKS (Kubernetes 1.31), RDS PostgreSQL, ECR, S3, Secrets Manager
- Terraform modules: vpc, eks, rds, ecr, s3 — all reusable across environments
- Helm chart for the Java application with dev/staging/prod value overrides
- ArgoCD GitOps — automated sync from Git to Kubernetes
- GitLab CI + GitHub Actions workflows
- Deployment proof collection script — captures CLI evidence for 15 categories
- HTML implementation guide with screenshot slots

### Out of Scope
- Production hardening (WAF, DDoS protection, multi-region failover)
- Custom SIEM integration (Splunk, Elastic)
- Container image signing (Sigstore/Cosign)
- Runtime security (Falco, Sysdig)

---

## Deliverables

| Deliverable | Location |
|-------------|----------|
| Java application with vulnerabilities | `src/` |
| Security scan configuration | `config/`, `pom.xml` |
| SecureOps API + Dashboard | `secureops-api/`, `nginx/` |
| Terraform IaC modules | `terraform/modules/` |
| Kubernetes manifests | `k8s/` |
| Helm chart | `helm/java-secure-pipeline/` |
| ArgoCD applications | `argocd/` |
| CI/CD pipelines | `.github/workflows/`, `.gitlab-ci.yml` |
| Deployment scripts | `scripts/` |
| Implementation guide | `docs/implementation-guide.html` |
| Deployment proof | `docs/proof/<timestamp>/` |

---

## Timeline

| Phase | Activities | Duration |
|-------|-----------|----------|
| 1 — Foundation | Java app, vulnerabilities, scan pipeline | Week 1 |
| 2 — Dashboard | SecureOps API, nginx dashboard, Docker Compose | Week 1 |
| 3 — Infrastructure | Terraform modules, EKS, RDS, ECR | Week 2 |
| 4 — GitOps | Helm chart, ArgoCD, CI/CD pipelines | Week 2 |
| 5 — Deployment | AWS deploy, scans, proof collection | Week 3 |
| 6 — Documentation | Implementation guide, PPT, repo organisation | Week 3 |

---

## Stakeholders

| Role | Responsibility |
|------|---------------|
| Engineer (Dilip) | Design, build, deploy |
| Reviewer | Code review, security validation |
| Auditor | Compliance evidence review |

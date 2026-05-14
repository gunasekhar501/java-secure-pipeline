"""
SecureOps API — FastAPI backend
Receives pipeline scan webhooks, stores findings, manages incidents,
and dispatches to Plane (Jira), Wiki.js (Confluence), Mattermost (Slack).
"""

import json
import os
import re
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Security
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security.api_key import APIKeyHeader
from pydantic import BaseModel
from sqlalchemy import (Column, DateTime, Float, String, Text,
                         create_engine, text)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# ── Config ────────────────────────────────────────────────────────────────────

DATABASE_URL     = os.getenv("DATABASE_URL", "postgresql://secureops:secureops_secret@localhost:5432/secureops")
GITLAB_URL       = os.getenv("GITLAB_URL", "http://localhost:8929")
GITLAB_TOKEN     = os.getenv("GITLAB_TOKEN", "")
SONAR_URL        = os.getenv("SONAR_URL", "http://localhost:9200")
SONAR_TOKEN      = os.getenv("SONAR_TOKEN", "")
PLANE_URL        = os.getenv("PLANE_URL", "http://localhost:8000")
PLANE_TOKEN      = os.getenv("PLANE_TOKEN", "")
PLANE_WORKSPACE  = os.getenv("PLANE_WORKSPACE", "secureops")
PLANE_PROJECT    = os.getenv("PLANE_PROJECT", "")
WIKIJS_URL       = os.getenv("WIKIJS_URL", "http://localhost:3000")
WIKIJS_TOKEN     = os.getenv("WIKIJS_TOKEN", "")
MM_WEBHOOK       = os.getenv("MATTERMOST_WEBHOOK", "")
SECUREOPS_API_KEY = os.getenv("SECUREOPS_API_KEY", "")

# Allowed dashboard origins — space/comma-separated list of URLs
_raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:3001,http://localhost:80")
ALLOWED_ORIGINS = [o.strip() for o in _raw_origins.replace(",", " ").split() if o.strip()]

# ── Database ──────────────────────────────────────────────────────────────────

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class FindingModel(Base):
    __tablename__ = "findings"
    id           = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    finding_id   = Column(String, unique=True, index=True)
    title        = Column(String)
    description  = Column(Text)
    severity     = Column(String)          # CRITICAL HIGH MEDIUM LOW
    scan_type    = Column(String)          # owasp sast container sonar
    component    = Column(String)
    file_path    = Column(String)
    cvss_score   = Column(Float, nullable=True)
    pipeline_id  = Column(String)
    project_name = Column(String)
    status       = Column(String, default="new")
    incident_id  = Column(String, nullable=True)
    plane_issue  = Column(String, nullable=True)
    created_at   = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at   = Column(DateTime, default=lambda: datetime.now(timezone.utc),
                          onupdate=lambda: datetime.now(timezone.utc))


class IncidentModel(Base):
    __tablename__ = "incidents"
    id           = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_id  = Column(String, unique=True, index=True)
    title        = Column(String)
    description  = Column(Text)
    severity     = Column(String)
    scan_type    = Column(String)
    status       = Column(String, default="new")
    assignee     = Column(String, nullable=True)
    plane_issue  = Column(String, nullable=True)
    wikijs_page  = Column(String, nullable=True)
    mm_notified  = Column(String, nullable=True)
    finding_ids  = Column(Text, default="[]")
    timeline     = Column(Text, default="[]")
    created_at   = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at   = Column(DateTime, default=lambda: datetime.now(timezone.utc),
                          onupdate=lambda: datetime.now(timezone.utc))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    Base.metadata.create_all(bind=engine)


# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(title="SecureOps API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "X-API-Key"],
)

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _require_api_key(key: str = Security(_api_key_header)) -> None:
    """Reject requests that don't carry the correct API key.
    Skipped when SECUREOPS_API_KEY env var is not set (local/dev convenience)."""
    if SECUREOPS_API_KEY and key != SECUREOPS_API_KEY:
        raise HTTPException(status_code=403, detail="Invalid or missing API key")


@app.on_event("startup")
def on_startup():
    init_db()


# ── Schemas ───────────────────────────────────────────────────────────────────

class SeverityEnum(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH     = "HIGH"
    MEDIUM   = "MEDIUM"
    LOW      = "LOW"


class FindingIn(BaseModel):
    finding_id:   str
    title:        str
    description:  str = ""
    severity:     SeverityEnum
    scan_type:    str
    component:    str = ""
    file_path:    str = ""
    cvss_score:   Optional[float] = None
    pipeline_id:  str = ""
    project_name: str = ""


class IncidentCreate(BaseModel):
    title:       str
    description: str = ""
    severity:    SeverityEnum
    scan_type:   str
    component:   str = ""
    assignee:    str = ""
    finding_ids: list[str] = []
    create_plane_issue: bool = True
    create_wikijs_page: bool = True
    notify_mattermost:  bool = True


class IncidentUpdate(BaseModel):
    status:      Optional[str] = None
    assignee:    Optional[str] = None
    description: Optional[str] = None


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}


# ── Dashboard summary ─────────────────────────────────────────────────────────

@app.get("/api/dashboard/summary")
def dashboard_summary(db: Session = Depends(get_db)):
    def count(model, **filters):
        q = db.query(model)
        for k, v in filters.items():
            q = q.filter(getattr(model, k) == v)
        return q.count()

    return {
        "findings": {
            "critical": count(FindingModel, severity="CRITICAL"),
            "high":     count(FindingModel, severity="HIGH"),
            "medium":   count(FindingModel, severity="MEDIUM"),
            "low":      count(FindingModel, severity="LOW"),
            "new":      count(FindingModel, status="new"),
            "total":    db.query(FindingModel).count(),
        },
        "incidents": {
            "open":     db.query(IncidentModel).filter(
                            IncidentModel.status.notin_(["resolved", "closed"])
                        ).count(),
            "resolved": count(IncidentModel, status="resolved"),
            "total":    db.query(IncidentModel).count(),
        },
    }


# ── Findings ──────────────────────────────────────────────────────────────────

@app.get("/api/findings")
def list_findings(
    severity: Optional[str] = None,
    scan_type: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    q = db.query(FindingModel)
    if severity:
        q = q.filter(FindingModel.severity.in_([s.upper() for s in severity.split(",")]))
    if scan_type:
        q = q.filter(FindingModel.scan_type == scan_type)
    if status:
        q = q.filter(FindingModel.status == status)
    findings = q.order_by(FindingModel.created_at.desc()).all()
    return [_finding_dict(f) for f in findings]


@app.get("/api/findings/{finding_id}")
def get_finding(finding_id: str, db: Session = Depends(get_db)):
    f = db.query(FindingModel).filter(FindingModel.finding_id == finding_id).first()
    if not f:
        raise HTTPException(404, "Finding not found")
    return _finding_dict(f)


@app.post("/api/findings", status_code=201, dependencies=[Depends(_require_api_key)])
def create_finding(
    payload: FindingIn,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    existing = db.query(FindingModel).filter(
        FindingModel.finding_id == payload.finding_id
    ).first()
    if existing:
        return _finding_dict(existing)

    f = FindingModel(**payload.model_dump())
    db.add(f)
    db.commit()
    db.refresh(f)

    # auto-create incident for CRITICAL / HIGH findings
    if payload.severity in ("CRITICAL", "HIGH"):
        background.add_task(_auto_create_incident, f.finding_id, db)

    return _finding_dict(f)


# ── Incidents ─────────────────────────────────────────────────────────────────

@app.get("/api/incidents")
def list_incidents(db: Session = Depends(get_db)):
    incidents = db.query(IncidentModel).order_by(IncidentModel.created_at.desc()).all()
    return [_incident_dict(i) for i in incidents]


@app.get("/api/incidents/{incident_id}")
def get_incident(incident_id: str, db: Session = Depends(get_db)):
    i = db.query(IncidentModel).filter(IncidentModel.incident_id == incident_id).first()
    if not i:
        raise HTTPException(404, "Incident not found")
    return _incident_dict(i)


@app.post("/api/incidents", status_code=201, dependencies=[Depends(_require_api_key)])
def create_incident(
    payload: IncidentCreate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    seq = db.query(IncidentModel).count() + 1
    incident_id = f"INC-{seq:04d}"

    now_iso = datetime.now(timezone.utc).isoformat()
    timeline = [{"time": now_iso, "event": f"Incident {incident_id} created"}]

    inc = IncidentModel(
        incident_id=incident_id,
        title=payload.title,
        description=payload.description,
        severity=payload.severity.value,
        scan_type=payload.scan_type,
        assignee=payload.assignee,
        finding_ids=json.dumps(payload.finding_ids),
        timeline=json.dumps(timeline),
    )
    db.add(inc)
    db.commit()
    db.refresh(inc)

    background.add_task(
        _dispatch_integrations, inc.incident_id,
        payload.create_plane_issue,
        payload.create_wikijs_page,
        payload.notify_mattermost,
    )

    return _incident_dict(inc)


@app.patch("/api/incidents/{incident_id}", dependencies=[Depends(_require_api_key)])
def update_incident(
    incident_id: str,
    payload: IncidentUpdate,
    db: Session = Depends(get_db),
):
    inc = db.query(IncidentModel).filter(
        IncidentModel.incident_id == incident_id
    ).first()
    if not inc:
        raise HTTPException(404, "Incident not found")

    if payload.status:
        inc.status = payload.status
        tl = json.loads(inc.timeline)
        tl.append({
            "time": datetime.now(timezone.utc).isoformat(),
            "event": f"Status changed to {payload.status}",
        })
        inc.timeline = json.dumps(tl)
    if payload.assignee:
        inc.assignee = payload.assignee
    if payload.description:
        inc.description = payload.description

    inc.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(inc)
    return _incident_dict(inc)


# ── GitLab CI Webhook ─────────────────────────────────────────────────────────

@app.post("/api/webhook/gitlab", dependencies=[Depends(_require_api_key)])
async def gitlab_webhook(request: Request, background: BackgroundTasks):
    """
    Receives GitLab pipeline webhooks.
    Downloads scan artefacts, parses findings, stores them.
    """
    event_type = request.headers.get("X-Gitlab-Event", "")
    body = await request.json()

    if event_type == "Pipeline Hook":
        status = body.get("object_attributes", {}).get("status")
        project_id = body.get("project", {}).get("id")
        pipeline_id = body.get("object_attributes", {}).get("id")
        if status in ("success", "failed") and project_id and pipeline_id:
            background.add_task(_process_pipeline, project_id, pipeline_id)

    return {"received": True}


# ── SonarQube Webhook ─────────────────────────────────────────────────────────

@app.post("/api/webhook/sonar", dependencies=[Depends(_require_api_key)])
async def sonar_webhook(request: Request, background: BackgroundTasks):
    """Receives SonarQube analysis webhooks, pulls issues via API."""
    body = await request.json()
    project_key = body.get("project", {}).get("key")
    if project_key:
        background.add_task(_process_sonar, project_key)
    return {"received": True}


# ── Integration helpers ───────────────────────────────────────────────────────

async def _dispatch_integrations(
    incident_id: str,
    create_plane: bool,
    create_wikijs: bool,
    notify_mm: bool,
):
    db = SessionLocal()
    try:
        inc = db.query(IncidentModel).filter(
            IncidentModel.incident_id == incident_id
        ).first()
        if not inc:
            return

        if create_plane and PLANE_TOKEN:
            issue_ref = await _create_plane_issue(inc)
            if issue_ref:
                inc.plane_issue = issue_ref
                _append_timeline(inc, f"Plane issue {issue_ref} created")

        if create_wikijs and WIKIJS_TOKEN:
            page_path = await _create_wikijs_rca(inc)
            if page_path:
                inc.wikijs_page = page_path
                _append_timeline(inc, f"Wiki.js RCA page created: {page_path}")

        if notify_mm and MM_WEBHOOK:
            await _notify_mattermost(inc)
            inc.mm_notified = datetime.now(timezone.utc).isoformat()
            _append_timeline(inc, "Mattermost alert sent to #platform-alerts")

        inc.updated_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()


async def _create_plane_issue(inc: IncidentModel) -> Optional[str]:
    """Creates a Plane issue (Jira equivalent) for the incident."""
    priority_map = {"CRITICAL": "urgent", "HIGH": "high", "MEDIUM": "medium", "LOW": "low"}
    payload = {
        "name": f"[{inc.incident_id}] {inc.title}",
        "description_html": f"<p><b>Incident:</b> {inc.incident_id}</p>"
                             f"<p><b>Severity:</b> {inc.severity}</p>"
                             f"<p><b>Scan Type:</b> {inc.scan_type}</p>"
                             f"<p>{inc.description}</p>",
        "priority": priority_map.get(inc.severity, "medium"),
        "label_ids": [],
    }
    url = f"{PLANE_URL}/api/v1/workspaces/{PLANE_WORKSPACE}/projects/{PLANE_PROJECT}/issues/"
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            url,
            json=payload,
            headers={"X-API-Key": PLANE_TOKEN, "Content-Type": "application/json"},
        )
        if resp.is_success:
            data = resp.json()
            return data.get("sequence_id") or data.get("id")
    return None


async def _create_wikijs_rca(inc: IncidentModel) -> Optional[str]:
    """Creates a Wiki.js RCA page via GraphQL API."""
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = f"/rca/{date_str}-{inc.incident_id.lower()}"
    content = _build_rca_content(inc)

    mutation = """
    mutation CreatePage($content: String!, $path: String!, $title: String!) {
      pages {
        create(content: $content, description: "Auto-generated RCA", editor: "markdown",
               isPrivate: false, isPublished: true, locale: "en", path: $path, tags: ["rca","security"], title: $title) {
          responseResult { succeeded message }
          page { id path }
        }
      }
    }
    """
    variables = {
        "content": content,
        "path": path,
        "title": f"RCA — {inc.incident_id} — {date_str}",
    }
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            f"{WIKIJS_URL}/graphql",
            json={"query": mutation, "variables": variables},
            headers={"Authorization": f"Bearer {WIKIJS_TOKEN}",
                     "Content-Type": "application/json"},
        )
        if resp.is_success:
            data = resp.json()
            result = (data.get("data", {}).get("pages", {})
                          .get("create", {}).get("responseResult", {}))
            if result.get("succeeded"):
                return path
    return None


async def _notify_mattermost(inc: IncidentModel):
    """Posts a colour-coded alert to Mattermost via incoming webhook."""
    colour_map = {"CRITICAL": "#dc2626", "HIGH": "#ea580c",
                  "MEDIUM": "#d97706", "LOW": "#16a34a"}
    colour = colour_map.get(inc.severity, "#94a3b8")

    payload = {
        "username": "SecureOps",
        "icon_emoji": ":shield:",
        "channel": "platform-alerts",
        "attachments": [{
            "color": colour,
            "title": f"🚨 {inc.incident_id} — {inc.title}",
            "fields": [
                {"title": "Severity", "value": inc.severity, "short": True},
                {"title": "Scan Type", "value": inc.scan_type, "short": True},
                {"title": "Plane Issue",
                 "value": inc.plane_issue or "Pending", "short": True},
                {"title": "Wiki.js RCA",
                 "value": f"{WIKIJS_URL}{inc.wikijs_page}" if inc.wikijs_page else "Pending",
                 "short": True},
            ],
            "footer": "SecureOps · Platform Security",
            "ts": int(datetime.now(timezone.utc).timestamp()),
        }],
    }
    async with httpx.AsyncClient(timeout=10) as client:
        await client.post(MM_WEBHOOK, json=payload)


async def _process_pipeline(project_id: int, pipeline_id: int):
    """Downloads artefacts from a completed GitLab pipeline and ingests findings."""
    if not GITLAB_TOKEN:
        return
    db = SessionLocal()
    try:
        async with httpx.AsyncClient(timeout=30, headers={"PRIVATE-TOKEN": GITLAB_TOKEN}) as client:
            # fetch jobs
            jobs_resp = await client.get(
                f"{GITLAB_URL}/api/v4/projects/{project_id}/pipelines/{pipeline_id}/jobs"
            )
            if not jobs_resp.is_success:
                return
            jobs = jobs_resp.json()

            for job in jobs:
                job_name = job.get("name", "")
                job_id   = job.get("id")

                if "dependency" in job_name.lower() or "owasp" in job_name.lower():
                    await _ingest_owasp(client, project_id, job_id, pipeline_id)

                elif "spotbugs" in job_name.lower() or "sast" in job_name.lower():
                    await _ingest_spotbugs(client, project_id, job_id, pipeline_id)

                elif "trivy" in job_name.lower() or "container" in job_name.lower():
                    await _ingest_trivy(client, project_id, job_id, pipeline_id)
    finally:
        db.close()


async def _ingest_owasp(client, project_id, job_id, pipeline_id):
    """Parse OWASP Dependency-Check JSON report from GitLab artefacts."""
    db = SessionLocal()
    try:
        resp = await client.get(
            f"{GITLAB_URL}/api/v4/projects/{project_id}/jobs/{job_id}/artifacts/dependency-check-report.json"
        )
        if not resp.is_success:
            return
        report = resp.json()
        for dep in report.get("dependencies", []):
            for vuln in dep.get("vulnerabilities", []):
                cve = vuln.get("name", f"OWASP-{uuid.uuid4().hex[:8]}")
                cvss = (vuln.get("cvssv3", {}).get("baseScore")
                        or vuln.get("cvssv2", {}).get("score", 0.0))
                severity = _cvss_to_severity(cvss)
                existing = db.query(FindingModel).filter(
                    FindingModel.finding_id == cve
                ).first()
                if not existing:
                    f = FindingModel(
                        finding_id=cve,
                        title=f"{cve} — {dep.get('fileName', '')}",
                        description=vuln.get("description", ""),
                        severity=severity,
                        scan_type="owasp",
                        component=dep.get("fileName", ""),
                        cvss_score=cvss,
                        pipeline_id=str(pipeline_id),
                    )
                    db.add(f)
        db.commit()
    finally:
        db.close()


async def _ingest_trivy(client, project_id, job_id, pipeline_id):
    """Parse Trivy JSON report from GitLab artefacts."""
    db = SessionLocal()
    try:
        resp = await client.get(
            f"{GITLAB_URL}/api/v4/projects/{project_id}/jobs/{job_id}/artifacts/trivy-report.json"
        )
        if not resp.is_success:
            return
        report = resp.json()
        for result in report.get("Results", []):
            for vuln in result.get("Vulnerabilities", []) or []:
                vid = vuln.get("VulnerabilityID", f"TRIVY-{uuid.uuid4().hex[:8]}")
                severity = vuln.get("Severity", "MEDIUM").upper()
                existing = db.query(FindingModel).filter(
                    FindingModel.finding_id == vid
                ).first()
                if not existing:
                    f = FindingModel(
                        finding_id=vid,
                        title=f"{vid} — {vuln.get('PkgName', '')}",
                        description=vuln.get("Description", ""),
                        severity=severity if severity in ("CRITICAL","HIGH","MEDIUM","LOW") else "MEDIUM",
                        scan_type="container",
                        component=f"{vuln.get('PkgName','')} {vuln.get('InstalledVersion','')}",
                        pipeline_id=str(pipeline_id),
                    )
                    db.add(f)
        db.commit()
    finally:
        db.close()


async def _ingest_spotbugs(client, project_id, job_id, pipeline_id):
    """Parse SpotBugs XML via GitLab artefact download."""
    import xml.etree.ElementTree as ET
    db = SessionLocal()
    try:
        resp = await client.get(
            f"{GITLAB_URL}/api/v4/projects/{project_id}/jobs/{job_id}/artifacts/target/spotbugsXml.xml"
        )
        if not resp.is_success:
            return
        root = ET.fromstring(resp.text)
        priority_map = {"1": "CRITICAL", "2": "HIGH", "3": "MEDIUM", "4": "LOW"}
        for bug in root.findall(".//BugInstance"):
            bug_type = bug.get("type", "SAST-UNKNOWN")
            priority  = bug.get("priority", "3")
            severity  = priority_map.get(priority, "MEDIUM")
            src_line  = bug.find(".//SourceLine")
            file_path = src_line.get("sourcepath", "") if src_line is not None else ""
            line      = src_line.get("start", "") if src_line is not None else ""
            fid = f"{bug_type}-{file_path}-{line}"
            existing = db.query(FindingModel).filter(
                FindingModel.finding_id == fid
            ).first()
            if not existing:
                f = FindingModel(
                    finding_id=fid,
                    title=bug_type.replace("_", " ").title(),
                    description=f"SpotBugs rule: {bug_type}",
                    severity=severity,
                    scan_type="sast",
                    component=f"{file_path}:{line}",
                    file_path=file_path,
                    pipeline_id=str(pipeline_id),
                )
                db.add(f)
        db.commit()
    finally:
        db.close()


async def _process_sonar(project_key: str):
    """Polls SonarQube REST API for vulnerabilities and stores findings."""
    if not SONAR_TOKEN:
        return
    db = SessionLocal()
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.get(
                f"{SONAR_URL}/api/issues/search",
                params={
                    "componentKeys": project_key,
                    "types": "VULNERABILITY,SECURITY_HOTSPOT",
                    "resolved": "false",
                    "ps": 500,
                },
                headers={"Authorization": f"Bearer {SONAR_TOKEN}"},
            )
            if not resp.is_success:
                return
            for issue in resp.json().get("issues", []):
                fid = issue.get("key")
                existing = db.query(FindingModel).filter(
                    FindingModel.finding_id == fid
                ).first()
                if not existing:
                    sev_map = {"BLOCKER":"CRITICAL","CRITICAL":"CRITICAL",
                               "MAJOR":"HIGH","MINOR":"MEDIUM","INFO":"LOW"}
                    f = FindingModel(
                        finding_id=fid,
                        title=issue.get("message", "SonarQube issue"),
                        description=f"Rule: {issue.get('rule')} — Effort: {issue.get('effort','')}",
                        severity=sev_map.get(issue.get("severity","MINOR"), "MEDIUM"),
                        scan_type="sonar",
                        component=issue.get("component",""),
                        file_path=issue.get("component",""),
                    )
                    db.add(f)
            db.commit()
    finally:
        db.close()


async def _auto_create_incident(finding_id: str, db_arg):
    """Auto-creates an incident for a critical/high finding."""
    db = SessionLocal()
    try:
        f = db.query(FindingModel).filter(
            FindingModel.finding_id == finding_id
        ).first()
        if not f or f.incident_id:
            return
        seq = db.query(IncidentModel).count() + 1
        incident_id = f"INC-{seq:04d}"
        now_iso = datetime.now(timezone.utc).isoformat()
        inc = IncidentModel(
            incident_id=incident_id,
            title=f.title,
            description=f.description,
            severity=f.severity,
            scan_type=f.scan_type,
            finding_ids=json.dumps([finding_id]),
            timeline=json.dumps([
                {"time": now_iso,
                 "event": f"Auto-created from finding {finding_id}"}
            ]),
        )
        db.add(inc)
        f.incident_id = incident_id
        f.status = "triaging"
        db.commit()

        await _dispatch_integrations(incident_id, True, True, True)
    finally:
        db.close()


# ── Utility ───────────────────────────────────────────────────────────────────

def _cvss_to_severity(score: float) -> str:
    if score >= 9.0: return "CRITICAL"
    if score >= 7.0: return "HIGH"
    if score >= 4.0: return "MEDIUM"
    return "LOW"


def _append_timeline(inc: IncidentModel, event: str):
    tl = json.loads(inc.timeline or "[]")
    tl.append({"time": datetime.now(timezone.utc).isoformat(), "event": event})
    inc.timeline = json.dumps(tl)


def _build_rca_content(inc: IncidentModel) -> str:
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return f"""# RCA — {inc.incident_id}

## Incident Summary

| Field | Value |
|---|---|
| **Incident ID** | {inc.incident_id} |
| **Severity** | {inc.severity} |
| **Scan Type** | {inc.scan_type} |
| **Plane Issue** | {inc.plane_issue or 'Pending'} |
| **Detected** | {date_str} |

## Description

{inc.description}

## Timeline

{_format_timeline(inc.timeline)}

## Root Cause

> To be completed by the assigned engineer.

## Action Items

- [ ] Investigate and confirm affected scope
- [ ] Apply fix / upgrade dependency
- [ ] Re-run pipeline to confirm resolution
- [ ] Update this page with resolution details

## Prevention

> Describe steps taken to prevent recurrence.
"""


def _format_timeline(timeline_json: str) -> str:
    try:
        entries = json.loads(timeline_json)
        return "\n".join(f"- **{e['time'][:19].replace('T',' ')}** — {e['event']}"
                         for e in entries)
    except Exception:
        return ""


def _finding_dict(f: FindingModel) -> dict:
    return {
        "id": f.id, "finding_id": f.finding_id, "title": f.title,
        "description": f.description, "severity": f.severity,
        "scan_type": f.scan_type, "component": f.component,
        "file_path": f.file_path, "cvss_score": f.cvss_score,
        "pipeline_id": f.pipeline_id, "project_name": f.project_name,
        "status": f.status, "incident_id": f.incident_id,
        "plane_issue": f.plane_issue,
        "created_at": f.created_at.isoformat() if f.created_at else None,
    }


def _incident_dict(i: IncidentModel) -> dict:
    return {
        "id": i.id, "incident_id": i.incident_id, "title": i.title,
        "description": i.description, "severity": i.severity,
        "scan_type": i.scan_type, "status": i.status,
        "assignee": i.assignee, "plane_issue": i.plane_issue,
        "wikijs_page": i.wikijs_page, "mm_notified": i.mm_notified,
        "finding_ids": json.loads(i.finding_ids or "[]"),
        "timeline": json.loads(i.timeline or "[]"),
        "created_at": i.created_at.isoformat() if i.created_at else None,
        "updated_at": i.updated_at.isoformat() if i.updated_at else None,
    }

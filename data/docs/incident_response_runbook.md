# Quillmere Systems – Incident Response Runbook

Document owner: IT & Security | Version 3.2 | Effective: 1 April 2026 | Classification: Confidential – IT staff and Management only
Note: Quillmere Systems is a fictional company. This document was created for an academic RAG demo.

## 1. Purpose

This runbook describes how Quillmere Systems detects, handles and learns from IT and security incidents that affect our platform, our customers or our data.

## 2. Severity Levels

| Severity | Description | First response time |
|---|---|---|
| SEV1 | Full platform outage, or a confirmed data breach | 15 minutes |
| SEV2 | Major feature unavailable for many customers | 1 hour |
| SEV3 | Minor feature degraded; a workaround exists | 4 hours |
| SEV4 | Cosmetic issue or a single-user problem | Next business day |

## 3. On-Call

- The on-call rotation changes **every Monday at 10:00**.
- Each rotation has a primary and a secondary on-call engineer.
- The on-call engineer must acknowledge a page within **5 minutes**. If the primary does not acknowledge, the page escalates to the secondary after 10 minutes.

## 4. Roles During an Incident

- **Incident Commander (IC):** leads the response, makes decisions and assigns tasks. For SEV1 and SEV2 the IC is the on-call engineering manager.
- **Communications Lead:** updates the status page and internal stakeholders.
- **Subject Matter Experts:** engineers who investigate and fix the problem.

## 5. Response Steps

1. **Detect:** an alert, a customer ticket or an employee report.
2. **Triage:** assign a severity level and open a channel named `#inc-YYYYMMDD-short-name` in Slack.
3. **Contain:** stop the impact from spreading (for example, roll back a release, block an IP address, disable a compromised account).
4. **Eradicate:** remove the root cause.
5. **Recover:** restore normal service and monitor closely for 24 hours.
6. **Postmortem:** write a blameless postmortem.

## 6. Communication

- For SEV1 and SEV2, the status page must be updated **within 30 minutes** and then **every 60 minutes** until the incident is resolved.
- The CTO is informed immediately about every SEV1.

## 7. Data Breaches

If personal data may have been exposed:
- Inform the **Data Protection Officer (DPO) within 24 hours** at dpo@quillmere.example.
- The DPO decides whether the authorities must be notified. Under KVKK and GDPR this must happen within **72 hours** of discovering the breach.
- Do not delete logs or evidence. Preserve affected systems for forensic analysis.

## 8. Postmortems

- A postmortem is required for every SEV1 and SEV2.
- It must be published **within 5 business days** after the incident.
- It includes a timeline, the root cause, impact, what went well, what went wrong, and action items with owners and due dates.
- Postmortems are blameless: we focus on systems and processes, not on individual people.

# Quillmere Systems – IT Security Policy

Document owner: IT & Security | Version 5.0 | Effective: 1 February 2026 | Classification: Confidential – IT staff and Management only
Note: Quillmere Systems is a fictional company. This document was created for an academic RAG demo.

## 1. Scope

This policy applies to all company systems, devices, cloud accounts and data. IT staff are responsible for enforcing it.

## 2. Passwords and Authentication

- Minimum password length: **14 characters**.
- **Multi-factor authentication (MFA) is mandatory** for email, VPN, the cloud console, the code repositories and PeopleHub.
- Passwords are **not rotated on a schedule**; they are changed immediately if a compromise is suspected.
- All employees must use the company-approved password manager.
- **Administrator accounts are separate** from normal user accounts and may only be used for administrative tasks.

## 3. Devices

- All laptops must use full-disk encryption (**BitLocker** on Windows, **FileVault** on macOS).
- Screens lock automatically after **5 minutes** of inactivity.
- **USB storage devices are blocked** by default. Exceptions require approval from the Security team.
- A lost or stolen device must be reported to security@quillmere.example **within 1 hour**. IT will remotely wipe the device.

## 4. Patch Management

- **Critical** security patches must be installed within **72 hours** of release.
- Other security patches must be installed within **14 days**.
- Servers that cannot be patched in time must be isolated, and the exception must be documented.

## 5. Data Classification

| Class | Examples | Rules |
|---|---|---|
| Public | Marketing website, press releases | No restrictions |
| Internal | Policies, internal wiki | Employees only |
| Confidential | Salary data, customer contracts, budgets | Need-to-know access; encrypted in transit and at rest |
| Restricted | Customer personal data, credentials, encryption keys | Strictly limited; access is logged and reviewed |

## 6. Access Management

- Access is granted based on the principle of **least privilege**.
- **Access reviews are performed quarterly** by system owners together with IT.
- When an employee leaves the company, all accounts are disabled **on the last working day before 18:00**.

## 7. Network

- Remote access to internal systems is allowed only through the company VPN.
- The guest Wi-Fi network is isolated from the corporate network.
- Production systems can be accessed only through the bastion host, with MFA.

## 8. Phishing and Security Awareness

- Use the **"Report Phishing" button** in the mail client to report suspicious emails.
- The Security team runs a phishing simulation every quarter.
- Information Security Awareness training is mandatory every year.

## 9. Logging

Security logs are kept for **12 months** in the central logging platform and cannot be deleted by system administrators.

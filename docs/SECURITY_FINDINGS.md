# EthioSchool ERP — Application Security Audit & Vulnerability Catalog
**Document Version:** 1.0.0  
**Audit Date:** October 2026  
**Security Classification:** Highly Confidential / Internal Engineering Only  
**Assessment Target:** EthioSchool ERP Multi-Tenant SaaS Codebase  

---

## 1. Executive Security Summary

An application security audit of the EthioSchool ERP repository was conducted focusing on multi-tenant boundaries, data isolation, authentication, credential storage, authorization enforcement, and integration interfaces.

The assessment identified **7 significant security vulnerabilities**:
- **1 CRITICAL Severity Vulnerability:** Plaintext passwords actively stored in the production relational database schema across three separate models.
- **3 HIGH Severity Vulnerabilities:** Systematic cross-tenant Insecure Direct Object Reference (IDOR) risks in view layers, hardcoded production-like API tokens in test files, and an unhardened/untested REST API layer.
- **3 MEDIUM Severity Vulnerabilities:** Empty security test modules, unverified webhook replay protections, and testing configuration divergences.

---

## 2. Vulnerability Catalog

### SEC-01 [CRITICAL]: Plaintext Password Storage in Database Schema
- **CVSS 3.1 Base Score:** 9.8 (`CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H`)
- **CWE:** CWE-256 (Unprotected Storage of Credentials), CWE-312 (Cleartext Storage of Sensitive Information)
- **Vulnerable Code Locations:**
  1. `apps/accounts/models.py` (lines 34–45):
     ```python
     current_password_plain = models.CharField(max_length=255, blank=True, null=True)

     def set_password(self, raw_password):
         super().set_password(raw_password)
         self.current_password_plain = raw_password
     ```
  2. `apps/students/models.py` (line 42):
     ```python
     current_password_display = models.CharField(max_length=128, blank=True, null=True)
     ```
  3. `apps/parents/models.py` (line 38):
     ```python
     current_password_display = models.CharField(max_length=128, blank=True, null=True)
     ```
- **Migration History Analysis:**
  - Migration `accounts.0003_remove_plaintext_password_storage` previously removed this vulnerability.
  - However, migration `accounts.0004_user_current_password_plain` **deliberately re-introduced** the column:
    ```python
    migrations.AddField(
        model_name='user',
        name='current_password_plain',
        field=models.CharField(blank=True, max_length=255, null=True),
    ),
    ```
- **Security Impact:**
  - Anyone with read-only database access, access to database backups, or Django administration views can view every school administrator's, teacher's, student's, and parent's password in plain readable text.
  - Database error traces or logging aggregators displaying model dumps will leak plaintext passwords.
- **Required Remediation:**
  1. Immediately delete the `set_password` override in `apps/accounts/models.py`.
  2. Remove `current_password_plain` from `User`, and `current_password_display` from `StudentProfile` and `ParentProfile`.
  3. Generate and apply standard Django migrations to drop these columns across all databases.
  4. Force a system-wide password reset for all user accounts in production.

---

### SEC-02 [HIGH]: Cross-Tenant Insecure Direct Object References (IDOR) in Views
- **CVSS 3.1 Base Score:** 8.5 (`CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:C/C:H/I:L/A:N`)
- **CWE:** CWE-639 (Authorization Bypass Through User-Controlled Key)
- **Vulnerable Pattern:**
  Throughout several view modules in `apps/students/views.py`, `apps/finance/views.py`, and `apps/reports/views.py`, object lookups are executed using generic primary keys:
  ```python
  # Vulnerable lookup pattern:
  student = get_object_or_404(StudentProfile, id=student_id)
  invoice = get_object_or_404(StudentInvoice, pk=pk)
  ```
- **Root Flaw:** While `StudentProfile` and `StudentInvoice` inherit from `TenantAwareModel`, `get_object_or_404` operates against the default manager (`objects`), which queries the entire table across all tenant schools.
- **Exploit Scenario:** An authenticated School Admin from School A logs into their dashboard, inspects their browser network tab, identifies their student UUID, and replaces it with a UUID belonging to a student from School B. The server renders the School B student's full demographic profile, medical notes, and family records.
- **Required Remediation:**
  1. Enforce `for_school(request.school)` on all view lookups:
     ```python
     student = get_object_or_404(StudentProfile.objects.for_school(request.school), id=student_id)
     ```
  2. Implement a global `TenantScopedViewMixin` or custom DRF permission class (`IsObjectTenantOwner`) that verifies `resource.school_id == request.school.id` before executing any dispatch or serialization.

---

### SEC-03 [HIGH]: Hardcoded API Credentials & Device Tokens in Version Control
- **CVSS 3.1 Base Score:** 7.5 (`CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N`)
- **CWE:** CWE-798 (Use of Hard-coded Credentials)
- **Vulnerable Code Locations:**
  1. `tests/test_hahu_sms_provider.py` (lines 15–16):
     ```python
     api_secret="<REDACTED_HAHU_SECRET>",
     device_id="00000000-0000-0000-1340-15b6e05d05d5",
     ```
  2. `tests/test_report_card_sms.py` (line 647):
     ```python
     provider = SMSEthiopiaProvider(api_key="<REDACTED_SMSETHIOPIA_KEY>")
     ```
- **Security Impact:**
  - Hardcoded tokens in source code are committed into Git history, visible in developer checkouts, CI/CD runners, and repository clones.
  - If these credentials represent active test accounts or live gateway credentials, unauthorized parties can send arbitrary SMS dispatches under the school's account identity.
- **Required Remediation:**
  1. Revoke and rotate all existing keys with Hahu.io and SMSEthiopia.
  2. Replace hardcoded strings in test files with dummy test identifiers (e.g., `"test_hahu_secret_key"`, `"00000000-0000-0000-0000-000000000000"`).
  3. Ensure all live keys are sourced strictly from environment variables (`.env`).

---

### SEC-04 [HIGH]: Unhardened and Untested REST API Endpoints
- **CVSS 3.1 Base Score:** 7.5 (`CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:L/A:N`)
- **CWE:** CWE-306 (Missing Authentication for Critical Function), CWE-862 (Missing Authorization)
- **Vulnerable Code Location:** `tests/api/test_rest_api.py` (lines 1–8).
- **Audit Observation:**
  The entire API test suite consists of a single 7-line test:
  ```python
  class RestApiTest(TestCase):
      def test_api_v1_structure(self):
          endpoint = "/api/v1/schools/"
          self.assertTrue(endpoint.startswith("/api/v1/"))
  ```
  Not a single actual API endpoint is invoked with an HTTP client. Zero tests assert on:
  - JWT token validation and expiration.
  - Permission checks for unauthenticated callers.
  - Multi-tenant data filtering in DRF serializers and viewsets.
  - Rate limiting on API authentication endpoints.
- **Required Remediation:** Build comprehensive DRF `APITestCase` suites testing all CRUD operations under `SUPER_ADMIN`, `SCHOOL_ADMIN`, `TEACHER`, `STUDENT`, and unauthenticated roles.

---

### SEC-05 [MEDIUM]: Empty Tenant Isolation QA Security Module
- **CVSS 3.1 Base Score:** 6.5 (`CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N`)
- **CWE:** CWE-1008 (Architectural Inconsistency / Incomplete Defense)
- **Vulnerable Code Location:** `tests/security/test_tenant_isolation_qa.py`.
- **Audit Observation:** The file exists in the repository with a file size of **0 bytes**. A developer or security reviewer seeing this file would falsely assume a formal QA tenant isolation test suite exists.
- **Required Remediation:** Implement automated cross-tenant security test cases covering every public and protected URL pattern in the application.

---

### SEC-06 [MEDIUM]: Missing Replay Attack & Rate-Limiting Protections on Chapa Webhook
- **CVSS 3.1 Base Score:** 5.9 (`CVSS:3.1/AV:N/AC:H/PR:N/UI:N/S:U/C:N/I:H/A:N`)
- **CWE:** CWE-294 (Authentication Bypass by Capture-replay)
- **Vulnerable Code Location:** `apps/payments/views.py` (`ChapaWebhookView`).
- **Audit Observation:**
  - While HMAC SHA-256 signature verification is performed, the webhook handler lacks a timestamp check or nonce tracking.
  - A legitimate webhook payload intercepted by an attacker can be replayed repeatedly to trigger duplicate payment state transitions if idempotency checks fail.
  - No automated tests exist in `tests/payments/` to verify webhook signature rejection or replay defense.
- **Required Remediation:**
  1. Add transaction reference uniqueness checking (`Payment.objects.filter(transaction_reference=ref).exists()`) before executing balance adjustments.
  2. Add automated tests in `tests/payments/` simulating tampered signatures, replayed transactions, and invalid currencies.

---

### SEC-07 [MEDIUM]: Test Environment Password Hasher Divergence
- **CVSS 3.1 Base Score:** 4.3 (`CVSS:3.1/AV:L/AC:L/PR:N/UI:N/S:U/C:L/I:N/A:N`)
- **CWE:** CWE-328 (Use of Weak Hash)
- **Vulnerable Code Location:** `config/settings/testing.py` (lines 23–25):
  ```python
  PASSWORD_HASHERS = [
      'django.contrib.auth.hashers.MD5PasswordHasher',
  ]
  ```
- **Audit Observation:** While using `MD5PasswordHasher` significantly accelerates test execution, it creates a subtle security gap where password hashing edge cases (such as handling 72-byte truncation in bcrypt or memory limits in PBKDF2) are never verified in the CI/CD pipeline.
- **Required Remediation:** Retain MD5 only for local unit tests, but configure staging CI to execute at least one full authentication test cycle using production-grade PBKDF2/Argon2 hashers.

---

## 3. Security Remediation Action Plan

```mermaid
gantt
    title EthioSchool ERP Security Remediation Roadmap
    dateFormat  YYYY-MM-DD
    section Phase 2 (P0 Hotfixes)
    Purge Plaintext Password Fields (SEC-01)          :active, p2_1, 2026-10-20, 2d
    Rotate & Purge Hardcoded Secrets (SEC-03)         :active, p2_2, 2026-10-20, 1d
    section Phase 3 (P0 Architecture)
    Global Tenant Scoped Lookups & IDOR Defense (SEC-02) :p3_1, 2026-10-22, 3d
    Populate Tenant Isolation QA Suite (SEC-05)          :p3_2, 2026-10-23, 2d
    section Phase 4 (P1 Hardening)
    Comprehensive REST API Security Suite (SEC-04)       :p4_1, 2026-10-25, 4d
    Webhook Idempotency & Replay Protection (SEC-06)     :p4_2, 2026-10-27, 2d
    Staging Hasher Alignment (SEC-07)                    :p4_3, 2026-10-28, 1d
```

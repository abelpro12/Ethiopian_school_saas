# EthioSchool ERP — Comprehensive QA & Test Architecture Audit
**Document Version:** 1.0.0  
**Audit Date:** October 2026  
**Auditor Role:** Senior Django QA Engineer, Application Security Engineer & Test Automation Architect  
**Project:** EthioSchool ERP (Multi-Tenant School Management SaaS)  
**Repository Branch:** `main` (Ahead of `origin/main` by 41 commits)  
**Status:** Audit Completed — Awaiting Architecture & QA Sign-Off

---

## 1. Executive Summary

EthioSchool ERP is a Django-based multi-tenant Software-as-a-Service (SaaS) platform tailored for primary and secondary educational institutions in Ethiopia. The platform manages core institutional operations, including student registration, academic calendar management (supporting both Ethiopian and Gregorian calendars), attendance tracking, assessments, grade calculations, student rankings, report card generation with Amharic typography, fee invoicing, and local payment integration (Chapa), as well as multi-channel parent communication (Hahu.io SMS, SMSEthiopia, AfroMessage, Telegram Bot, and Email).

This audit was conducted by inspecting the active codebase, executing the test suites under multiple runners (`pytest` and `django manage.py test`), reviewing database migrations across all 32 modular applications, auditing external service integrations, and evaluating the repository against **12 core testing disciplines**.

### Key Audit Findings
1. **Test Suite Baseline:**
   - **Pytest:** 232 tests collected; **230 passed**, **1 failed** (`tests/test_hahu_sms_provider.py`), **1 skipped** (`tests/e2e/test_core_workflows.py`). Runtime: **79.50s**.
   - **Django Test Runner (`manage.py test`):** 214 tests run; **213 passed**, **1 failed** (`tests.test_hahu_sms_provider`). Runtime: **484.06s**.
2. **Architecture Duality Uncovered:**
   - The test suite exhibits a severe architectural dichotomy: **30+ large, comprehensive ORM/service-level test files** (over 8,000 lines of test code) reside directly in the root of `tests/`, while the modular subdirectories (`tests/api/`, `tests/integration/`, `tests/security/`, `tests/payments/`, `tests/workflows/`) contain placeholder stubs, empty 0-byte files, or trivial single-assert mockups.
3. **Critical Vulnerabilities Discovered:**
   - **CRITICAL:** Plaintext passwords stored in the database on user accounts and student/parent profiles (`accounts_user.current_password_plain`, `StudentProfile.current_password_display`, `ParentProfile.current_password_display`).
   - **HIGH:** High cross-tenant IDOR exposure in web views and REST APIs where queries fetch objects by primary key without scoping to `request.school`.
   - **HIGH:** Hardcoded live/realistic API keys and device credentials committed directly into test files.
   - **HIGH:** Total absence of concurrency and race condition protections for grade submissions, seat enrollment, and payment webhooks.
   - **HIGH:** Zero automated backup restoration or disaster recovery verification tests.

---

## 2. Actual Project Architecture Discovered

### 2.1 Technology Stack & Versions
- **Python Version:** 3.11.0 (64-bit on Windows, targeting Ubuntu in CI)
- **Django Version:** 5.2.17
- **Database Architecture:**
  - **Development:** SQLite (`db.sqlite3` in project root)
  - **Testing:** In-memory SQLite (`:memory:`) via `config.settings.testing`
  - **Production Target:** PostgreSQL 15 via `psycopg2-binary` (configured via `DATABASE_URL` in `config.settings.production`)
- **Key Python Dependencies:**
  - `djangorestframework` (3.15.2) + `djangorestframework-simplejwt` (5.3.1)
  - `django-axes` (6.5.2) for brute-force login throttling
  - `django-dbbackup` (4.2.1) for automated database dumps
  - `celery` (5.4.0) + `redis` (5.2.1) for asynchronous task queues
  - `reportlab` (4.4.4) + `qrcode` (8.0) for PDF report card and verification token generation
  - `google-genai` (1.61.0) / `google-generativeai` (0.8.4) for discipline hair grooming compliance verification
  - `ethiopian-date` (0.2.0) for Ethiopian Calendar arithmetic
  - `requests` (2.32.3) for Chapa, Hahu.io, SMSEthiopia, and AfroMessage HTTP clients

### 2.2 Application Structure
The application is organized into 32 modular Django apps located in `apps/`:
```
apps/
├── academics/             # Academic years, periods, grades, streams, sections, subjects, timetables
├── accounts/              # Custom User model, authentication, roles, profile management
├── admin/                 # Custom Django admin customizations
├── api/                   # REST API routing, serializers, and public interfaces
├── assessments/          # Continuous assessments, mark entries, mark locking
├── attendance/           # Daily, period, and staff attendance tracking
├── audit/                # Comprehensive activity and login audit logging
├── communication/        # Announcements, parent meetings, SMS templates, SMS logs
├── discipline/           # Incident records, hair grooming AI vision scanner, detention
├── documents/            # School document repository with extension validation
├── enrollment/           # Student admission, section enrollment, status history
├── examinations/         # Online exams, question banks, student exam submissions
├── finance/              # Fee categories, fee structures, invoices, payments, discounts
├── grading/              # Grade scales, GPA calculations, remark rules
├── homework/             # Assignments, student submissions, teacher grading
├── hr/                   # Staff profiles, contracts, payroll records
├── library/              # Books, catalog, borrowing and return tracking
├── messaging/            # Internal school communication threads
├── parents/              # Parent profiles, student-guardian relationships
├── payments/             # Chapa gateway integration, payment webhooks, verification
├── platform_management/  # Super admin SaaS tenant controls, school provisioning, health
├── rankings/             # Class, section, and stream student ranking engine
├── reports/              # PDF report cards, transcripts, demographic summaries
├── schools/              # Public school portal, news, galleries, contact forms
├── students/             # Student profiles, ID generators, clearances, demographics
├── subscriptions/        # SaaS subscription plans, billing cycles, tenant licensing
├── support/              # Tenant support ticket system
├── teachers/             # Teacher profiles, workload allocations, leave applications
├── tenants/              # Tenant base models (School, TenantAwareModel, TenantMiddleware)
├── timetable/            # Automated timetable scheduler and conflict resolver
└── video_calls/          # Virtual classroom and meeting sessions
```

### 2.3 Tenancy & Isolation Architecture
- **Tenancy Model:** Row-Level Multi-Tenancy. All tenant-scoped models inherit from `TenantAwareModel` (`apps.tenants.models.TenantAwareModel`), which enforces a foreign key to `tenants.School`.
- **Query Isolation:** `TenantManager` provides `for_school(school)` filtering.
- **Request Context Resolution:** `TenantMiddleware` (`apps.tenants.middleware.TenantMiddleware`) resolves the active tenant using the following precedence:
  1. Header: `X-School-ID` (used by API clients)
  2. Authenticated user's associated `user.school`
  3. Subdomain extracted from `request.get_host()`
- **Tenancy Boundary Flaws:**
  - The middleware attaches `request.school`, but standard Django class-based and function-based views do not automatically enforce `objects.for_school(request.school)`. Several views directly execute `Model.objects.get(id=pk)`, allowing cross-tenant object ID manipulation if primary keys are known or guessed.
  - Background Celery tasks do not execute with `TenantMiddleware` active, requiring manual tenant passing that is inconsistently applied across background jobs.

### 2.4 Authentication, Roles & Permissions
- **User Model:** `apps.accounts.models.User` (subclasses `AbstractUser`, uses UUID primary key).
- **Defined User Roles (`UserRole`):**
  1. `SUPER_ADMIN` (Platform operator; cross-tenant SaaS oversight)
  2. `SCHOOL_ADMIN` (School principal/director; administrative tenant control)
  3. `PRINCIPAL` (Academic head; curriculum and staff supervisor)
  4. `REGISTRAR` (Student admissions, enrollment, demographics)
  5. `ACCOUNTANT` (Finance, invoicing, fee collection, fee discounts)
  6. `HR_MANAGER` (Staff records, attendance, payroll)
  7. `LIBRARIAN` (Book inventory, loans)
  8. `TEACHER` (Section assignments, attendance marking, score entry)
  9. `STUDENT` (View grades, assignments, report cards)
  10. `PARENT` (View child attendance, fee invoices, academic reports)
- **Role Enforcement:** Handled via decorators (`@role_required`, `@school_admin_required`), custom DRF permissions (`IsSchoolAdminUser`, `IsTeacherUser`), and model-level permission methods (`has_school_permission`).

### 2.5 Integrations & External Services
1. **Payment Gateway:** Chapa API (`https://api.chapa.co/v1/transaction/initialize`). Validated with SHA-256 HMAC webhook signature (`apps.payments.services.ChapaService`).
2. **SMS Gateways:**
   - `HahuSMSProvider`: Local Ethiopian Android Gateway (`https://hahu.io/api/send/sms`) using device-id and sim-slot routing.
   - `SMSEthiopiaProvider`: Direct SMS gateway API.
   - `AfroMessageSMSProvider`: Direct API token gateway.
   - `MockSMSProvider`: Fallback provider for tests and local simulation.
3. **AI Vision Service:** Google Gemini (`gemini-2.5-flash` via `google-genai` SDK) used in `apps.discipline.hair_ai_service.py` to analyze student haircut images against institutional dress code policies (fade, taper, uniform length).
4. **Report & Document Generation:** ReportLab for generating official PDF report cards, transcripts, student ID cards with QR codes, and clearance certificates.
5. **Backup System:** `django-dbbackup` configured to output database dumps to local storage or external media.

---

## 3. Baseline Test Suite Results

The baseline test suite was executed under both supported test runners without modifying any existing test logic.

### 3.1 Pytest Execution Baseline
- **Command:** `venv\Scripts\pytest -v tests/`
- **Configuration:** `pytest.ini` (`DJANGO_SETTINGS_MODULE = config.settings.testing`, `addopts = -p no:warnings`)
- **Execution Date:** October 19, 2026
- **Results Summary:**
  - **Total Items Collected:** 232
  - **Passed:** 230
  - **Failed:** 1
  - **Skipped:** 1
  - **Total Runtime:** 79.50 seconds

#### Failure Breakdown:
```
FAILED tests/test_hahu_sms_provider.py::HahuSMSProviderTests::test_notification_service_resolves_hahu_provider
AssertionError: <apps.notifications.services.MockSMSProvider object at 0x00000171261BAE90> is not an instance of <class 'apps.notifications.services.HahuSMSProvider'>
```
- **Root Cause:** In `apps/notifications/services.py`, `NotificationService.get_sms_provider()` evaluates:
  ```python
  if getattr(settings, 'TESTING', False) or 'test' in sys.argv or 'pytest' in sys.modules:
      return MockSMSProvider()
  ```
  When executed under `pytest`, `'pytest' in sys.modules` is unconditionally `True`, which short-circuits the method and returns `MockSMSProvider` even when the test method explicitly applies `@override_settings(TESTING=False)` and patches `sys.argv`.

#### Skipped Test Breakdown:
```
SKIPPED [1] tests/e2e/test_core_workflows.py:12: Playwright not installed. Run: pip install playwright && playwright install
```
- **Root Cause:** `playwright` is listed in `requirements/development.txt` but was not installed in the local virtual environment.

---

### 3.2 Django Test Runner Baseline
- **Command:** `venv\Scripts\python manage.py test`
- **Configuration:** `config.settings.development` (default via `manage.py`) creating SQLite in-memory test database
- **Execution Date:** October 19, 2026
- **Results Summary:**
  - **Total Tests Run:** 214
  - **Passed:** 213
  - **Failed:** 1
  - **Errors:** 0
  - **Total Runtime:** 484.064 seconds (8 minutes 4 seconds)

#### Failure Breakdown:
```
FAIL: test_notification_service_resolves_hahu_provider (tests.test_hahu_sms_provider.HahuSMSProviderTests.test_notification_service_resolves_hahu_provider)
AssertionError: <apps.notifications.services.MockSMSProvider object at 0x0000028036A16A10> is not an instance of <class 'apps.notifications.services.HahuSMSProvider'>
```
- **Note on Discrepancy (232 Pytest vs 214 Django Runner):**
  - Pytest discovers non-TestCase standalone test functions (such as parameterized tests in `tests/test_hair_check_ai.py` and `tests/test_ethiopian_calendar.py`) that the default `django.test.runner.DiscoverRunner` omits unless wrapped in `unittest.TestCase`.
  - Django test runner additionally discovered tests in `apps/audit/tests.py`, `apps/platform_management/tests.py`, and `apps/subscriptions/tests.py`.

---

## 4. Audit of All 12 Testing Areas

| # | Testing Discipline | Status | Test Coverage Summary | Critical Gaps & Missing Areas |
|---|---|---|---|---|
| 1 | **Unit Tests** | **PARTIAL** | Model representations, JWT auth claims, basic calendar arithmetic, isolated AI prompt formatting. | Services (`GradeService`, `RankingService`, `ChapaService`) lack isolated unit tests with boundary condition mocking. |
| 2 | **Integration Tests** | **PARTIAL** | Academic calendar rollover, staff leave approval, report card PDF generation, announcement creation. | Payment webhook replay verification, Celery async queue execution, multi-step transaction rollbacks. |
| 3 | **Regression Tests** | **MISSING** | No dedicated regression test suite, marker, or issue-linked test suites. | No tests guarding against previously resolved bugs; regressions in grading and SMS dispatch are unmonitored. |
| 4 | **End-to-End Tests** | **PARTIAL / BLOCKED** | 24-step master school workflow verified via Django ORM/Test Client. Browser-based Playwright E2E is BLOCKED. | Zero browser-level testing of student registration forms, fee collection UI, mark entry grids, or mobile responsive layouts. |
| 5 | **Multi-Tenant Isolation Tests** | **PARTIAL** | Basic queryset filtering tested with `for_school()`. School deletion isolation verified. | No view/API endpoint cross-tenant authorization tests. Cross-tenant IDOR attacks via URL tampering are completely untested. |
| 6 | **Security Tests** | **PARTIAL** | File upload extension validation (`.exe`, `.sh` blocked), file size limits, rate limiting via `django-axes`. | Critical security flaws in codebase: Plaintext passwords in database, hardcoded test secrets, unhardened REST API endpoints. |
| 7 | **Acceptance Tests** | **PARTIAL** | Programmatic verification of Ethiopian business rules (100% mark total, conduct grading, semester dates). | No user-story based acceptance testing (BDD), no registrar/accountant user workflow sign-off automation. |
| 8 | **CSV/Excel Import Tests** | **PARTIAL** | Basic CSV header and valid row validation in `tests/unit/test_bulk_import.py`. | No Excel (`.xlsx`) import tests, no duplicate detection tests, no atomic rollback tests on partial row failure. |
| 9 | **Performance & Load Tests** | **MISSING** | None. Zero Locust, k6, or benchmark scripts in repository. | Unknown throughput limits during peak morning attendance rush, mass report card PDF rendering, or fee deadline spikes. |
| 10 | **Backup & Recovery Tests** | **MISSING** | None. `django-dbbackup` installed, but no automated test verifies backup creation or recovery. | No test validates that a restored backup accurately recreates multi-tenant relationships without data corruption. |
| 11 | **Concurrency Tests** | **MISSING** | None. | No race-condition tests for simultaneous mark submissions, section capacity oversubscription, or duplicate webhook processing. |
| 12 | **Mutation Testing** | **MISSING** | None. No `mutmut` or `cosmic-ray` configured or executed. | Test suite effectiveness is unmeasured; tests may pass even if core business logic or security boundaries are mutated. |

---

### Detailed Findings by Testing Area

#### Area 1: Unit Tests
- **Status:** `PARTIAL`
- **Relevant Files:** `tests/unit/test_models.py`, `tests/unit/test_jwt_auth.py`, `tests/unit/test_messaging_notifications.py`, `tests/unit/test_online_examinations.py`, `tests/test_ethiopian_calendar.py`, `tests/test_hair_check_ai.py`, `tests/test_hahu_sms_provider.py`.
- **What is Actually Tested:**
  - `test_jwt_auth.py`: Token generation, refresh, claims structure (verifies `school_id` and `role` in JWT payload).
  - `test_online_examinations.py`: Question creation, option weighting, online exam submission calculations.
  - `test_ethiopian_calendar.py`: Basic conversions between Ethiopian Calendar (EC) and Gregorian Calendar (GC).
  - `test_hair_check_ai.py`: Gemini prompt structure, JSON response normalization, Amharic reason parsing.
  - `test_hahu_sms_provider.py`: Phone number normalization (`09...` -> `+2519...`).
- **Critical Missing Cases:**
  - `apps.grading.services.GradeService`: No pure unit tests for boundary grading conditions (e.g. 89.99% rounding, negative marks, missing assessment components, divide-by-zero on 0-weight components).
  - `apps.payments.services.ChapaService`: No unit tests for request payload construction, currency rounding, or network timeout handling.
  - `apps.reports.services`: No unit tests for Amharic font fallback and text wrapping.
- **Evidence:** `tests/unit/test_models.py` contains only 10 lines and a single assertion testing `str(school)`.

#### Area 2: Integration Tests
- **Status:** `PARTIAL`
- **Relevant Files:** `tests/integration/test_views.py`, `tests/test_academic_calendar_system.py`, `tests/test_semester_lifecycle_system.py`, `tests/test_staff_attendance_and_leave.py`, `tests/test_report_cards_and_transcripts.py`.
- **What is Actually Tested:**
  - Transitioning an academic period from `ACTIVE` to `CLOSED`.
  - Automatic rollover of enrolled students to next grade/section.
  - Staff leave request submission and approval by Principal.
  - PDF report card generation linking student marks, attendance, conduct, and teacher remarks.
- **Critical Missing Cases:**
  - `apps.payments`: Chapa webhook endpoint (`/payments/chapa/webhook/`) integration under valid and forged HMAC signatures.
  - Celery task integration: Verification that queued notifications and scheduled reminders execute cleanly when workers consume from Redis.
  - Database transaction atomicity: Verification that database errors during mark entry or fee recording roll back all child records.
- **Evidence:** `tests/integration/test_views.py` contains a single test `test_health_check_endpoint` that does not issue any HTTP request; it only calls `School.objects.create()`.

#### Area 3: Regression Tests
- **Status:** `MISSING`
- **Relevant Files:** None dedicated.
- **What is Actually Tested:** Ad-hoc bug fixes have been incorporated into feature tests (e.g., `test_school_deletion_security.py`), but without any formal classification.
- **Critical Missing Cases:**
  - No regression suite to prevent reoccurrence of known issues (e.g., plaintext password re-addition in migration 0004).
  - No `@pytest.mark.regression` marker configured in `pytest.ini`.
  - No automated test cases linked to closed issues or bug tickets.
- **Recommendation:** Establish `tests/regression/` with issue-keyed tests (e.g., `test_issue_104_gpa_rounding.py`).

#### Area 4: End-to-End (E2E) Tests
- **Status:** `PARTIAL / BLOCKED`
- **Relevant Files:** `tests/test_critical_e2e_workflow.py`, `tests/test_master_acceptance_workflow.py`, `tests/e2e/test_core_workflows.py`, `tests/workflows/test_e2e_student_lifecycle.py`.
- **What is Actually Tested:**
  - `tests/test_critical_e2e_workflow.py`: Executes a comprehensive **24-step master school workflow** using Django's test client and ORM (School provisioning -> Admin user -> Academic Year -> Grade/Stream/Section -> Teacher assignment -> Student admission -> Section enrollment -> Daily attendance -> Assessment component creation -> Mark submission -> Grade calculation -> Ranking calculation -> Invoicing -> Payment -> Document generation).
- **Critical Missing Cases & Blockers:**
  - `tests/e2e/test_core_workflows.py`: Playwright browser test is **SKIPPED** because `playwright` is not installed.
  - `tests/workflows/test_e2e_student_lifecycle.py`: 4-line stub that merely imports `CriticalEndToEndWorkflowTest`.
  - No browser-level validation of JavaScript-driven workflows (e.g., multi-subject mark entry table, bulk attendance toggle, haircut webcam capture).
- **Recommendation:** Install Playwright in CI/CD and create headful/headless browser suites for Registrar, Teacher, and Parent user journeys.

#### Area 5: Multi-Tenant Isolation Tests
- **Status:** `PARTIAL`
- **Relevant Files:** `tests/test_tenant_isolation.py`, `tests/test_tenant_isolation_security.py`, `tests/test_school_deletion_security.py`, `tests/security/test_tenant_isolation_qa.py` (0 bytes).
- **What is Actually Tested:**
  - `test_tenant_isolation.py`: Validates that `StudentProfile.objects.for_school(school_a)` excludes School B students. Validates that saving a `TenantAwareModel` without a school raises `ValueError`.
  - `test_tenant_isolation_security.py`: Validates isolation for Students, Invoices, and Announcements between School A and School B.
  - `test_school_deletion_security.py`: Validates that deleting School A does not delete School B records.
- **Critical Missing Cases:**
  - **HTTP View & API Isolation:** No test verifies that an authenticated user from School A receives a `403 Forbidden` or `404 Not Found` when requesting `/api/v1/students/<school_b_student_uuid>/` or `/finance/invoices/<school_b_invoice_uuid>/`.
  - **Header Spoofing:** No test verifies that supplying an arbitrary `X-School-ID: <target_school_id>` header from an authenticated non-super-admin user is rejected.
  - **Export & Search Leaks:** No test checks whether the student export CSV or global search bar can leak students from other schools.
  - **Background Worker Isolation:** No test ensures that Celery tasks processing records for School A cannot access or mutate School B records.
- **Evidence:** `tests/security/test_tenant_isolation_qa.py` is an empty 0-byte file.

#### Area 6: Security Tests
- **Status:** `PARTIAL`
- **Relevant Files:** `tests/test_tenant_isolation_security.py`, `tests/test_api_docs_and_throttling.py`, `tests/test_school_deletion_security.py`.
- **What is Actually Tested:**
  - File upload protection: `validate_file_upload()` blocks `.exe`, `.sh`, and files exceeding 10MB.
  - Brute-force protection: `django-axes` locks out accounts after excessive failed login attempts.
  - API documentation permission: Swagger/ReDoc restricted to authorized roles.
- **Critical Security Flaws Found in Active Codebase:**
  1. **CRITICAL:** `apps/accounts/models.py` defines `current_password_plain = models.CharField(max_length=255, blank=True, null=True)`. In `User.set_password(self, raw_password)`: `self.current_password_plain = raw_password`. Similarly, `StudentProfile` and `ParentProfile` contain `current_password_display`. Migration `0003_remove_plaintext_password_storage` was reversed by migration `0004_user_current_password_plain`!
  2. **HIGH:** Real/live API secrets hardcoded in test files (`tests/test_hahu_sms_provider.py` line 15: `"3c0ddcc92f951a2e65dc3d24076784c316170df7"`, `tests/test_report_card_sms.py` line 647: `"FITG9PJW63M4OLWDDKYE1IUG1XLVMOBDKF48H0EJ"`).
  3. **HIGH:** `tests/api/test_rest_api.py` is a 7-line stub checking `endpoint.startswith("/api/v1/")`. DRF views have no automated authorization matrix tests.
  4. **MEDIUM:** CI workflow `.github/workflows/security.yml` defines `bandit` and `safety`, but neither tool is installed locally in `venv`.
- **Recommendation:** Immediately purge plaintext password fields from all models and migrations; rotate any exposed API tokens; implement comprehensive OWASP Top 10 automated test suites.

#### Area 7: Acceptance Tests
- **Status:** `PARTIAL`
- **Relevant Files:** `tests/test_master_acceptance_workflow.py`.
- **What is Actually Tested:**
  - Validates Ethiopian Ministry of Education assessment weight compliance (Continuous Assessment + Final Exam = 100%).
  - Validates conduct grading system (A, B, C, D, F).
  - Validates student ranking resolution and tie-breaking logic.
  - Validates semester date boundaries conforming to the Ethiopian Calendar.
- **Critical Missing Cases:**
  - No Behavior-Driven Development (BDD) framework (e.g., `behave` or `pytest-bdd`) implementing Gherkin feature files for stakeholder-validated acceptance criteria.
  - No acceptance tests for tuition fee discount approvals, clearance issuance workflows, or withdrawal processing.
- **Recommendation:** Implement Gherkin feature files covering primary registrar and accountant acceptance criteria.

#### Area 8: CSV/Excel Migration & Import Tests
- **Status:** `PARTIAL`
- **Relevant Files:** `tests/unit/test_bulk_import.py`.
- **What is Actually Tested:**
  - Valid CSV parsing for student demographic fields.
  - Column header validation.
  - Error reporting on invalid row data.
- **Critical Missing Cases:**
  - Excel (`.xlsx` and `.xls`) workbook imports.
  - Duplicate student detection (matching on National ID, Student ID, or Full Name + Date of Birth).
  - Transaction atomicity: Ensuring that an error on row 99 of 100 rolls back rows 1–98 without leaving orphaned database records.
  - Amharic / Ge'ez character encoding handling (UTF-8 with BOM, CP1252 mis-encoding).
  - Legacy school data migration scripts.
- **Recommendation:** Build comprehensive import test suites testing transactional rollbacks, duplicate resolution, and Excel compatibility.

#### Area 9: Performance & Load Tests
- **Status:** `MISSING`
- **Relevant Files:** None.
- **What is Actually Tested:** Nothing.
- **Critical Missing Cases:**
  - Morning attendance rush: 50 teachers marking attendance for 2,500 students simultaneously.
  - Report card generation: End-of-semester batch rendering of 3,000 PDF report cards.
  - Bulk SMS dispatch queue throughput under Celery.
  - Database query profiling (N+1 query detection on grade lists, transcript tables, and invoices).
- **Recommendation:** Create Locust performance test scenarios targeting 500 concurrent users; integrate `django-silk` or `django-debug-toolbar` in staging for query count regression tests.

#### Area 10: Backup & Recovery Tests
- **Status:** `MISSING`
- **Relevant Files:** None (Documentation exists in `docs/OPERATIONS_BACKUP_RESTORE.md`, but zero automated tests).
- **What is Actually Tested:** Nothing.
- **Critical Missing Cases:**
  - Automated test verifying `python manage.py dbbackup` produces a valid, non-empty, decryptable archive.
  - Automated test verifying `python manage.py dbrestore` cleanly restores database state on a fresh database.
  - Multi-tenant data integrity check after restoration.
- **Recommendation:** Add a scheduled CI workflow or test script that runs a backup, restores it to a temporary database, and verifies record counts and foreign key integrity.

#### Area 11: Concurrency Tests
- **Status:** `MISSING`
- **Relevant Files:** None.
- **What is Actually Tested:** Nothing.
- **Critical Missing Cases:**
  - **Concurrent Mark Submission:** Multiple teachers or rapid double-submissions updating the same student mark concurrently without row-level locking (`select_for_update()`).
  - **Seat Allocation Overbooking:** Multiple registrars enrolling students into a section with 1 remaining seat (`Section.capacity = 45`).
  - **Payment Webhook Race Conditions:** Concurrent duplicate webhook posts from Chapa resulting in double payment records or invoice over-crediting.
- **Recommendation:** Implement multi-threaded test cases using Python's `concurrent.futures` to simulate race conditions against critical financial, grading, and enrollment endpoints.

#### Area 12: Mutation Testing
- **Status:** `MISSING`
- **Relevant Files:** None.
- **What is Actually Tested:** Nothing.
- **Critical Missing Cases:**
  - No mutation testing tool (`mutmut`) configured.
  - Vulnerability to "false confidence": High test pass count (230/232) masks the fact that critical logic gates (such as `<` vs `<=`, or inverted permission checks) may not be asserted by any test.
- **Recommendation:** Configure `mutmut` on core financial calculation and grading modules (`apps.grading.services`, `apps.finance.models`).

---

## 5. Five Highest-Priority Risks

### RISK 1 [CRITICAL]: Plaintext Password Storage in Application Database
- **Location:** `apps/accounts/models.py` (lines 34–45), `apps/students/models.py` (line 42), `apps/parents/models.py` (line 38).
- **Vulnerability:** The application actively stores unencrypted, plaintext passwords in `User.current_password_plain`, `StudentProfile.current_password_display`, and `ParentProfile.current_password_display`. Migration `0004_user_current_password_plain` deliberately re-added this field after it had been removed.
- **Exploit Scenario:** Any compromised read access to the database (SQL injection, leaked backup, compromised admin account, debug log leakage) immediately exposes every administrator, teacher, student, and parent password in cleartext.
- **Remediation Priority:** **P0 (Immediate Hotfix)**. Remove fields, drop columns via migration, and invalidate any plain password references in UI templates.

### RISK 2 [HIGH]: Cross-Tenant Insecure Direct Object References (IDOR)
- **Location:** Views across `apps/students/`, `apps/finance/`, `apps/assessments/`, and `apps/reports/`.
- **Vulnerability:** Standard views resolve objects via `get_object_or_404(Model, pk=pk)` or `Model.objects.get(id=pk)` without enforcing `school=request.school`. While models inherit from `TenantAwareModel`, the ORM does not automatically restrict lookups by primary key unless `objects.for_school(request.school)` is explicitly invoked.
- **Exploit Scenario:** An authenticated School Admin from School A replaces the student UUID in `/reports/transcripts/<uuid>/` or `/finance/invoices/<uuid>/` with a UUID belonging to School B, obtaining full transcripts, fee records, or demographic details of another school's students.
- **Remediation Priority:** **P0 (Critical Architecture Fix)**. Implement a global base view mixin / DRF permission ensuring all view lookups automatically scope to `request.school`.

### RISK 3 [HIGH]: Hardcoded Credentials & Sensitive Tokens in Test Modules
- **Location:** `tests/test_hahu_sms_provider.py` (line 15), `tests/test_report_card_sms.py` (line 647).
- **Vulnerability:** Real-format API tokens, device identifiers, and provider secrets are committed directly into version control.
- **Exploit Scenario:** Anyone with repository read access (developers, CI logs, audit copies) can extract active SMS credentials to send unauthorized messages or drain client SMS account balances.
- **Remediation Priority:** **P1 (Security Hardening)**. Replace all hardcoded credentials in tests with environment-driven variables or explicit mock dummy values (e.g. `mock-device-id-xxxx`). Rotate existing live provider credentials.

### RISK 4 [HIGH]: Race Conditions and Lack of Concurrency Controls in Financial and Grading Operations
- **Location:** `apps/finance/services.py`, `apps/assessments/views.py`, `apps/enrollment/services.py`.
- **Vulnerability:** Operations that modify balances, finalize marks, or allocate classroom seats do not utilize database row locking (`select_for_update()`) or atomic checks.
- **Exploit Scenario:**
  1. A network retry or concurrent duplicate webhook from Chapa creates two identical `Payment` entries against one invoice.
  2. Two registrars simultaneously enroll students into a section at capacity 44/45, resulting in 46 enrolled students.
  3. A teacher and department head submit grade adjustments simultaneously, resulting in inconsistent GPA and ranking records.
- **Remediation Priority:** **P1 (Data Integrity)**. Wrap financial transactions and seat allocations in `transaction.atomic()` with `select_for_update()`.

### RISK 5 [HIGH]: Missing Disaster Recovery, Automated Backup Rehearsal, and Multi-Tenant Migration Safety
- **Location:** Operations, deployment configurations, and migration pipelines.
- **Vulnerability:** All schools share a single relational database schema (row-level tenancy). If a migration fails or data corruption occurs, all tenant schools are simultaneously impacted. Zero automated tests exist to verify that `django-dbbackup` dumps can be restored without foreign key constraint errors or orphaned records.
- **Exploit Scenario:** A failed schema migration or accidental table truncation in production causes system downtime; the operations team attempts to restore from a backup only to find the dump has corrupted UTF-8 encodings or missing sequences, resulting in permanent school record loss.
- **Remediation Priority:** **P1 (Operations & Reliability)**. Create an automated backup verification pipeline that dumps, restores, and validates data integrity on a weekly schedule.

---

## 6. Environment Blockers & Missing Dependencies

The following dependencies are missing or misconfigured in the active development/test environment:

1. **`playwright` & Browser Binaries:** Listed in `requirements/development.txt` but not installed in the virtual environment. Skips `tests/e2e/test_core_workflows.py`.
2. **`coverage` / `pytest-cov`:** Listed in `requirements/development.txt` but not installed in `pip list`. Prevents generating accurate line and branch coverage reports.
3. **`bandit` & `safety`:** Defined in `.github/workflows/security.yml` but absent from the local virtual environment.
4. **`locust` or Load Testing Tools:** No performance testing tools are installed or scripted.
5. **Redis Server:** Celery is configured, but local tests run with `CELERY_TASK_ALWAYS_EAGER = True`. Asynchronous concurrency and task failure modes are not exercised in local testing.
6. **PostgreSQL Test Runner:** Local tests run exclusively against SQLite (`:memory:`), masking PostgreSQL-specific lock behaviors, constraint checks, and query planner differences.

---

## 7. Proposed Implementation Order

Following review and sign-off on this Phase 1 Audit, the implementation should proceed in five disciplined phases:

```mermaid
graph TD
    Phase1[Phase 1: Repository QA Audit & Baseline - COMPLETED] --> Phase2[Phase 2: Security Hotfixes & Credential Purge]
    Phase2 --> Phase3[Phase 3: Multi-Tenant Isolation & IDOR Defense]
    Phase3 --> Phase4[Phase 4: Test Infrastructure & Environment Repair]
    Phase4 --> Phase5[Phase 5: Core Testing Disciplines Expansion]
    Phase5 --> Phase6[Phase 6: Performance, Concurrency & Release Certification]
```

### Phase 2: Security Hotfixes & Credential Purge (P0)
- Eradicate plaintext password fields (`current_password_plain`, `current_password_display`) from `accounts`, `students`, and `parents` models and create safe database migrations.
- Purge hardcoded API secrets from test files (`test_hahu_sms_provider.py`, `test_report_card_sms.py`) and replace with dummy constants.
- Fix the SMS provider test pollution in `apps/notifications/services.py` so that `test_notification_service_resolves_hahu_provider` passes reliably under both `pytest` and `manage.py test`.

### Phase 3: Multi-Tenant Isolation & IDOR Defense (P0)
- Populate `tests/security/test_tenant_isolation_qa.py` with rigorous cross-tenant HTTP and API authorization tests.
- Implement a tenant-scoped base view mixin / permission class that prevents any view or API endpoint from accessing an object whose `school_id != request.school.id`.
- Test header spoofing (`X-School-ID`) and verify that non-super-admin users cannot switch tenant contexts.

### Phase 4: Test Infrastructure & Environment Repair (P1)
- Install missing dependencies in the development environment (`coverage`, `playwright`, `bandit`).
- Implement Playwright browser binaries and activate browser-based E2E testing in `tests/e2e/`.
- Reorganize the test directory to eliminate empty stubs (`tests/api/test_rest_api.py`, `tests/integration/test_views.py`, `tests/test_ethioschool_erp.py`, `tests/payments/`).

### Phase 5: Core Testing Disciplines Expansion (P1 / P2)
- Implement comprehensive CSV and Excel bulk import tests with rollback on failure.
- Implement Chapa payment webhook signature verification tests, replay attack tests, and currency validation tests in `tests/payments/`.
- Create acceptance test suites covering official Ethiopian school workflows.
- Create automated backup and restore verification scripts.

### Phase 6: Performance, Concurrency & Release Certification (P2)
- Implement concurrency tests using `select_for_update()` verification for marks, enrollment, and payments.
- Build Locust load testing scripts for attendance rush and report card generation.
- Establish mutation testing baselines using `mutmut`.
- Execute full pre-release verification according to `docs/RELEASE_CHECKLIST.md`.

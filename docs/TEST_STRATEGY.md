# EthioSchool ERP — Comprehensive Test Strategy & Architecture Guide
**Document Version:** 1.0.0  
**Effective Date:** October 2026  
**Audience:** QA Engineers, Backend Developers, Security Engineers, DevOps  
**Repository:** EthioSchool ERP SaaS  

---

## 1. Quality Engineering Vision & Philosophy

EthioSchool ERP manages high-stakes educational, financial, and personal data for schools across Ethiopia. A failure in grade calculations, a cross-tenant data leak, or an unhandled race condition in fee processing can directly disrupt school operations and compromise institutional trust.

Our test strategy is grounded in three immutable engineering laws:
1. **Multi-Tenant Isolation is Sacred:** No test passes if data belonging to School A is readable, mutable, or queryable from the execution context of School B.
2. **Zero Live Side-Effects:** The test suite must never initiate live network connections to external SMS gateways, payment APIs, AI providers, or physical phone numbers.
3. **Reproducibility Over Speed:** Tests must be deterministic, isolated from host environment quirks, free of shared mutable state, and reproducible across Windows local dev and Linux CI environments.

---

## 2. The EthioSchool Test Pyramid

```
                ▲
               / \
              /   \
             / E2E \       Level 4: Playwright Browser Workflows
            /       \      (5-10% of total tests)
           /---------\
          /  Security \    Level 3: Multi-Tenant IDOR, Role Auth, Webhooks
         / & Isolation \   (15-20% of total tests)
        /---------------\
       /   Integration   \  Level 2: Django View Client, Model Lifecycles, PDF
      /   & Workflows     \ (30-40% of total tests)
     /---------------------\
    /         Unit          \ Level 1: Pure Services, Validators, Calculations
   /       Components        \(35-45% of total tests)
  /---------------------------\
```

### Level 1: Unit Tests
- **Scope:** Pure Python business logic, service methods, validators, calendar conversions, score formatting, and model helper methods.
- **Rules:**
  - Fast execution (milliseconds per test).
  - Absolutely no database queries where pure calculation logic is tested (use mocked models or in-memory structs where feasible).
  - Explicit assertion on boundary values: e.g., Grade rounding (`89.99` vs `90.00`), leap year handling in Ethiopian calendar (Pagume 5 vs 6), zero attendance days, empty mark sets.

### Level 2: Integration & Workflow Tests
- **Scope:** View request/response lifecycles via `django.test.Client`, multi-model relational operations, report card PDF rendering, academic year transitions, and CSV bulk parsing.
- **Rules:**
  - Execute within `django.test.TestCase` to leverage transaction rollbacks between tests.
  - Verify template context, HTTP response codes, database persistence, and audit log generation.
  - Test negative paths: Invalid form data, missing required foreign keys, expired academic periods.

### Level 3: Security & Multi-Tenant Isolation Tests
- **Scope:** Cross-tenant IDOR attack simulation, header tampering (`X-School-ID`), role permission matrix verification, file upload safety, and webhook HMAC verification.
- **Rules:**
  - Always provision at least two independent tenant schools (`School A` and `School B`).
  - Attempt cross-tenant queries: Fetching School B's student UUID using School A's authenticated session MUST return `403 Forbidden` or `404 Not Found`.
  - Verify that super-admin views cannot be accessed by school admins, and school admin views cannot be accessed by teachers, students, or parents.

### Level 4: End-to-End (E2E) Browser Tests
- **Scope:** Critical user journeys executed in real headless browsers using Playwright.
- **Rules:**
  - Target highest-value business journeys:
    1. Student admission, section assignment, and enrollment confirmation.
    2. Teacher multi-student mark entry grid and final submit.
    3. Parent portal fee invoice payment simulation and receipt download.
    4. Haircut AI vision camera capture and Amharic infraction preview.

---

## 3. Multi-Tenant Testing Standards

Row-level tenancy requires rigorous isolation verification at every layer of the architecture:

```mermaid
flowchart TD
    Request[HTTP Request / API Call] --> MW[TenantMiddleware]
    MW --> AuthCheck{Authenticated User School == Target Resource School?}
    AuthCheck -- NO --> Deny[403 Forbidden / 404 Not Found]
    AuthCheck -- YES --> Query[objects.for_school request.school]
    Query --> Model[TenantAwareModel]
    Model --> Response[Isolated Tenant Data Response]
```

### 3.1 Tenant Isolation Invariants
Every test verifying tenant isolation must enforce these four invariants:
1. **Queryset Invariant:** `Model.objects.for_school(school_a)` must never include records where `school == school_b`.
2. **View Authorization Invariant:** A request authenticated as `user_school_a` targeting a view with `school_b` object ID must fail with HTTP 403 or 404.
3. **Creation Invariant:** Attempting to save a `TenantAwareModel` without an explicit `school` instance must raise a `ValueError` or `ValidationError`.
4. **Header Invariant:** Sending `X-School-ID: <school_b_id>` while authenticated as `user_school_a` must not grant access to School B data; the header must only be respected for valid `SUPER_ADMIN` platform operators.

### 3.2 Standard Tenant Test Fixture Pattern
```python
from django.test import TestCase, Client
from apps.tenants.models import School
from apps.accounts.models import User, UserRole

class TenantIsolationBaseTestCase(TestCase):
    def setUp(self):
        super().setUp()
        self.school_a = School.objects.create(name="School A", subdomain="school-a", code="SCHA")
        self.school_b = School.objects.create(name="School B", subdomain="school-b", code="SCHB")

        self.admin_a = User.objects.create_user(
            username="admin_a", password="secure_test_password",
            role=UserRole.SCHOOL_ADMIN, school=self.school_a
        )
        self.admin_b = User.objects.create_user(
            username="admin_b", password="secure_test_password",
            role=UserRole.SCHOOL_ADMIN, school=self.school_b
        )

        self.client_a = Client()
        self.client_a.login(username="admin_a", password="secure_test_password")

        self.client_b = Client()
        self.client_b.login(username="admin_b", password="secure_test_password")
```

---

## 4. Mocking & External Service Boundaries

To comply with the rule against live third-party calls during testing, the following mocking standards are mandatory:

### 4.1 Payment Gateway (Chapa)
- **Rule:** Never call `https://api.chapa.co` in tests.
- **Pattern:** Mock `requests.post` and `requests.get` inside `ChapaService`.
- **Webhook Testing:** Compute genuine HMAC SHA-256 signatures over mock payloads using `CHAPA_WEBHOOK_SECRET` to verify signature validation logic without contacting Chapa servers.

### 4.2 SMS Gateways (Hahu.io, SMSEthiopia, AfroMessage)
- **Rule:** In all test runs, `NotificationService.get_sms_provider()` must resolve to `MockSMSProvider`.
- **Test Provider Reset:** Tests that specifically test SMS provider implementations (e.g., `HahuSMSProviderTests`) must:
  1. Patch `requests.post` with mock HTTP responses.
  2. Use isolated provider instances rather than altering global `NotificationService` state.
  3. Clean up any modified singleton references in `tearDown()`:
     ```python
     def tearDown(self):
         NotificationService.set_sms_provider(None)
         super().tearDown()
     ```

### 4.3 AI Vision Services (Google Gemini)
- **Rule:** Never make live API calls to Google Gemini endpoints in tests.
- **Pattern:** Mock the `client.models.generate_content` call to return deterministic JSON structures representing valid, invalid, and edge-case haircut classifications.

### 4.4 Email & Asynchronous Queues
- **Email:** Set `EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'`. Assert on `mail.outbox`.
- **Celery:** Set `CELERY_TASK_ALWAYS_EAGER = True` and `CELERY_TASK_EAGER_PROPAGATES = True` in test settings.

---

## 5. Test Data Management & Hygiene

1. **No Hardcoded Production Data:** Tests must never rely on real student names, real Ethiopian National ID numbers, or real phone numbers. Use generated synthetic names (e.g., `Abel Tesfaye`, `Beti Girma`, `Dawit Haile`) and standardized test phone numbers (`+251911000001`).
2. **No Persistent DB State:** Tests must run against in-memory or dynamically isolated test databases. The production/dev database (`db.sqlite3`) must never be modified by tests.
3. **Randomized Identifiers:** Use `uuid.uuid4().hex[:6]` when creating school codes, subdomains, and invoice numbers to avoid unique constraint collisions across test runs.

---

## 6. Continuous Integration (CI/CD) Gates

Every pull request and merge to `main` must pass the following automated gates:

| Gate | Tool | Target / Threshold | Action on Failure |
|---|---|---|---|
| **Gate 1: Lint & Code Style** | `flake8` | 0 syntax errors, 0 undefined variables | Block merge |
| **Gate 2: Security Static Analysis** | `bandit` | 0 High/Critical findings | Block merge |
| **Gate 3: Dependency Vulnerabilities** | `safety` | 0 known unpatched CVEs | Block merge |
| **Gate 4: Multi-Tenant & Unit Tests** | `pytest tests/` | 100% pass rate (0 failures, 0 errors) | Block merge |
| **Gate 5: Database Migrations Check** | `python manage.py makemigrations --check` | 0 missing model migrations | Block merge |
| **Gate 6: Code Coverage** | `pytest-cov` | >= 80% line coverage on core apps | Warning / Block if regression > 2% |

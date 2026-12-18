# EthioSchool ERP — Comprehensive Test Coverage Matrix
**Document Version:** 1.0.0  
**Audit Date:** October 2026  
**Status:** Baseline Matrix Generated  

---

## 1. Application-by-Application Coverage Matrix

This matrix evaluates test coverage across all **32 modular applications** in `apps/` against the **12 core testing disciplines**:
- **UT:** Unit Tests
- **IT:** Integration Tests
- **RT:** Regression Tests
- **E2E:** End-to-End Tests
- **MT:** Multi-Tenant Isolation Tests
- **SEC:** Security & Authorization Tests
- **AT:** Acceptance Tests
- **IMP:** CSV / Excel Import Tests
- **PERF:** Performance & Load Tests
- **BCK:** Backup & Recovery Tests
- **CONC:** Concurrency & Race Condition Tests
- **MUT:** Mutation Tests

### Status Legend
- 🟢 **VERIFIED:** Formally covered by passing, meaningful automated test assertions.
- 🟡 **PARTIAL:** Basic or happy-path tests exist; significant boundary, negative, or edge cases missing.
- 🔴 **MISSING:** Zero automated tests exist in the repository.
- ⚪ **N/A:** Not applicable to this specific application component.
- ⛔ **BLOCKED:** Test implementation exists but execution is blocked by environment/dependency gaps.

---

| App Name | UT | IT | RT | E2E | MT | SEC | AT | IMP | PERF | BCK | CONC | MUT | Overall Health | Key Risk / Missing Scope |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **academics** | 🟢 | 🟢 | 🔴 | 🟡 | 🟢 | 🟡 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Moderate** | Timetable generator edge cases, teacher conflict resolution. |
| **accounts** | 🟢 | 🟡 | 🔴 | 🟡 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **CRITICAL** | Plaintext password storage in DB; role escalation tests missing. |
| **admin** | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Poor** | Django admin views completely untested for tenant leaks. |
| **api** | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **CRITICAL** | `tests/api/test_rest_api.py` is a 7-line stub. Zero API authorization tests. |
| **assessments** | 🟢 | 🟢 | 🔴 | 🟢 | 🟢 | 🟡 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Mark entry locking tested; concurrent grade entry untested. |
| **attendance** | 🟢 | 🟢 | 🔴 | 🟢 | 🟢 | 🟡 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Daily and period attendance covered; holiday skip logic needs tests. |
| **audit** | 🟢 | 🟢 | 🔴 | 🟡 | 🟢 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Activity and login logs covered in `apps/audit/tests.py`. |
| **communication** | 🟢 | 🟢 | 🔴 | 🟡 | 🟢 | 🟡 | 🟡 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Moderate** | SMS logs and reminders covered; provider failure retry untested. |
| **discipline** | 🟢 | 🟡 | 🔴 | 🔴 | 🟡 | 🟡 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Moderate** | AI vision prompt parser tested; webcam integration untested. |
| **documents** | 🟢 | 🟡 | 🔴 | 🟡 | 🟢 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Extension validation & file size restrictions tested. |
| **enrollment** | 🟢 | 🟢 | 🔴 | 🟢 | 🟢 | 🟡 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Section assignment tested; capacity race condition untested. |
| **examinations** | 🟢 | 🟢 | 🔴 | 🟡 | 🟢 | 🟡 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Online exam submissions and scoring tested in unit tests. |
| **finance** | 🟢 | 🟢 | 🔴 | 🟢 | 🟢 | 🟡 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Moderate** | Fee structures, invoices, discounts tested; double-spend untested. |
| **grading** | 🟢 | 🟢 | 🔴 | 🟢 | 🟢 | 🟡 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | GPA and letter grade calculations verified. |
| **homework** | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Zero** | Zero tests for homework creation, submissions, or grading. |
| **hr** | 🟢 | 🟢 | 🔴 | 🟡 | 🟢 | 🟡 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Moderate** | Staff profiles and contracts tested in `test_school_staff_module.py`. |
| **library** | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Zero** | Zero tests for book borrowing, inventory, or overdue fines. |
| **messaging** | 🟢 | 🟡 | 🔴 | 🔴 | 🟢 | 🟡 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Moderate** | Internal thread messaging tested in unit tests. |
| **parents** | 🟢 | 🟢 | 🔴 | 🟢 | 🟢 | 🔴 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Guardian relationships verified; plaintext password in profile. |
| **payments** | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **CRITICAL** | `tests/payments/` has 0 tests. Webhook signature logic untested. |
| **platform_management** | 🟢 | 🟢 | 🔴 | 🟡 | 🟢 | 🟢 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Super admin school provisioning, status toggles, health checks covered. |
| **rankings** | 🟢 | 🟢 | 🔴 | 🟢 | 🟢 | 🟡 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Section and stream ranking engine thoroughly tested. |
| **reports** | 🟢 | 🟢 | 🔴 | 🟢 | 🟢 | 🟡 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | PDF report cards, transcripts, QR token generation tested. |
| **schools** | 🟡 | 🟡 | 🔴 | 🔴 | 🟡 | 🟡 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Low** | Public website, news, and gallery features minimally tested. |
| **students** | 🟢 | 🟢 | 🔴 | 🟢 | 🟢 | 🔴 | 🟢 | 🟡 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Clearance and profile covered; plaintext password display field. |
| **subscriptions** | 🟢 | 🟢 | 🔴 | 🟡 | 🟢 | 🟢 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Plans, trials, and billing cycle days tested in `subscriptions/tests.py`. |
| **support** | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Zero** | Zero tests for tenant support tickets. |
| **teachers** | 🟢 | 🟢 | 🔴 | 🟢 | 🟢 | 🟡 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Teacher assignments and leave requests verified. |
| **tenants** | 🟢 | 🟢 | 🔴 | 🟢 | 🟢 | 🟢 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | `TenantAwareModel`, `School`, and isolation primitives verified. |
| **timetable** | 🟢 | 🟢 | 🔴 | 🟡 | 🟢 | 🟡 | 🟢 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **High** | Timetable slot allocation and generation tested. |
| **video_calls** | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | **Zero** | Zero tests for meeting attendance or video sessions. |

---

## 2. Test Suite File Inventory

### 2.1 Root Test Modules (`tests/`)
| Test File | Lines | Tests | Primary Focus | Status |
|---|---|---|---|---|
| `test_academic_calendar_system.py` | 215 | 6 | Academic Year & Semester transitions | 🟢 Verified |
| `test_advanced_features.py` | 71 | 3 | Historical transcripts, verification tokens | 🟢 Verified |
| `test_api_docs_and_throttling.py` | 49 | 3 | Rate limiting & Swagger access | 🟢 Verified |
| `test_clearance_and_onboarding.py` | 791 | 18 | Student clearance, onboarding, withdrawal | 🟢 Verified |
| `test_communication_and_reminders.py` | 374 | 12 | SMS templates, parent reminders | 🟢 Verified |
| `test_critical_e2e_workflow.py` | 269 | 1 | 24-step master school lifecycle | 🟢 Verified |
| `test_discounts_and_slips.py` | 489 | 14 | Fee discounts, deposit slips | 🟢 Verified |
| `test_ethiopian_calendar.py` | 44 | 4 | Ethiopian date conversion arithmetic | 🟢 Verified |
| `test_ethiopian_regional_reporting.py` | 72 | 2 | Regional education bureau reports | 🟢 Verified |
| `test_ethioschool_erp.py` | 0 | 0 | Empty file | 🔴 Missing (0 bytes) |
| `test_event_and_homeroom_management.py`| 68 | 3 | School events & homeroom teachers | 🟢 Verified |
| `test_exam_results_sms.py` | 485 | 11 | Exam score SMS alerts & logging | 🟢 Verified |
| `test_flexible_grading_and_interventions.py`| 533 | 14 | Assessment weights, at-risk alerts | 🟢 Verified |
| `test_hahu_sms_provider.py` | 100 | 6 | Hahu.io SMS provider integration | 🔴 1 Failure |
| `test_hair_check_ai.py` | 525 | 12 | Gemini AI haircut scanner | 🟢 Verified |
| `test_master_acceptance_workflow.py` | 238 | 1 | Master Ethiopian school acceptance | 🟢 Verified |
| `test_new_subsystems.py` | 82 | 4 | Subsystems health & initialization | 🟢 Verified |
| `test_photo_and_demographics.py` | 84 | 4 | Student photo upload & demographics | 🟢 Verified |
| `test_platform_management.py` | 253 | 10 | Super admin school controls | 🟢 Verified |
| `test_platform_management_extended.py` | 878 | 22 | Extended platform audit & licensing | 🟢 Verified |
| `test_report_card_sms.py` | 732 | 16 | Report card dispatch via SMS/Telegram | 🟢 Verified |
| `test_report_cards_and_transcripts.py` | 412 | 10 | PDF report card & transcript rendering | 🟢 Verified |
| `test_saas.py` | 162 | 5 | SaaS school onboarding & setup | 🟢 Verified |
| `test_school_deletion_security.py` | 67 | 2 | Cross-tenant deletion safety | 🟢 Verified |
| `test_school_staff_module.py` | 55 | 2 | Staff profile & contract records | 🟢 Verified |
| `test_semester_lifecycle_system.py` | 253 | 8 | Semester close & student rollover | 🟢 Verified |
| `test_staff_attendance_and_leave.py` | 58 | 2 | Staff clock-in & leave approval | 🟢 Verified |
| `test_student_identifiers.py` | 48 | 2 | Unique student ID generation | 🟢 Verified |
| `test_tenant_isolation.py` | 59 | 2 | Basic tenant model isolation | 🟢 Verified |
| `test_tenant_isolation_security.py` | 111 | 2 | Cross-tenant query & file validation | 🟢 Verified |
| `test_test_all_subjects_sms.py` | 320 | 8 | Multi-subject score alerts | 🟢 Verified |
| `test_workload_and_timetable_generator.py` | 460 | 12 | Workload rules & timetable engine | 🟢 Verified |

### 2.2 Subdirectory Tests
| Subdirectory Test File | Lines | Tests | Status / Observation |
|---|---|---|---|
| `tests/api/test_rest_api.py` | 7 | 1 | 🔴 **Stub:** Only asserts `endpoint.startswith("/api/v1/")`. |
| `tests/integration/test_views.py` | 8 | 1 | 🔴 **Stub:** Calls `School.objects.create()` without HTTP client. |
| `tests/unit/test_models.py` | 10 | 1 | 🔴 **Stub:** Only asserts `str(school)`. |
| `tests/unit/test_bulk_import.py` | 87 | 3 | 🟢 Validates CSV student import headers and rows. |
| `tests/unit/test_jwt_auth.py` | 53 | 3 | 🟢 Validates JWT token generation and role claims. |
| `tests/unit/test_messaging_notifications.py` | 97 | 4 | 🟢 Validates internal messaging threads. |
| `tests/unit/test_online_examinations.py` | 358 | 10 | 🟢 Validates online exam models and scoring. |
| `tests/security/test_tenant_isolation_qa.py` | 0 | 0 | 🔴 **Missing:** Empty 0-byte file. |
| `tests/payments/__init__.py` | 0 | 0 | 🔴 **Missing:** Empty directory; 0 payment tests. |
| `tests/e2e/test_core_workflows.py` | 32 | 1 | ⛔ **Blocked:** Playwright browser test skipped. |
| `tests/workflows/test_e2e_student_lifecycle.py` | 3 | 1 | 🟡 Re-exports `CriticalEndToEndWorkflowTest`. |

---

## 3. High-Priority Coverage Gaps

1. **`apps/payments` (0% Coverage):** No automated tests for the Chapa payment integration, webhook HMAC signature verification, double-payment prevention, or currency format handling.
2. **`apps/api` (0% Coverage):** No automated tests for REST API authorization, pagination, or role-based query filtering.
3. **`apps/accounts` (Security Gap):** Unencrypted password fields in active models have never been asserted against in security test suites.
4. **`apps/library`, `apps/homework`, `apps/video_calls`, `apps/support` (0% Coverage):** Four core operational applications have zero unit, integration, or E2E tests.
5. **Cross-Tenant View/API Authorization (0% Coverage):** No test exists in the repository that simulates an attacker supplying cross-tenant IDs to view endpoints.

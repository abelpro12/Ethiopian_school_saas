# EthioSchool ERP — Pre-Release Verification & Deployment Checklist
**Document Version:** 1.0.0  
**Effective Date:** October 2026  
**Audience:** Release Engineers, QA Leads, Platform Administrators, DevOps  
**Target Release:** Production Release Candidate (RC)  

---

## 1. Release Philosophy & Quality Gates

No version of EthioSchool ERP may be deployed to production unless all six mandatory Quality Gates pass with zero exceptions. Bypassing any gate requires written authorization from both the Lead Security Engineer and the Head of QA.

```mermaid
graph LR
    G1[Gate 1: Code & Security Linting] --> G2[Gate 2: Automated Test Suites]
    G2 --> G3[Gate 3: Multi-Tenant Safety]
    G3 --> G4[Gate 4: Database Migration Rehearsal]
    G4 --> G5[Gate 5: External Services & Secrets]
    G5 --> G6[Gate 6: Smoke Test & Health Check]
    G6 --> DEPLOY((DEPLOY TO PRODUCTION))
```

---

## 2. The Six Mandatory Quality Gates

### Gate 1: Code Quality, Linting & Security Static Analysis
- [ ] **Flake8 Compliance:** Run `flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics`. Result must be **0 errors**.
- [ ] **Bandit AST Security Scan:** Run `bandit -r apps/ config/ utils/ -s B101`. Result must be **0 High and 0 Medium security vulnerabilities**.
- [ ] **Dependency Safety Check:** Run `safety check -r requirements/base.txt`. All reported critical CVEs must be patched.
- [ ] **Git Working Directory Cleanliness:** Verify no temporary files, uncommitted migrations, or debug scripts are included in the release branch.

### Gate 2: Automated Test Suite Execution
- [ ] **Pytest Full Execution:** Run `pytest -v tests/`. Result must show **100% pass rate** (0 failures, 0 errors, 0 unapproved skips).
- [ ] **Django Test Runner Execution:** Run `python manage.py test`. Must execute completely with **0 failures and 0 errors**.
- [ ] **No Leaky Mock Singletons:** Verify all tests clean up singleton mocks (`NotificationService._sms_provider` reset to `None` in `tearDown()`).
- [ ] **Code Coverage Benchmark:** Verify test coverage across `apps/grading/`, `apps/finance/`, `apps/tenants/`, and `apps/assessments/` meets or exceeds **80%**.

### Gate 3: Multi-Tenant Isolation & Security Certification
- [ ] **Zero Plaintext Passwords:** Verify that `current_password_plain` and `current_password_display` do NOT exist in any model or database table.
- [ ] **IDOR Protection Verification:** Run `tests/security/test_tenant_isolation_qa.py` verifying that cross-tenant URL access attempts return `403` or `404`.
- [ ] **Header Spoofing Protection:** Verify that submitting `X-School-ID` from a non-super-admin user has zero impact on tenant scoping.
- [ ] **Data Export Isolation:** Perform test CSV export of students and invoices; verify that no cross-tenant records are included.
- [ ] **Zero Hardcoded Secrets:** Scan codebase for regex matches of API keys, device UUIDs, and passwords.

### Gate 4: Database Migration Safety & Backup Snapshot
- [ ] **Migration Sanity Check:** Run `python manage.py makemigrations --check --dry-run`. Result must report "No changes detected".
- [ ] **Safe Schema Migrations:** Inspect all pending migrations in `apps/` to ensure no destructive table drops, no un-defaulted non-nullable column additions, and no irreversible schema changes.
- [ ] **Pre-Deployment Backup Snapshot:** Execute full database dump using `python manage.py dbbackup`. Verify backup file size is non-zero and archive is decryptable.
- [ ] **Migration Rehearsal:** Run all pending migrations against an isolated PostgreSQL staging clone before touching the production database.

### Gate 5: External Service Configuration & Integration Sanity
- [ ] **Chapa Payment Gateway:** Verify `CHAPA_SECRET_KEY` and `CHAPA_WEBHOOK_SECRET` are properly configured in production environment variables (`.env`).
- [ ] **SMS Gateway Provider:** Verify primary SMS gateway secret (`HAHU_API_SECRET`, `SMSEthiopia_API_KEY`, or `AFROMESSAGE_API_KEY`) is populated and has sufficient balance.
- [ ] **Email SMTP Configuration:** Verify `EMAIL_HOST_USER` and credentials connect successfully to institutional mail server.
- [ ] **Google Gemini AI Service:** Verify `GEMINI_API_KEY` is active and responsive to test queries.
- [ ] **Redis & Celery Workers:** Verify Redis cluster is reachable at `REDIS_URL` and Celery worker processes are active.

### Gate 6: Production Smoke Test & Post-Deployment Health Check
- [ ] **Health Endpoint Check:** Execute `curl -f https://app.ethiopiaschools.et/ready/`. HTTP response must be `200 OK`.
- [ ] **Static Assets Integrity:** Verify WhiteNoise or CDN serves minified CSS, JavaScript, and Amharic web fonts without 404 errors.
- [ ] **Tenant Login Smoke Test:** Log in as School Admin on a dedicated smoke-test school tenant.
- [ ] **Document Verification Check:** Verify student QR verification endpoint returns valid cryptographic verification for sample certificate.
- [ ] **Celery Asynchronous Task Verification:** Trigger a single test background notification; verify Celery worker processes task without traceback.

---

## 3. Emergency Rollback Protocol & Data Safety Procedure

> [!CAUTION]
> **NEVER execute automated blind database overwrites (`dbrestore --noinput`) on an active production database.**
> Doing so permanently destroys transactions created post-backup (e.g. tuition payments via Chapa, student attendance, assessment marks, or parent communications). All database rollback actions require isolated recovery, forward reconciliation, and explicit sign-off from the Lead DBA and Release Manager.

### Principle of Least Destruction (Ordered Recovery Strategies)
1. **Application Forward Fix / Rollback (Preferred):** If the failure is purely application code (non-schema), isolate traffic and check out the prior stable commit or apply a hotfix. Database schema remains intact.
2. **Reverse Schema Migration:** If a reversible Django migration failed or caused incompatibility, run targeted backwards migration (`python manage.py migrate <app_name> <previous_migration_name>`).
3. **Isolated Point-In-Time Recovery (PITR) & Replay:** If database corruption or irreversible schema failure occurred, recover to an isolated instance, reconcile post-backup writes, and execute a controlled cutover.

---

### Step-by-Step Incident Response & Safe Rollback Procedure

#### Phase 1: Traffic Isolation & Write Quiescence (Prevent New Inconsistent Writes)
```bash
# 1.1 Immediately isolate ingress traffic to maintenance mode at the CDN/Load Balancer
curl -X POST https://api.cloudflare.com/client/v4/zones/$ZONE_ID/page_rules/enable_maintenance

# 1.2 Stop application workers to ensure write quiescence on PostgreSQL & Redis
sudo systemctl stop ethioschool-gunicorn
sudo systemctl stop ethioschool-celery
sudo systemctl stop ethioschool-celery-beat
```

#### Phase 2: Incident Assessment & Authorization Gate
- [ ] Determine failure category:
  - **Category A (Code-only issue):** Schema is compatible. Proceed to **Phase 3A (Code Rollback)**.
  - **Category B (Reversible Migration issue):** Run targeted backwards migration via Django ORM. Proceed to **Phase 3B**.
  - **Category C (Irreversible Schema Corrupt / Data Loss):** Proceed to **Phase 3C (Isolated PITR & Reconciliation)**.
- [ ] **MANDATORY AUTHORIZATION:** Obtain explicit written sign-off from both **Lead DBA** and **Release Manager** before any database restore operation.

#### Phase 3A: Code-Only Rollback (No Schema Changes)
```bash
# Revert to verified stable Git commit or tag
git checkout tags/v1.X.X-stable

# Collect static files and verify Python dependencies
python manage.py collectstatic --noinput

# Proceed to Phase 4
```

#### Phase 3B: Reverse Schema Migration
```bash
# Target the specific app and the last verified good migration
python manage.py migrate <app_name> <last_good_migration_number> --plan
# Review plan, then execute:
python manage.py migrate <app_name> <last_good_migration_number>
```

#### Phase 3C: Isolated Point-In-Time Recovery (PITR) & Write Reconciliation
> [!IMPORTANT]
> Never restore directly into the primary production database. Always restore to an isolated staging/recovery instance first.

```bash
# 1. Spin up an isolated recovery database instance (e.g. ethioschool_recovery)
createdb -h localhost -U postgres ethioschool_recovery

# 2. Restore verified pre-deployment backup into the isolated instance
pg_restore -h localhost -U postgres -d ethioschool_recovery -v /var/backups/ethioschool/pre_deploy_backup.dump

# 3. Under Lead DBA supervision, export post-backup delta records from active database:
#    Query critical tables created between backup timestamp and traffic isolation
psql -d ethioschool -c "\copy (SELECT * FROM payments_payment WHERE created_at >= '2026-10-21 12:00:00+00') TO '/var/backups/ethioschool/delta_payments.csv' WITH CSV HEADER;"
psql -d ethioschool -c "\copy (SELECT * FROM audit_auditlog WHERE timestamp >= '2026-10-21 12:00:00+00') TO '/var/backups/ethioschool/delta_audit.csv' WITH CSV HEADER;"
psql -d ethioschool -c "\copy (SELECT * FROM attendance_attendance WHERE date >= '2026-10-21') TO '/var/backups/ethioschool/delta_attendance.csv' WITH CSV HEADER;"

# 4. Review, deduplicate, and reconcile delta records into the recovery database
psql -d ethioschool_recovery -c "\copy payments_payment FROM '/var/backups/ethioschool/delta_payments.csv' WITH CSV HEADER;"
psql -d ethioschool_recovery -c "\copy audit_auditlog FROM '/var/backups/ethioschool/delta_audit.csv' WITH CSV HEADER;"

# 5. Verify row counts and integrity checksums between instances:
psql -d ethioschool -c "SELECT count(*) FROM payments_payment;"
psql -d ethioschool_recovery -c "SELECT count(*) FROM payments_payment;"

# 6. Once verified and approved by Lead DBA, execute controlled database cutover
```

#### Phase 4: Service Restart & Health Verification
```bash
# Safely clear application cache in Redis (targeted to cache keys; do NOT flush shared Celery DB):
# Django cache uses DB 1 with key prefix 'ethioschool:'
python manage.py shell -c "from django.core.cache import cache; cache.clear()"

# If clearing via redis-cli, explicitly verify the cache database number (e.g. DB 1) before flush:
# redis-cli -n 1 FLUSHDB

# Restart application services
sudo systemctl start ethioschool-gunicorn
sudo systemctl start ethioschool-celery
sudo systemctl start ethioschool-celery-beat

# Verify application health and database connection
curl -f http://127.0.0.1:8000/ready/
python manage.py check --deploy
```

#### Phase 5: Controlled Traffic Restoration
```bash
# Disable maintenance mode on CDN / Load Balancer
curl -X POST https://api.cloudflare.com/client/v4/zones/$ZONE_ID/page_rules/disable_maintenance

# Monitor real-time error rates, Chapa webhooks, and Celery queue depths for 30 minutes
```

---

## 4. Release Sign-Off Matrix

| Role | Name | Decision | Timestamp | Signature / Hash |
|---|---|---|---|---|
| **Senior QA Engineer** | | [ ] APPROVED / [ ] REJECTED | | |
| **Application Security Engineer** | | [ ] APPROVED / [ ] REJECTED | | |
| **Lead Backend Architect** | | [ ] APPROVED / [ ] REJECTED | | |
| **DevOps / Release Manager** | | [ ] APPROVED / [ ] REJECTED | | |

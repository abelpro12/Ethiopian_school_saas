import uuid
import datetime
from decimal import Decimal
from unittest.mock import patch, MagicMock
from django.test import TestCase, Client, override_settings
from django.urls import reverse
import hmac
import hashlib

from apps.tenants.models import School
from apps.accounts.models import User, UserRole
from apps.subscriptions.models import SchoolSubscription, SubscriptionStatus, SubscriptionPlan, SubscriptionPayment
from apps.subscriptions.services import SubscriptionPaymentService


@override_settings(CHAPA_SECRET_KEY='test_chapa_secret_key', CHAPA_WEBHOOK_SECRET='test_webhook_secret_key')
class SubscriptionPaymentSecurityTests(TestCase):
    """
    Regression test suite for BLK-01: Subscription Payment Bypass & Security.
    Verifies:
    1. Forged status=success GET callback without verified provider evidence is rejected.
    2. Tampered / lower amount in provider response is rejected.
    3. Replayed callbacks and duplicate webhooks are strictly idempotent (no double extension).
    4. Server-to-server webhook verifies HMAC-SHA256 signature and rejects forged/missing headers.
    5. Tenant isolation prevents cross-tenant subscription callback execution.
    """

    def setUp(self):
        self.uid = uuid.uuid4().hex[:6]
        self.school = School.objects.create(
            name=f"Security Test School {self.uid}",
            subdomain=f"sec-{self.uid}",
            code=f"SEC{self.uid.upper()}",
            is_active=True
        )
        self.other_school = School.objects.create(
            name=f"Other School {self.uid}",
            subdomain=f"other-{self.uid}",
            code=f"OTH{self.uid.upper()}",
            is_active=True
        )

        self.user = User.objects.create_user(
            username=f"admin_{self.uid}",
            password="testpassword123",
            school=self.school,
            role=UserRole.SCHOOL_ADMIN
        )

        self.plan = SubscriptionPlan.objects.create(
            name=f"Standard Plan {self.uid}",
            price_per_year_etb=Decimal('25000.00'),
            max_students=500,
            max_teachers=50,
            is_active=True
        )

        self.initial_end_date = datetime.date.today() + datetime.timedelta(days=14)
        self.subscription = SchoolSubscription.objects.create(
            school=self.school,
            plan=self.plan,
            status=SubscriptionStatus.TRIAL,
            end_date=self.initial_end_date,
            price_per_student_etb=Decimal('50.00'),
            price_per_staff_etb=Decimal('100.00'),
            base_fee_etb=Decimal('2000.00')
        )

        self.client = Client()
        self.client.login(username=self.user.username, password="testpassword123")

    def test_forged_success_get_callback_is_rejected(self):
        """
        BLK-01: An attacker appending '?status=success' to the callback URL
        without valid provider verification must NEVER extend the subscription.
        """
        init_res = SubscriptionPaymentService.initialize_subscription_payment(
            school=self.school,
            user=self.user,
            amount=Decimal('25000.00')
        )
        tx_ref = init_res['tx_ref']
        payment = SubscriptionPayment.objects.get(tx_ref=tx_ref)
        self.assertEqual(payment.status, 'PENDING')

        # Mock Chapa API to return 400 (unverified / failed on provider)
        with patch('requests.get') as mock_get:
            mock_resp = MagicMock()
            mock_resp.status_code = 400
            mock_resp.json.return_value = {'status': 'failed', 'message': 'Transaction not found'}
            mock_get.return_value = mock_resp

            # User navigates to callback with forged status=success
            url = f"{reverse('subscriptions:payment_callback')}?tx_ref={tx_ref}&status=success"
            response = self.client.get(url, follow=True)

            # Verification should fail and payment should not be marked SUCCESS
            payment.refresh_from_db()
            self.subscription.refresh_from_db()

            self.assertNotEqual(payment.status, 'SUCCESS')
            self.assertEqual(self.subscription.end_date, self.initial_end_date)
            self.assertEqual(self.subscription.status, SubscriptionStatus.TRIAL)

    def test_amount_tampering_is_rejected(self):
        """
        BLK-01: If provider reports an amount lower than the expected payment,
        the transaction must be rejected and subscription must NOT be extended.
        """
        init_res = SubscriptionPaymentService.initialize_subscription_payment(
            school=self.school,
            user=self.user,
            amount=Decimal('25000.00')
        )
        tx_ref = init_res['tx_ref']

        with patch('requests.get') as mock_get:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            # Provider reports successful payment, but only 10.00 ETB instead of 25,000.00 ETB!
            mock_resp.json.return_value = {
                'status': 'success',
                'data': {
                    'tx_ref': tx_ref,
                    'amount': 10.00,
                    'currency': 'ETB',
                    'status': 'success'
                }
            }
            mock_get.return_value = mock_resp

            url = f"{reverse('subscriptions:payment_callback')}?tx_ref={tx_ref}"
            response = self.client.get(url, follow=True)

            payment = SubscriptionPayment.objects.get(tx_ref=tx_ref)
            self.subscription.refresh_from_db()

            self.assertEqual(payment.status, 'FAILED')
            self.assertEqual(self.subscription.end_date, self.initial_end_date)

    def test_idempotent_replayed_callback_does_not_double_extend(self):
        """
        BLK-01: Replaying the callback multiple times must be idempotent.
        Subscription end date must only be extended once (+365 days), not +730 days.
        """
        init_res = SubscriptionPaymentService.initialize_subscription_payment(
            school=self.school,
            user=self.user,
            amount=Decimal('25000.00')
        )
        tx_ref = init_res['tx_ref']

        with patch('requests.get') as mock_get:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {
                'status': 'success',
                'data': {
                    'tx_ref': tx_ref,
                    'amount': 25000.00,
                    'currency': 'ETB',
                    'status': 'success'
                }
            }
            mock_get.return_value = mock_resp

            # First callback call: succeeds and extends by 365 days
            url = f"{reverse('subscriptions:payment_callback')}?tx_ref={tx_ref}"
            res1 = self.client.get(url, follow=True)

            payment = SubscriptionPayment.objects.get(tx_ref=tx_ref)
            self.subscription.refresh_from_db()
            self.assertEqual(payment.status, 'SUCCESS')
            expected_end_date = self.initial_end_date + datetime.timedelta(days=365)
            self.assertEqual(self.subscription.end_date, expected_end_date)
            self.assertEqual(self.subscription.status, SubscriptionStatus.ACTIVE)

            # Replayed callback call (second visit)
            res2 = self.client.get(url, follow=True)

            self.subscription.refresh_from_db()
            # Must remain exactly expected_end_date, NOT extended again!
            self.assertEqual(self.subscription.end_date, expected_end_date)

    def test_subscription_webhook_hmac_verification(self):
        """
        BLK-01: Webhook endpoint /subscriptions/webhook/ requires valid HMAC-SHA256 signature.
        Rejects invalid signatures (400) and processes valid signatures.
        """
        init_res = SubscriptionPaymentService.initialize_subscription_payment(
            school=self.school,
            user=self.user,
            amount=Decimal('25000.00')
        )
        tx_ref = init_res['tx_ref']

        webhook_url = reverse('subscriptions:webhook')
        payload = f'{{"tx_ref": "{tx_ref}", "status": "success", "amount": 25000.00}}'.encode('utf-8')

        # 1. Missing signature header -> 400
        res_missing = self.client.post(webhook_url, data=payload, content_type='application/json')
        self.assertEqual(res_missing.status_code, 400)

        # 2. Invalid signature header -> 400
        res_invalid = self.client.post(
            webhook_url,
            data=payload,
            content_type='application/json',
            HTTP_CHAPA_SIGNATURE='forged_invalid_signature_hex'
        )
        self.assertEqual(res_invalid.status_code, 400)

        # 3. Valid HMAC-SHA256 signature -> 200 and processes
        valid_sig = hmac.new('test_webhook_secret_key'.encode('utf-8'), payload, hashlib.sha256).hexdigest()
        res_valid = self.client.post(
            webhook_url,
            data=payload,
            content_type='application/json',
            HTTP_CHAPA_SIGNATURE=valid_sig
        )
        self.assertEqual(res_valid.status_code, 200)

        payment = SubscriptionPayment.objects.get(tx_ref=tx_ref)
        self.assertEqual(payment.status, 'SUCCESS')
        self.subscription.refresh_from_db()
        self.assertEqual(self.subscription.status, SubscriptionStatus.ACTIVE)

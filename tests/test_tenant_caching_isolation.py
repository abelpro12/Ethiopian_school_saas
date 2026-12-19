import os
import sys
import pytest
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')
django.setup()

from django.core.cache import cache
from django.test import override_settings
from apps.tenants.models import School
from apps.academics.models import AcademicYear

@pytest.mark.django_db
@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
def test_tenant_cache_key_isolation():
    """
    Verifies that cache keys partitioned by school_id strictly prevent
    cross-tenant data leakage between School A and School B.
    """
    school_a, _ = School.objects.get_or_create(code="SCA", subdomain="sca", defaults={"name": "School A", "is_active": True})
    school_b, _ = School.objects.get_or_create(code="SCB", subdomain="scb", defaults={"name": "School B", "is_active": True})

    # Cache helper pattern
    def get_school_cached_setting(school, key, default_val):
        tenant_key = f"tenant:{school.id}:setting:{key}"
        val = cache.get(tenant_key)
        if val is None:
            val = default_val
            cache.set(tenant_key, val, timeout=300)
        return val

    # School A caches its theme
    val_a = get_school_cached_setting(school_a, "primary_color", "#1E40AF")
    # School B caches its theme
    val_b = get_school_cached_setting(school_b, "primary_color", "#DC2626")

    # Assert strict tenant partition
    assert cache.get(f"tenant:{school_a.id}:setting:primary_color") == "#1E40AF"
    assert cache.get(f"tenant:{school_b.id}:setting:primary_color") == "#DC2626"
    assert val_a != val_b

    # Verify invalidation of School A does not touch School B
    cache.delete(f"tenant:{school_a.id}:setting:primary_color")
    assert cache.get(f"tenant:{school_a.id}:setting:primary_color") is None
    assert cache.get(f"tenant:{school_b.id}:setting:primary_color") == "#DC2626"


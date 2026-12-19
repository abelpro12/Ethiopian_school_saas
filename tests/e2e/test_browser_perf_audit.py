import pytest
import os
import json
import time

os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

from apps.tenants.models import School
from apps.accounts.models import User, UserRole

@pytest.mark.django_db(transaction=True)
def test_browser_performance_metrics(page, live_server):
    """
    Measures real Chromium browser rendering, DOM complexity, asset counts,
    and Core Web Vitals (FCP, TTFB, DOMContentLoaded, Load) across representative pages.
    """
    school, _ = School.objects.get_or_create(
        name="Seattle Academy",
        code="SEA",
        subdomain="sea",
        defaults={"is_active": True}
    )

    admin_user, _ = User.objects.get_or_create(
        username="admin_perf",
        defaults={
            "school": school,
            "role": UserRole.SCHOOL_ADMIN,
            "first_name": "Admin",
            "last_name": "Perf",
            "must_change_password": False
        }
    )
    admin_user.set_password("AdminPass123!")
    admin_user.must_change_password = False
    admin_user.save()

    base_url = live_server.url
    # Route external jsdelivr/fonts to prevent flaky network hangs
    page.route(
        lambda url: any(d in url for d in ["cdn.jsdelivr.net", "fonts.googleapis.com", "fonts.gstatic.com", "cdnjs.cloudflare.com"]),
        lambda route: route.abort()
    )

    # 1. Login
    page.goto(f"{base_url}/login/")
    page.fill('input[name="username"]', "admin_perf")
    page.fill('input[name="password"]', "AdminPass123!")
    page.click('button[type="submit"]')
    page.wait_for_url("**/dashboard/**", timeout=15000)

    pages_to_audit = [
        ("Admin Dashboard", f"{base_url}/dashboard/"),
        ("Admissions Dashboard", f"{base_url}/students/admissions/"),
        ("Student Lifecycle", f"{base_url}/students/lifecycle/"),
        ("Academic Calendar", f"{base_url}/calendar/"),
        ("Timetable Manage", f"{base_url}/timetable/manage/"),
        ("Finance Dashboard", f"{base_url}/finance/"),
        ("Official MoE Reports", f"{base_url}/reports/moe/"),
        ("ID Card Generator", f"{base_url}/id-cards/"),
        ("Library Dashboard", f"{base_url}/library/dashboard/"),
        ("Discipline Tracker", f"{base_url}/discipline/"),
    ]

    perf_results = []
    print("\n=== STARTING CHROMIUM BROWSER PERFORMANCE AUDIT ===")

    for name, url in pages_to_audit:
        t0 = time.perf_counter()
        response = page.goto(url, wait_until="load")
        load_duration_ms = (time.perf_counter() - t0) * 1000.0

        # Extract browser performance timing
        metrics = page.evaluate("""() => {
            const nav = performance.getEntriesByType('navigation')[0] || {};
            const paint = performance.getEntriesByType('paint');
            const fcp = paint.find(p => p.name === 'first-contentful-paint');
            const fp = paint.find(p => p.name === 'first-paint');
            const resources = performance.getEntriesByType('resource');

            let totalTransfer = 0;
            let jsCount = 0;
            let cssCount = 0;
            let imgCount = 0;
            let fontCount = 0;

            resources.forEach(r => {
                totalTransfer += (r.transferSize || 0);
                if (r.initiatorType === 'script' || r.name.endsWith('.js')) jsCount++;
                else if (r.initiatorType === 'css' || r.name.endsWith('.css') || r.initiatorType === 'link') cssCount++;
                else if (r.initiatorType === 'img' || r.name.match(/\\.(png|jpg|jpeg|svg|webp)/)) imgCount++;
                else if (r.name.match(/\\.(woff|woff2|ttf)/)) fontCount++;
            });

            return {
                ttfb: nav.responseStart ? (nav.responseStart - nav.requestStart) : 0,
                domContentLoaded: nav.domContentLoadedEventEnd ? (nav.domContentLoadedEventEnd - nav.startTime) : 0,
                loadEvent: nav.loadEventEnd ? (nav.loadEventEnd - nav.startTime) : 0,
                fcp: fcp ? fcp.startTime : 0,
                fp: fp ? fp.startTime : 0,
                domNodes: document.getElementsByTagName('*').length,
                totalResources: resources.length,
                jsCount: jsCount,
                cssCount: cssCount,
                imgCount: imgCount,
                fontCount: fontCount,
                totalTransferBytes: totalTransfer,
                title: document.title
            };
        }""")

        res_item = {
            "page_name": name,
            "url": url,
            "status": response.status if response else 0,
            "wall_clock_ms": round(load_duration_ms, 1),
            "ttfb_ms": round(metrics.get("ttfb", 0), 1),
            "fcp_ms": round(metrics.get("fcp", 0), 1),
            "dom_content_loaded_ms": round(metrics.get("domContentLoaded", 0), 1),
            "load_event_ms": round(metrics.get("loadEvent", 0), 1),
            "dom_nodes": metrics.get("domNodes", 0),
            "resources_count": metrics.get("totalResources", 0),
            "js_count": metrics.get("jsCount", 0),
            "css_count": metrics.get("cssCount", 0),
            "img_count": metrics.get("imgCount", 0),
            "transferred_bytes": metrics.get("totalTransferBytes", 0)
        }
        perf_results.append(res_item)
        print(f"{name:<22} | Status {res_item['status']} | Load: {res_item['wall_clock_ms']:6.1f}ms | FCP: {res_item['fcp_ms']:5.1f}ms | DOM Nodes: {res_item['dom_nodes']:5d} | Res: {res_item['resources_count']:2d} ({res_item['transferred_bytes']/1024:5.1f} KB)")

    os.makedirs("scripts", exist_ok=True)
    with open("scripts/browser_perf_results.json", "w", encoding="utf-8") as f:
        json.dump(perf_results, f, indent=2)

    print("Browser performance audit complete! Results saved to scripts/browser_perf_results.json")
    assert len(perf_results) == len(pages_to_audit)


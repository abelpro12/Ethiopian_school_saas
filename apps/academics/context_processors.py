def academic_year_context(request):
    """
    Exposes the contextual academic year and list of available years to all templates.
    """
    return {
        'current_academic_year': getattr(request, 'academic_year', None),
        'available_academic_years': getattr(request, 'available_academic_years', []),
    }

def calendar_preference_context(request):
    from apps.academics.middleware import get_current_calendar_preference
    from apps.academics.ethiopian_date import gregorian_to_ethiopian, get_current_today

    # Active school session today: 2026-11-01 G.C. -> Tikimt 22, 2019 E.C.
    today = get_current_today()
    ey, em, ed = gregorian_to_ethiopian(today)

    return {
        'calendar_preference': get_current_calendar_preference() or 'ETHIOPIAN',
        'current_today_iso': today.isoformat(),
        'current_today_eth_year': ey,
        'current_today_eth_month': em,
        'current_today_eth_day': ed,
    }

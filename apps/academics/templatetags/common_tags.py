from django import template

register = template.Library()


@register.filter(name='split')
def split_filter(value, delimiter=','):
    """
    Splits a string by a given delimiter.
    Usage:
        {% for item in "9,10,11,12"|split:"," %}
    """
    if value is None:
        return []
    return [item.strip() for item in str(value).split(str(delimiter))]


@register.filter(name='get_item')
def get_item(dictionary, key):
    """
    Dictionary lookup by dynamic key.
    Usage:
        {{ my_dict|get_item:dynamic_key }}
    """
    if isinstance(dictionary, dict):
        return dictionary.get(key)
    return None


@register.filter(name='money')
def money(value, decimals=2):
    """
    Format an amount with thousands separators: 55000 -> "55,000.00".
    Usage (built in, no {% load %} needed):
        ETB {{ invoice.total_amount|money }}
    Empty values show as 0.00; anything that is not a number is returned unchanged.
    """
    from decimal import Decimal, InvalidOperation
    if value is None or value == '':
        value = 0
    try:
        number = Decimal(str(value))
        places = int(decimals)
    except (InvalidOperation, TypeError, ValueError):
        return value
    if not number.is_finite():
        return value
    return f"{number:,.{places}f}"


@register.filter(name='grade_label')
def grade_label(name):
    """
    A grade's name ready to show: "9" -> "Grade 9", while "Grade 9" and "KG 1" stay as they are.
    """
    name = str(name or '').strip()
    return f"Grade {name}" if name[:1].isdigit() else name

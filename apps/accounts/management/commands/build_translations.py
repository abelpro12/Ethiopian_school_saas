"""
Extract translatable strings and compile .mo files without GNU gettext.

    python manage.py build_translations            # update locale/*/django.po and compile .mo
    python manage.py build_translations --check    # fail if any string is untranslated (for CI)

Equivalent to `makemessages -l am` + `compilemessages`, for machines without
GNU gettext (e.g. Windows). Existing translations are kept; new strings are
added with an empty msgstr for a translator to fill in.
"""
import ast
import re
from pathlib import Path

import polib
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils.translation.template import templatize

GETTEXT_FUNCS = {'gettext', 'gettext_lazy', '_', 'ngettext', 'ngettext_lazy', 'pgettext', 'pgettext_lazy'}
# templatize() turns {% translate %} / {% blocktranslate %} into gettext()/ngettext()/pgettext() calls.
TEMPLATIZED_CALL = re.compile(r"\b(n?p?gettext)\((.*?)\)\s", re.S)


def _python_messages(path):
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except (SyntaxError, UnicodeDecodeError):
        return
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, 'id', None) or getattr(node.func, 'attr', None)
        if name not in GETTEXT_FUNCS:
            continue
        args = [a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else None for a in node.args]
        yield from _entry_from_args(name, args, f'{path}:{node.lineno}')


def _entry_from_args(func, args, occurrence):
    ctx = None
    if func.startswith('p'):
        ctx, args = (args[0] if args else None), args[1:]
    if func.startswith(('n', 'pn')) or func.startswith('ngettext') or func == 'npgettext':
        if len(args) >= 2 and args[0] and args[1]:
            yield (ctx, args[0], args[1], occurrence)
    elif args and args[0]:
        yield (ctx, args[0], None, occurrence)


def _template_messages(path, base):
    src = path.read_text(encoding='utf-8')
    if 'translate' not in src and 'trans ' not in src:
        return
    code = templatize(src, origin=str(path))
    for m in TEMPLATIZED_CALL.finditer(code):
        func = m.group(1)
        try:
            parsed = ast.parse(f'f({m.group(2)})').body[0].value
        except SyntaxError:
            continue
        args = [a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else None for a in parsed.args]
        yield from _entry_from_args(func, args, str(path.relative_to(base)))


class Command(BaseCommand):
    help = 'Extract translatable strings into locale/*/LC_MESSAGES/django.po and compile django.mo (no GNU gettext needed).'

    def add_arguments(self, parser):
        parser.add_argument('--check', action='store_true', help='Exit with an error if any message is untranslated.')
        parser.add_argument('--no-extract', action='store_true', help='Only compile existing .po files.')

    def handle(self, *args, **opts):
        base = Path(settings.BASE_DIR)
        found = {}
        if not opts['no_extract']:
            for folder in ('apps', 'core', 'config'):
                for py in (base / folder).rglob('*.py'):
                    if 'migrations' in py.parts or 'tests' in py.name:
                        continue
                    for ctx, msgid, plural, occ in _python_messages(py):
                        found.setdefault((ctx, msgid), [plural, []])[1].append(str(Path(occ).relative_to(base)) if ':' not in occ else occ.replace(str(base) + '\\', '').replace(str(base) + '/', ''))
            for tpl in (base / 'templates').rglob('*.html'):
                for ctx, msgid, plural, occ in _template_messages(tpl, base):
                    found.setdefault((ctx, msgid), [plural, []])[1].append(occ)

        untranslated_total = 0
        for code, _name in settings.LANGUAGES:
            if code == settings.LANGUAGE_CODE.split('-')[0]:
                continue
            po_path = base / 'locale' / code / 'LC_MESSAGES' / 'django.po'
            po_path.parent.mkdir(parents=True, exist_ok=True)
            po = polib.pofile(str(po_path), encoding='utf-8') if po_path.exists() else polib.POFile(encoding='utf-8')
            if not po.metadata:
                po.metadata = {'Content-Type': 'text/plain; charset=UTF-8', 'Content-Transfer-Encoding': '8bit', 'Language': code}
            if code == 'am':
                po.metadata.setdefault('Plural-Forms', 'nplurals=2; plural=(n > 1);')

            added = 0
            for (ctx, msgid), (plural, occurrences) in sorted(found.items(), key=lambda kv: kv[0][1]):
                entry = po.find(msgid, msgctxt=ctx) if ctx else po.find(msgid)
                if entry is None:
                    entry = polib.POEntry(msgid=msgid, msgctxt=ctx, msgstr='' if not plural else '')
                    if plural:
                        entry.msgid_plural = plural
                        entry.msgstr_plural = {0: '', 1: ''}
                    po.append(entry)
                    added += 1
                entry.occurrences = [(o.rsplit(':', 1)[0], o.rsplit(':', 1)[1] if ':' in o and o.rsplit(':', 1)[1].isdigit() else '') for o in sorted(set(occurrences))[:5]]
            po.save(str(po_path))

            untranslated = [e.msgid for e in po.untranslated_entries() if not e.obsolete]
            untranslated_total += len(untranslated)
            po.save_as_mofile(str(po_path.with_suffix('.mo')))
            self.stdout.write(f'{code}: {len(po.translated_entries())} translated, {len(untranslated)} untranslated, {added} new -> {po_path.with_suffix(".mo").relative_to(base)}')
            for msgid in untranslated[:20]:
                self.stdout.write(f'   untranslated: {msgid[:80]}')

        if opts['check'] and untranslated_total:
            raise CommandError(f'{untranslated_total} untranslated messages.')

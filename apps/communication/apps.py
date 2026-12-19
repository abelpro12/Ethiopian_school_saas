import os
import sys
import logging
from django.apps import AppConfig

logger = logging.getLogger(__name__)


class CommunicationConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.communication'
    label = 'communication'

    def ready(self):
        """
        Launches background Telegram Bot poller daemon when running as a web server.
        Safely avoids running duplicate threads during migrations, tests, or management commands.
        """
        # Skip for common non-server commands
        from django.conf import settings
        skip_commands = {
            'test', 'pytest', 'migrate', 'makemigrations', 'collectstatic',
            'sync_telegram_bot', 'shell', 'dumpdata', 'loaddata',
            'check', 'showmigrations', 'inspectdb'
        }
        if (
            any(cmd in str(arg).lower() for arg in sys.argv for cmd in skip_commands)
            or getattr(settings, 'TESTING', False)
            or bool(os.environ.get('PYTEST_CURRENT_TEST'))
        ):
            return

        # In Django runserver, the auto-reloader runs two processes:
        # the parent monitor process and the child execution process (which has RUN_MAIN='true').
        # Only start in child execution process or non-reloaded servers (gunicorn/uvicorn/waitress/etc).
        is_runserver = any('runserver' in arg for arg in sys.argv)
        is_main_worker = os.environ.get('RUN_MAIN') == 'true' or not is_runserver

        if is_main_worker:
            try:
                from django.conf import settings
                polling_enabled = getattr(settings, 'TELEGRAM_POLLING_ENABLED', False)
                if polling_enabled:
                    from apps.notifications.telegram_bot import TelegramBotHandler
                    token = TelegramBotHandler.get_token()
                    if token:
                        TelegramBotHandler.start_background_poller(interval=getattr(settings, 'TELEGRAM_POLL_INTERVAL', 5))
                else:
                    logger.debug("[Communication AppConfig] Telegram polling disabled (set TELEGRAM_POLLING_ENABLED=True to enable).")
            except Exception as e:
                logger.warning(f"[Communication AppConfig] Could not auto-start Telegram poller: {e}")

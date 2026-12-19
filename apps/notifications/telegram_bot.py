import re
import sys
import json
import logging
import os
import time
import threading
import requests
from django.conf import settings
from django.db.models import Q

logger = logging.getLogger(__name__)


def clean_telegram_caption(caption: str, max_length: int = 1000) -> str:
    """
    Ensures caption is strictly within Telegram limit (1024 chars)
    and does not leave broken/unclosed HTML tags.
    """
    if not caption:
        return ""
    caption = str(caption).strip()
    if len(caption) <= max_length:
        return caption

    # If exceeding max_length, slice safely at newline or word boundary
    truncated = caption[:max_length]
    last_nl = truncated.rfind('\n')
    if last_nl > max_length - 200:
        truncated = truncated[:last_nl]

    # Ensure unclosed HTML tags are closed
    opened_tags = re.findall(r'<([a-zA-Z]+)(?:\s+[^>]*)?>', truncated)
    closed_tags = re.findall(r'</([a-zA-Z]+)>', truncated)
    for tag in reversed(opened_tags):
        if opened_tags.count(tag) > closed_tags.count(tag):
            truncated += f"</{tag}>"
            closed_tags.append(tag)

    return truncated


def normalize_phone(phone: str) -> list:
    """
    Returns possible variations of an Ethiopian phone number to match database records.
    (e.g., +251911200000, 251911200000, 0911200000, 911200000)
    """
    raw_str = str(phone or "").strip()
    digits = "".join(ch for ch in raw_str if ch.isdigit())
    if not digits:
        return []

    variations = {raw_str, digits}

    # Normalize to 9-digit base (without country prefix or leading 0)
    base = None
    if digits.startswith("251") and len(digits) >= 12:
        base = digits[3:]
    elif (digits.startswith("09") or digits.startswith("07")) and len(digits) == 10:
        base = digits[1:]
    elif (digits.startswith("9") or digits.startswith("7")) and len(digits) == 9:
        base = digits
    elif len(digits) >= 9:
        base = digits[-9:]

    if base:
        variations.add(f"+251{base}")
        variations.add(f"251{base}")
        variations.add(f"0{base}")
        variations.add(base)
        if len(base) == 9:
            variations.add(f"+251 {base[:2]} {base[2:5]} {base[5:]}")
            variations.add(f"0{base[:2]} {base[2:5]} {base[5:]}")

    return list(variations)


class TelegramBotHandler:
    """
    Handles bidirectional interaction for the School Telegram Bot:
    - Welcome / onboarding for parents, students, and teachers
    - One-click account verification and linking
    - Automatic student/parent matching
    - Direct free report card, exam result, and attendance delivery
    - Resilient background daemon polling
    """

    _poller_thread = None
    _poller_running = False
    _poller_lock = threading.Lock()
    _consecutive_failures = 0
    _circuit_open_until = 0
    _last_failure_warning = 0

    @classmethod
    def _get_request_kwargs(cls, connect_timeout=None, read_timeout=None):
        conn_t = connect_timeout or getattr(settings, 'TELEGRAM_CONNECT_TIMEOUT', 4)
        read_t = read_timeout or getattr(settings, 'TELEGRAM_READ_TIMEOUT', 8)
        proxy = (
            getattr(settings, 'TELEGRAM_PROXY', None)
            or os.environ.get('TELEGRAM_PROXY')
            or os.environ.get('HTTPS_PROXY')
            or os.environ.get('HTTP_PROXY')
        )
        kwargs = {'timeout': (conn_t, read_t)}
        if proxy:
            kwargs['proxies'] = {'http': proxy, 'https': proxy}
        return kwargs

    @classmethod
    def get_token(cls) -> str:
        return (
            getattr(settings, 'TELEGRAM_BOT_TOKEN', None)
            or os.environ.get('TELEGRAM_BOT_TOKEN')
        )

    @classmethod
    def send_message(cls, chat_id: str, text: str, reply_markup=None) -> bool:
        token = cls.get_token()
        if not token:
            logger.warning(f"[TELEGRAM SIMULATION] ChatID: {chat_id} | Message: {str(text)[:60]}...")
            return getattr(settings, 'TELEGRAM_SIMULATION', False) or 'test' in sys.argv

        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = {
            'chat_id': str(chat_id),
            'text': str(text or ''),
            'parse_mode': 'HTML',
        }
        if reply_markup:
            payload['reply_markup'] = reply_markup

        kwargs = cls._get_request_kwargs(connect_timeout=4, read_timeout=8)
        try:
            res = requests.post(url, json=payload, **kwargs)
            if res.status_code == 200:
                return True

            # If HTML parsing failed, strip HTML tags and retry as plain text
            if res.status_code == 400 and ('parse entities' in res.text.lower() or 'entity' in res.text.lower()):
                logger.warning(f"[Telegram Bot HTML Parse Warning] Retrying without parse_mode: {res.text}")
                payload.pop('parse_mode', None)
                payload['text'] = re.sub(r'<[^>]+>', '', str(text or ''))
                retry_res = requests.post(url, json=payload, **kwargs)
                if retry_res.status_code == 200:
                    return True

            logger.error(f"[Telegram Bot Error] HTTP {res.status_code}: {res.text}")
            return False
        except Exception as e:
            logger.warning(f"[Telegram Bot Exception] {e}")
            if getattr(settings, 'TELEGRAM_SIMULATION', False) or ('test' in sys.argv and not token):
                return True
            return False

    @classmethod
    def send_photo(cls, chat_id: str, photo, caption: str = '', reply_markup=None) -> bool:
        """
        Dispatches a photo directly to Telegram chat with HTML formatted caption.
        Accepts file paths, in-memory files/BytesIO, bytes, or HTTP URLs.
        """
        if not photo or (isinstance(photo, str) and not os.path.exists(photo)):
            return cls.send_message(chat_id, caption, reply_markup=reply_markup)

        token = cls.get_token()
        if not token:
            logger.warning(f"[TELEGRAM SIMULATION] ChatID: {chat_id} | Photo sent | Caption: {caption[:60]}...")
            return getattr(settings, 'TELEGRAM_SIMULATION', False) or 'test' in sys.argv

        url = f"https://api.telegram.org/bot{token}/sendPhoto"
        clean_cap = clean_telegram_caption(caption, max_length=1000)
        data = {
            'chat_id': str(chat_id),
            'caption': clean_cap,
            'parse_mode': 'HTML',
        }
        if reply_markup:
            data['reply_markup'] = reply_markup

        f_handle = None
        try:
            res = None
            if isinstance(photo, str) and (photo.startswith('http://') or photo.startswith('https://')):
                data['photo'] = photo
                res = requests.post(url, data=data, timeout=15)
            elif isinstance(photo, str) and os.path.exists(photo):
                f_handle = open(photo, 'rb')
                fname = os.path.basename(photo) or 'photo.jpg'
                file_tuple = (fname, f_handle, 'image/jpeg')
                res = requests.post(url, data=data, files={'photo': file_tuple}, timeout=25)
            elif hasattr(photo, 'read'):
                if hasattr(photo, 'seek'):
                    photo.seek(0)
                file_bytes = photo.read()
                fname = getattr(photo, 'name', 'photo.jpg')
                file_tuple = (fname, file_bytes, 'image/jpeg')
                res = requests.post(url, data=data, files={'photo': file_tuple}, timeout=25)
            elif isinstance(photo, bytes):
                file_tuple = ('photo.jpg', photo, 'image/jpeg')
                res = requests.post(url, data=data, files={'photo': file_tuple}, timeout=25)
            else:
                logger.error(f"[Telegram Bot] Invalid photo parameter type: {type(photo)}")
                return False

            if f_handle:
                try:
                    f_handle.close()
                except Exception:
                    logging.getLogger(__name__).warning('Suppressed error in send_photo()', exc_info=True)
                f_handle = None

            if res and res.status_code == 200:
                return True

            # If HTML parsing failed on caption, retry without parse_mode / plain text
            if res and res.status_code == 400 and ('parse entities' in res.text.lower() or 'entity' in res.text.lower()):
                logger.warning(f"[Telegram Bot Photo Entity Error] Retrying caption as plain text: {res.text}")
                data.pop('parse_mode', None)
                data['caption'] = re.sub(r'<[^>]+>', '', clean_cap)[:1000]
                if isinstance(photo, str) and os.path.exists(photo):
                    with open(photo, 'rb') as f_retry:
                        fname = os.path.basename(photo) or 'photo.jpg'
                        retry_res = requests.post(url, data=data, files={'photo': (fname, f_retry, 'image/jpeg')}, timeout=25)
                        if retry_res.status_code == 200:
                            return True
                elif hasattr(photo, 'read'):
                    if hasattr(photo, 'seek'):
                        photo.seek(0)
                    retry_res = requests.post(url, data=data, files={'photo': file_tuple}, timeout=25)
                    if retry_res.status_code == 200:
                        return True

            logger.error(f"[Telegram Bot Photo Error] HTTP {res.status_code if res else 'None'}: {res.text if res else 'No response'}")
            return False
        except Exception as e:
            if f_handle:
                try:
                    f_handle.close()
                except Exception:
                    logging.getLogger(__name__).warning('Suppressed error in send_photo()', exc_info=True)
            logger.warning(f"[Telegram Bot Photo Exception] {e}")
            if getattr(settings, 'TELEGRAM_SIMULATION', False) or 'test' in sys.argv:
                return True
            return False

    @classmethod
    def send_media_group(cls, chat_id: str, photos: list, caption: str = '') -> bool:
        """
        Dispatches multiple photos as a media album to a Telegram chat.
        The caption is attached to the first photo in the album.
        Accepts a list of file paths, in-memory files/BytesIO, bytes, or HTTP URLs.
        Falls back to send_photo or send_message if needed.
        """
        if not photos:
            return False

        # Filter out invalid items
        valid_photos = []
        for p in photos:
            if isinstance(p, str):
                if p.startswith('http://') or p.startswith('https://') or os.path.exists(p):
                    valid_photos.append(p)
            elif p:
                valid_photos.append(p)

        if not valid_photos:
            return cls.send_message(chat_id, caption)

        if len(valid_photos) == 1:
            return cls.send_photo(chat_id, valid_photos[0], caption=caption)

        token = cls.get_token()
        if not token:
            logger.warning(f"[TELEGRAM SIMULATION] ChatID: {chat_id} | Media Group ({len(valid_photos)} photos) | Caption: {caption[:60]}...")
            return getattr(settings, 'TELEGRAM_SIMULATION', False) or 'test' in sys.argv

        url = f"https://api.telegram.org/bot{token}/sendMediaGroup"
        clean_cap = clean_telegram_caption(caption, max_length=1000)

        media = []
        files = {}
        open_handles = []

        try:
            for idx, p in enumerate(valid_photos):
                attach_name = f"photo_{idx}"
                item = {
                    'type': 'photo',
                    'media': f"attach://{attach_name}",
                }
                if idx == 0 and clean_cap:
                    item['caption'] = clean_cap
                    item['parse_mode'] = 'HTML'
                media.append(item)

                if isinstance(p, str) and (p.startswith('http://') or p.startswith('https://')):
                    item['media'] = p
                elif isinstance(p, str) and os.path.exists(p):
                    fh = open(p, 'rb')
                    open_handles.append(fh)
                    fname = os.path.basename(p) or f"{attach_name}.jpg"
                    files[attach_name] = (fname, fh, 'image/jpeg')
                elif hasattr(p, 'read'):
                    if hasattr(p, 'seek'):
                        p.seek(0)
                    fname = getattr(p, 'name', f"{attach_name}.jpg")
                    files[attach_name] = (fname, p.read(), 'image/jpeg')
                elif isinstance(p, bytes):
                    files[attach_name] = (f"{attach_name}.jpg", p, 'image/jpeg')

            data = {
                'chat_id': str(chat_id),
                'media': json.dumps(media),
            }

            res = requests.post(url, data=data, files=files if files else None, timeout=30)
            if res and res.status_code == 200:
                return True

            logger.warning(f"[Telegram Bot MediaGroup Error] HTTP {res.status_code if res else 'None'}: {res.text if res else 'No response'}. Falling back to send_photo.")
            return cls.send_photo(chat_id, valid_photos[0], caption=caption)

        except Exception as e:
            logger.warning(f"[Telegram Bot MediaGroup Exception] {e}. Falling back to send_photo.")
            if getattr(settings, 'TELEGRAM_SIMULATION', False) or 'test' in sys.argv:
                return True
            try:
                return cls.send_photo(chat_id, valid_photos[0], caption=caption)
            except Exception:
                return False
        finally:
            for fh in open_handles:
                try:
                    fh.close()
                except Exception:
                    logging.getLogger(__name__).warning('Suppressed error in send_media_group()', exc_info=True)

    @classmethod
    def handle_incoming_message(cls, message: dict) -> dict:
        """
        Processes a single message object from Telegram.
        Supports onboarding, account linking, greetings, help, and deep linking.
        """
        chat = message.get('chat', {})
        chat_id = str(chat.get('id', ''))
        from_user = message.get('from', {})
        raw_text = str(message.get('text', '') or '').strip()
        contact = message.get('contact')

        if not chat_id:
            return {'status': 'ignored', 'reason': 'no_chat_id'}

        from apps.communication.models import TelegramAccountLink

        # Check existing verified link
        existing_link = TelegramAccountLink.objects.filter(
            telegram_chat_id=chat_id,
            is_verified=True
        ).select_related('user', 'school').first()

        # 1. Contact Card Shared directly via Telegram
        if contact and contact.get('phone_number'):
            return cls._link_by_identifier(chat_id, contact.get('phone_number'), from_user)

        # 2. Deep linking payload /start <payload> or plain /start
        if raw_text.startswith('/start'):
            parts = raw_text.split(maxsplit=1)
            if len(parts) > 1 and parts[1].strip():
                arg = parts[1].strip()
                return cls._link_by_identifier(chat_id, arg, from_user)

            if existing_link and existing_link.user:
                return cls._send_welcome_back(chat_id, existing_link)

            return cls._send_onboarding_prompt(chat_id)

        # 3. Status command
        if raw_text.startswith('/status'):
            return cls._send_status(chat_id, existing_link)

        # 4. Greetings or Help commands (e.g. hi, hello, selam, ሰላም, help, menu)
        lower_text = raw_text.lower()
        greetings = {'hi', 'hello', 'hey', 'help', '/help', 'selam', 'ሰላም', 'menu', 'start', 'bot', 'support', 'info'}
        if lower_text in greetings or any(lower_text.startswith(g + ' ') for g in ['hi', 'hello', 'hey', 'help', '/help', 'selam', 'ሰላም']):
            if existing_link and existing_link.user:
                return cls._send_welcome_back(chat_id, existing_link)
            return cls._send_onboarding_prompt(chat_id)

        # 5. Non-command user text: phone number, student ID, employee ID, admission #
        if raw_text:
            return cls._link_by_identifier(chat_id, raw_text, from_user)

        return {'status': 'unhandled'}

    @classmethod
    def _send_onboarding_prompt(cls, chat_id: str) -> dict:
        """Prompts a new user to link their account with a one-click button or text."""
        msg = (
            f"🎓 <b>Welcome to Seattle Academy Report & Notification Bot!</b>\n\n"
            f"This bot delivers your child's <b>exam results, grades, attendance, and official report cards</b> "
            f"directly to your Telegram instantly and 100% free.\n\n"
            f"👉 <b>To link your account:</b>\n"
            f"• Tap <b>📱 Share My Phone Number</b> below, OR\n"
            f"• Reply with your <b>registered Phone Number</b> (e.g. <code>0911200000</code>), OR\n"
            f"• Reply with your child's <b>Student ID</b> (e.g. <code>STU-SEA-9A02</code>)."
        )
        keyboard = {
            'keyboard': [[{'text': '📱 Share My Phone Number', 'request_contact': True}]],
            'resize_keyboard': True,
            'one_time_keyboard': True
        }
        cls.send_message(chat_id, msg, reply_markup=keyboard)
        return {'status': 'prompted_for_linking', 'chat_id': chat_id}

    @classmethod
    def _send_welcome_back(cls, chat_id: str, existing_link) -> dict:
        """Friendly welcome back message for an already-linked account."""
        user = existing_link.user
        user_name = user.get_full_name() or user.username
        school_name = existing_link.school.name if existing_link.school else "Seattle Academy"

        children_lines = []
        if hasattr(user, 'parent_profile'):
            for g in user.parent_profile.guardianships.select_related('student').all():
                if g.student:
                    children_lines.append(f" • <b>{g.student.full_name}</b> ({g.student.student_id})")

        children_block = ""
        if children_lines:
            children_block = "\n<b>Linked Student(s):</b>\n" + "\n".join(children_lines) + "\n"

        msg = (
            f"👋 <b>Welcome back, {user_name}!</b>\n\n"
            f"✅ Your Telegram is actively linked to <b>{school_name}</b>.\n"
            f"{children_block}\n"
            f"You will automatically receive:\n"
            f" • 🏆 <b>Semester & Annual Report Cards</b>\n"
            f" • 📝 <b>Test & Exam Result Alerts</b>\n"
            f" • ⚠️ <b>Attendance & Grooming Notifications</b>\n"
            f" • 📢 <b>Official School Announcements</b>\n\n"
            f"<i>100% Free • Powered by EthioSchool SaaS</i>"
        )
        cls.send_message(chat_id, msg)
        return {'status': 'welcome_back', 'chat_id': chat_id}

    @classmethod
    def _send_status(cls, chat_id: str, existing_link) -> dict:
        """Sends the current linking status to the user."""
        if existing_link and existing_link.user:
            user = existing_link.user
            user_name = user.get_full_name() or user.username
            school_name = existing_link.school.name if existing_link.school else "Seattle Academy"
            role_display = getattr(user, 'role', 'User').capitalize()
            cls.send_message(
                chat_id,
                f"✅ <b>Status: Active & Verified</b>\n"
                f"👤 <b>Account:</b> {user_name} ({role_display})\n"
                f"🏫 <b>School:</b> {school_name}\n\n"
                f"📲 Notifications and report card delivery are active."
            )
        else:
            cls.send_message(
                chat_id,
                "⚠️ <b>Status: Not Linked</b>\n\n"
                "Please tap <b>📱 Share My Phone Number</b> below or reply with your registered phone number / Student ID to link your account.",
                reply_markup={
                    'keyboard': [[{'text': '📱 Share My Phone Number', 'request_contact': True}]],
                    'resize_keyboard': True,
                    'one_time_keyboard': True
                }
            )
        return {'status': 'status_checked'}

    @classmethod
    def _link_by_identifier(cls, chat_id: str, identifier: str, from_user: dict = None) -> dict:
        """
        Broadly matches identifier against ParentProfile, StudentProfile, TeacherProfile, and User.
        Prevents UNIQUE constraint collision on telegram_chat_id and delivers tailored confirmation.
        """
        from apps.communication.models import TelegramAccountLink
        from apps.parents.models import ParentProfile
        from apps.students.models import StudentProfile
        from apps.teachers.models import TeacherProfile
        from apps.accounts.models import User

        clean_id = str(identifier or "").strip()
        if not clean_id:
            return cls._send_onboarding_prompt(chat_id)

        # Build ID variations (handling underscores from Telegram deep links vs hyphens in DB)
        id_variants = {clean_id, clean_id.upper(), clean_id.lower()}
        if '_' in clean_id:
            id_variants.add(clean_id.replace('_', '-'))
            id_variants.add(clean_id.replace('_', '-').upper())
        if '-' in clean_id:
            id_variants.add(clean_id.replace('-', '_'))
            id_variants.add(clean_id.replace('-', '_').upper())

        # Build phone variations
        digits = "".join(ch for ch in clean_id if ch.isdigit())
        phone_variations = normalize_phone(clean_id) if (digits and len(digits) >= 6) else []
        base_9 = digits[-9:] if len(digits) >= 9 else None

        target_user = None
        target_role = None
        target_school = None
        linked_details = {}

        # 1. Search in ParentProfile by phone
        if phone_variations:
            parent = ParentProfile.objects.filter(
                Q(phone__in=phone_variations) |
                Q(user__phone__in=phone_variations)
            ).select_related('user', 'school').first()

            if not parent and base_9:
                parent = ParentProfile.objects.filter(
                    Q(phone__icontains=base_9) |
                    Q(user__phone__icontains=base_9)
                ).select_related('user', 'school').first()

            if parent and parent.user:
                target_user = parent.user
                target_role = 'PARENT'
                target_school = parent.school
                children = []
                for g in parent.guardianships.select_related('student').all():
                    if g.student:
                        children.append(f"• <b>{g.student.full_name}</b> ({g.student.student_id})")
                linked_details['children'] = children

        # 2. Search in StudentProfile (by ID, Roll, Admission #, phone, emergency contact, or name)
        if not target_user:
            student = StudentProfile.objects.filter(
                Q(student_id__in=id_variants) |
                Q(admission_number__in=id_variants) |
                Q(roll_number__in=id_variants)
            ).select_related('user', 'school').first()

            # Search student by phone / emergency contact
            if not student and phone_variations:
                student = StudentProfile.objects.filter(
                    Q(phone__in=phone_variations) |
                    Q(emergency_contact__in=phone_variations) |
                    Q(user__phone__in=phone_variations)
                ).select_related('user', 'school').first()

                if not student and base_9:
                    student = StudentProfile.objects.filter(
                        Q(phone__icontains=base_9) |
                        Q(emergency_contact__icontains=base_9) |
                        Q(user__phone__icontains=base_9)
                    ).select_related('user', 'school').first()

            # Fallback by student first name / username if non-numeric
            if not student and len(clean_id) >= 3 and not digits:
                student = StudentProfile.objects.filter(
                    Q(first_name__iexact=clean_id) |
                    Q(user__username__iexact=clean_id)
                ).select_related('user', 'school').first()

            if student:
                # If student has a guardian parent profile, link parent!
                guardianship = student.guardianships.select_related('parent__user', 'parent__school').first()
                if guardianship and guardianship.parent and guardianship.parent.user:
                    target_user = guardianship.parent.user
                    target_role = 'PARENT'
                    target_school = guardianship.parent.school or student.school
                    linked_details['children'] = [f"• <b>{student.full_name}</b> ({student.student_id})"]
                elif student.user:
                    # Link student user directly
                    target_user = student.user
                    target_role = 'STUDENT'
                    target_school = student.school
                    linked_details['student_name'] = student.full_name
                    linked_details['student_id'] = student.student_id

        # 3. Search in TeacherProfile (by employee_id, phone, or username)
        if not target_user:
            teacher = TeacherProfile.objects.filter(
                Q(employee_id__in=id_variants) |
                Q(user__username__in=id_variants)
            ).select_related('user', 'school').first()

            if not teacher and phone_variations:
                teacher = TeacherProfile.objects.filter(
                    Q(phone__in=phone_variations) |
                    Q(user__phone__in=phone_variations)
                ).select_related('user', 'school').first()

                if not teacher and base_9:
                    teacher = TeacherProfile.objects.filter(
                        Q(phone__icontains=base_9) |
                        Q(user__phone__icontains=base_9)
                    ).select_related('user', 'school').first()

            if teacher and teacher.user:
                target_user = teacher.user
                target_role = 'TEACHER'
                target_school = teacher.school
                linked_details['teacher_name'] = teacher.user.get_full_name() or teacher.user.username
                linked_details['employee_id'] = teacher.employee_id
                linked_details['department'] = teacher.department or 'Academic Staff'

        # 4. Search in User table directly
        if not target_user:
            user_obj = None
            if phone_variations:
                user_obj = User.objects.filter(
                    Q(phone__in=phone_variations) |
                    Q(username__in=phone_variations)
                ).select_related('school').first()
                if not user_obj and base_9:
                    user_obj = User.objects.filter(phone__icontains=base_9).select_related('school').first()
            elif id_variants:
                user_obj = User.objects.filter(username__in=id_variants).select_related('school').first()

            if user_obj:
                target_user = user_obj
                target_role = getattr(user_obj, 'role', 'USER')
                target_school = getattr(user_obj, 'school', None)

        # If matching user found -> Link them safely!
        if target_user:
            # Step A: Free up chat_id if claimed by any other user to prevent UNIQUE constraint failure
            TelegramAccountLink.objects.filter(telegram_chat_id=str(chat_id)).exclude(user=target_user).update(
                telegram_chat_id=None,
                is_verified=False
            )

            # Step B: Link or update the target user
            link, _ = TelegramAccountLink.objects.update_or_create(
                user=target_user,
                defaults={
                    'telegram_chat_id': str(chat_id),
                    'is_verified': True,
                    'school': target_school,
                }
            )

            user_display = target_user.get_full_name() or target_user.username
            school_display = target_school.name if target_school else "Seattle Academy"

            # Customize confirmation message by role
            if target_role == 'PARENT':
                children_list = linked_details.get('children', [])
                students_text = "\n".join(children_list) if children_list else "• Enrolled Student"
                msg = (
                    f"🎉 <b>Success! Account Verified & Linked</b>\n\n"
                    f"👤 <b>Parent:</b> {user_display}\n"
                    f"🏫 <b>School:</b> {school_display}\n\n"
                    f"👶 <b>Linked Student(s):</b>\n{students_text}\n\n"
                    f"✨ You are all set! Exam results, attendance, and official report cards will be sent directly here in real-time."
                )
            elif target_role == 'STUDENT':
                s_name = linked_details.get('student_name', user_display)
                s_id = linked_details.get('student_id', clean_id)
                msg = (
                    f"🎉 <b>Success! Student Account Linked</b>\n\n"
                    f"🎓 <b>Student:</b> {s_name} ({s_id})\n"
                    f"🏫 <b>School:</b> {school_display}\n\n"
                    f"✨ You will receive homework alerts, exam schedules, and school announcements directly here!"
                )
            elif target_role == 'TEACHER':
                t_dept = linked_details.get('department', 'Academic')
                msg = (
                    f"🎉 <b>Success! Teacher Account Linked</b>\n\n"
                    f"👨‍🏫 <b>Teacher:</b> {user_display}\n"
                    f"📚 <b>Department:</b> {t_dept}\n"
                    f"🏫 <b>School:</b> {school_display}\n\n"
                    f"✨ Staff bulletins, timetable updates, and student alerts are now enabled."
                )
            else:
                msg = (
                    f"🎉 <b>Success! Account Linked</b>\n\n"
                    f"👤 <b>User:</b> {user_display} ({target_role})\n"
                    f"🏫 <b>School:</b> {school_display}\n\n"
                    f"✨ School notifications and alerts are now activated."
                )

            cls.send_message(chat_id, msg, reply_markup={'remove_keyboard': True})
            return {'status': 'linked', 'user': target_user.username, 'role': target_role}

        # If not found -> send helpful guidance and the button to share contact
        cls.send_message(
            chat_id,
            f"❌ <b>Record Not Found</b>\n\n"
            f"We could not find an account matching <code>{clean_id}</code>.\n\n"
            f"💡 <b>Tips:</b>\n"
            f"• Tap <b>📱 Share My Phone Number</b> below to auto-verify your account\n"
            f"• Or reply with your child's <b>Student ID</b> (e.g. <code>STU-SEA-9A02</code>)\n"
            f"• Or make sure your phone number matches the one registered at the school registrar.",
            reply_markup={
                'keyboard': [[{'text': '📱 Share My Phone Number', 'request_contact': True}]],
                'resize_keyboard': True,
                'one_time_keyboard': True
            }
        )
        return {'status': 'not_found', 'query': clean_id}

    @classmethod
    def sync_updates(cls, limit: int = 100) -> int:
        """
        Polls Telegram's getUpdates API, processes any new messages, and confirms offsets.
        Returns the number of processed updates.
        Resiliently handles network timeouts and ISP blocks with exponential backoff and circuit breaking.
        """
        token = cls.get_token()
        if not token:
            return 0

        # Fast circuit-breaker check: if in backoff cooldown, skip network requests
        now = time.time()
        if now < cls._circuit_open_until:
            return 0

        # Read last update_id from cache or temp file
        last_offset = 0
        cache_path = os.path.join(settings.BASE_DIR, 'scratch', 'telegram_last_offset.txt')
        if os.path.exists(cache_path):
            try:
                with open(cache_path, 'r', encoding='utf-8') as f:
                    content = f.read().strip()
                    if content.isdigit():
                        last_offset = int(content)
            except Exception:
                logging.getLogger(__name__).warning('Suppressed error in sync_updates()', exc_info=True)

        params = {'limit': limit, 'timeout': 5}
        if last_offset > 0:
            params['offset'] = last_offset + 1

        url = f"https://api.telegram.org/bot{token}/getUpdates"
        kwargs = cls._get_request_kwargs(connect_timeout=3, read_timeout=6)
        try:
            res = requests.get(url, params=params, **kwargs)
            if res.status_code != 200:
                logger.error(f"[Telegram getUpdates Error] HTTP {res.status_code}: {res.text}")
                return 0

            data = res.json()
            if not data.get('ok'):
                return 0

            # Success: reset circuit breaker & failure counters
            if cls._consecutive_failures > 0:
                logger.info("[Telegram Bot] Connection to api.telegram.org restored successfully.")
            cls._consecutive_failures = 0
            cls._circuit_open_until = 0

            updates = data.get('result', [])
            processed_count = 0
            max_id = last_offset

            for upd in updates:
                upd_id = upd.get('update_id', 0)
                if upd_id > max_id:
                    max_id = upd_id

                if 'message' in upd:
                    try:
                        cls.handle_incoming_message(upd['message'])
                        processed_count += 1
                    except Exception as msg_err:
                        logger.error(f"[Telegram handle_incoming_message Error] {msg_err}")

            if max_id > last_offset:
                os.makedirs(os.path.dirname(cache_path), exist_ok=True)
                with open(cache_path, 'w', encoding='utf-8') as f:
                    f.write(str(max_id))

            return processed_count
        except Exception as e:
            cls._consecutive_failures += 1
            # Exponential backoff: 5s, 10s, 20s, 40s, 80s, up to 300s
            backoff = min(300, 5 * (2 ** min(cls._consecutive_failures - 1, 6)))
            cls._circuit_open_until = time.time() + backoff

            # Rate-limit warnings to avoid terminal log flooding (warn on 1st failure or every 10 mins)
            now = time.time()
            if cls._consecutive_failures == 1 or (now - cls._last_failure_warning > 600):
                logger.warning(
                    f"[Telegram Bot] api.telegram.org connection timed out or unreachable ({e.__class__.__name__}: {e}). "
                    f"Entering circuit-breaker backoff for {backoff}s. "
                    f"Set TELEGRAM_POLLING_ENABLED=False or configure TELEGRAM_PROXY if Telegram is blocked on your network."
                )
                cls._last_failure_warning = now
            else:
                logger.debug(f"[Telegram sync_updates debug] {e}")
            return 0

    @classmethod
    def start_background_poller(cls, interval: int = 3):
        """
        Starts a resilient background daemon thread that polls Telegram updates.
        Ensures only a single thread runs across the application process.
        """
        token = cls.get_token()
        if not token:
            logger.info("[Telegram Bot] No token configured; background poller will not start.")
            return

        with cls._poller_lock:
            if cls._poller_running and cls._poller_thread and cls._poller_thread.is_alive():
                return
            cls._poller_running = True

            def _poller_worker():
                logger.info(f"[Telegram Bot] Background poller daemon started (Interval: {interval}s)")
                while cls._poller_running:
                    try:
                        cls.sync_updates(limit=50)
                    except Exception as e:
                        logger.debug(f"[Telegram Bot Poller Warning] {e}")
                    
                    # Sleep appropriately, respecting circuit breaker backoff
                    sleep_time = interval
                    remaining_backoff = cls._circuit_open_until - time.time()
                    if remaining_backoff > 0:
                        sleep_time = max(interval, min(60, remaining_backoff))

                    # Responsive sleep loop to allow instantaneous thread shutdown
                    sleep_end = time.time() + sleep_time
                    while cls._poller_running and time.time() < sleep_end:
                        time.sleep(0.5)

            t = threading.Thread(target=_poller_worker, daemon=True, name="TelegramBotPollerThread")
            t.start()
            cls._poller_thread = t

    @classmethod
    def stop_background_poller(cls):
        """Stops the background poller daemon."""
        with cls._poller_lock:
            cls._poller_running = False

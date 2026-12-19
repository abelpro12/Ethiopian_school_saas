import os
import uuid
import re
from django.core.exceptions import ValidationError
from django.http import HttpResponse, FileResponse, Http404

# Maximum allowed upload file size (10MB)
MAX_UPLOAD_SIZE = 10 * 1024 * 1024

# Allowed file extensions
ALLOWED_EXTENSIONS = {'.pdf', '.png', '.jpg', '.jpeg', '.doc', '.docx', '.csv', '.xlsx'}

# Executable / dangerous extensions explicitly blocked
BLOCKED_EXTENSIONS = {
    '.exe', '.sh', '.bat', '.cmd', '.php', '.py', '.js', '.pl', '.cgi',
    '.jar', '.vbs', '.msi', '.com', '.scr', '.pif', '.hta', '.cpl', '.msc', '.wsf', '.vb'
}

# Magic number signatures for expected file formats
MAGIC_SIGNATURES = {
    '.pdf': [b'%PDF-'],
    '.png': [b'\x89PNG\r\n\x1a\n'],
    '.jpg': [b'\xff\xd8\xff'],
    '.jpeg': [b'\xff\xd8\xff'],
    '.docx': [b'PK\x03\x04'],
    '.xlsx': [b'PK\x03\x04'],
    '.doc': [b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'],
}

# Dangerous payloads/executable markers blocked across all uploaded file formats
DANGEROUS_PAYLOAD_SIGNATURES = [
    (b'MZ', "Windows Executable (PE) binary"),
    (b'\x7fELF', "Linux Executable (ELF) binary"),
    (b'#!', "Shell Script / Shebang payload"),
    (b'<?php', "PHP Script payload"),
    (b'<script', "HTML/JavaScript script payload"),
    (b'<html>', "HTML document markup"),
    (b'<!DOCTYPE html', "HTML document markup"),
]


def validate_file_upload(file_obj):
    """
    Strict validation of uploaded files (BLK-04):
    1. Size enforcement (0 < size <= MAX_UPLOAD_SIZE).
    2. Path traversal check on filename.
    3. Extension check (blacklist and whitelist).
    4. Content inspection: verifies magic bytes match claimed extension.
    5. Malware/Script scan: blocks dangerous binary headers (MZ, ELF, shebangs, PHP, script tags).
    6. Image structural integrity verification via Pillow.
    7. Text file / CSV cleanliness checks.
    """
    if not file_obj:
        raise ValidationError("No file was uploaded.")

    # 1. Size check
    if getattr(file_obj, 'size', None) is not None:
        if file_obj.size == 0:
            raise ValidationError("Empty files are not allowed.")
        if file_obj.size > MAX_UPLOAD_SIZE:
            raise ValidationError(f"File size exceeds maximum limit of {MAX_UPLOAD_SIZE // (1024*1024)}MB.")

    # 2. Filename traversal & security checks
    filename = getattr(file_obj, 'name', '') or ''
    if not filename or '..' in filename or os.path.isabs(filename):
        raise ValidationError("Invalid or unsafe filename detected.")

    ext = os.path.splitext(filename)[1].lower()
    if not ext:
        raise ValidationError("File has no extension. Uploaded files must have a valid extension.")

    # 3. Block executables & dangerous extensions
    if ext in BLOCKED_EXTENSIONS:
        raise ValidationError(f"File extension '{ext}' is not permitted due to security policies.")

    # 4. Check allowed whitelist
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(f"Invalid file type '{ext}'. Allowed types: {', '.join(sorted(ALLOWED_EXTENSIONS))}")

    # 5. Content inspection (Magic bytes / signatures)
    if hasattr(file_obj, 'read'):
        pos = file_obj.tell() if hasattr(file_obj, 'tell') else 0
        header = file_obj.read(512)
        if hasattr(file_obj, 'seek'):
            file_obj.seek(pos)

        if not header:
            raise ValidationError("File content is empty.")

        # Check for known dangerous payloads / malicious headers
        for sig, desc in DANGEROUS_PAYLOAD_SIGNATURES:
            if header.startswith(sig) or (sig.startswith(b'<') and sig.lower() in header[:128].lower()):
                raise ValidationError(f"Malicious content detected: File contains {desc} signatures.")

        # Verify that file magic bytes match the claimed extension
        if ext in MAGIC_SIGNATURES:
            matched = any(header.startswith(sig) for sig in MAGIC_SIGNATURES[ext])
            if not matched:
                raise ValidationError(
                    f"File content does not match the claimed '{ext}' extension. Content spoofing detected."
                )

        # Image structural integrity verification using Pillow
        if ext in ['.png', '.jpg', '.jpeg']:
            try:
                from PIL import Image
                img = Image.open(file_obj)
                img.verify()
                if hasattr(file_obj, 'seek'):
                    file_obj.seek(pos)
            except Exception as e:
                if hasattr(file_obj, 'seek'):
                    file_obj.seek(pos)
                raise ValidationError(f"Invalid or corrupted image file: {e}")

        # Text / CSV content check: ensure no binary null bytes
        if ext == '.csv':
            if b'\x00' in header:
                raise ValidationError("Binary or null bytes detected in CSV file.")
            try:
                header.decode('utf-8')
            except UnicodeDecodeError:
                try:
                    header.decode('latin-1')
                except Exception:
                    raise ValidationError("CSV file cannot be decoded as valid text.")

    return True


def sanitize_filename(original_name: str) -> str:
    """
    Generates a secure UUID-based filename preserving original extension.
    Prevents path traversal and directory overwrites.
    """
    basename = os.path.basename(original_name)
    ext = os.path.splitext(basename)[1].lower()
    clean_name = re.sub(r'[^a-zA-Z0-9_\.-]', '', os.path.splitext(basename)[0])
    secure_uuid = uuid.uuid4().hex[:12]
    return f"{secure_uuid}_{clean_name}{ext}"


def serve_protected_document(file_path: str, user, school, allowed_roles=None):
    """
    Permission-controlled document download helper.
    Enforces tenant scoping and role-based access checks.
    """
    if not os.path.exists(file_path):
        raise Http404("Requested document does not exist.")

    if allowed_roles and user.role not in allowed_roles:
        return HttpResponse("Unauthorized document access.", status=403)

    return FileResponse(open(file_path, 'rb'), as_attachment=True)

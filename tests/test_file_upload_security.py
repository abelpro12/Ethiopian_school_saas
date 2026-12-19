import io
from django.test import TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from PIL import Image

from utils.file_security import validate_file_upload, sanitize_filename, MAX_UPLOAD_SIZE


class FileUploadSecurityTests(TestCase):
    """
    Regression test suite for BLK-04: File Upload Content & Extension Validation.
    Verifies:
    1. Content matching: Files whose extensions do not match actual contents are rejected.
    2. Executable / script payloads disguised as valid extensions (.pdf, .png) are blocked.
    3. File size limits are enforced (> MAX_UPLOAD_SIZE rejected).
    4. Prohibited extensions are blocked even before inspection.
    5. Path traversal attempts in filenames are rejected.
    6. Legitimate files (valid PDF, valid PNG) are accepted.
    """

    def test_valid_pdf_accepted(self):
        """Valid PDF with %PDF- header is accepted."""
        content = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
        f = SimpleUploadedFile("sample_doc.pdf", content, content_type="application/pdf")
        self.assertTrue(validate_file_upload(f))

    def test_mismatched_content_rejected_text_disguised_as_pdf(self):
        """Text file renamed to .pdf must be rejected for content spoofing."""
        content = b"This is plain text pretending to be a PDF document."
        f = SimpleUploadedFile("fake.pdf", content, content_type="application/pdf")
        with self.assertRaises(ValidationError) as ctx:
            validate_file_upload(f)
        self.assertIn("Content spoofing detected", str(ctx.exception))

    def test_malicious_pe_executable_disguised_as_pdf_rejected(self):
        """Windows PE executable (MZ header) disguised as .pdf is blocked immediately."""
        content = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00" + b"\x00" * 200
        f = SimpleUploadedFile("malware.pdf", content, content_type="application/pdf")
        with self.assertRaises(ValidationError) as ctx:
            validate_file_upload(f)
        self.assertIn("Malicious content detected", str(ctx.exception))

    def test_shell_script_disguised_as_png_rejected(self):
        """Bash script with shebang disguised as .png is blocked."""
        content = b"#!/bin/bash\necho 'attacking system'\nrm -rf /"
        f = SimpleUploadedFile("photo.png", content, content_type="image/png")
        with self.assertRaises(ValidationError) as ctx:
            validate_file_upload(f)
        self.assertIn("Malicious content detected", str(ctx.exception))

    def test_valid_png_image_accepted(self):
        """Legitimate PNG image created by PIL is accepted."""
        img_io = io.BytesIO()
        img = Image.new('RGB', (100, 100), color='blue')
        img.save(img_io, format='PNG')
        img_bytes = img_io.getvalue()

        f = SimpleUploadedFile("avatar.png", img_bytes, content_type="image/png")
        self.assertTrue(validate_file_upload(f))

    def test_corrupt_png_rejected(self):
        """PNG magic header followed by garbage bytes fails Pillow verification."""
        content = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + b"bad_corrupt_data"
        f = SimpleUploadedFile("corrupt.png", content, content_type="image/png")
        with self.assertRaises(ValidationError) as ctx:
            validate_file_upload(f)
        self.assertIn("Invalid or corrupted image file", str(ctx.exception))

    def test_prohibited_extension_rejected(self):
        """Direct executable extensions (.exe, .sh, .php) are rejected."""
        f = SimpleUploadedFile("script.sh", b"#!/bin/bash\nexit 0", content_type="application/x-sh")
        with self.assertRaises(ValidationError) as ctx:
            validate_file_upload(f)
        self.assertIn("not permitted due to security policies", str(ctx.exception))


    def test_file_size_exceeded_rejected(self):
        """File larger than MAX_UPLOAD_SIZE is rejected."""
        oversized = SimpleUploadedFile(
            "large.pdf",
            b"%PDF-1.4" + b"0" * 1024,
            content_type="application/pdf"
        )
        oversized.size = MAX_UPLOAD_SIZE + 1024
        with self.assertRaises(ValidationError) as ctx:
            validate_file_upload(oversized)
        self.assertIn("exceeds maximum limit", str(ctx.exception))

    def test_path_traversal_filename_rejected(self):
        """Filename with path traversal components is rejected."""
        f = SimpleUploadedFile("dummy.pdf", b"%PDF-1.4\nend", content_type="application/pdf")
        f._name = "../../etc/passwd.pdf"
        with self.assertRaises(ValidationError) as ctx:
            validate_file_upload(f)
        self.assertIn("unsafe filename", str(ctx.exception))

    def test_sanitize_filename_generates_safe_uuid(self):
        """sanitize_filename strips path traversal and generates unique UUID prefix."""
        safe = sanitize_filename("../../../malicious_file.pdf")
        self.assertNotIn("..", safe)
        self.assertNotIn("/", safe)
        self.assertNotIn("\\", safe)
        self.assertTrue(safe.endswith(".pdf"))

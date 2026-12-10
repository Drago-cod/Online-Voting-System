import hashlib
import re

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError


ALLOWED_DOCUMENT_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.pdf'}
MAX_DOCUMENT_SIZE = 5 * 1024 * 1024

DISPOSABLE_EMAIL_DOMAINS = {
    '10minutemail.com',
    '10minutemail.net',
    'dispostable.com',
    'fakeinbox.com',
    'getnada.com',
    'guerrillamail.com',
    'guerrillamail.net',
    'guerrillamail.org',
    'maildrop.cc',
    'mailinator.com',
    'mailnesia.com',
    'mintemail.com',
    'mohmal.com',
    'sharklasers.com',
    'temp-mail.io',
    'temp-mail.org',
    'tempmail.com',
    'tempmail.net',
    'throwawaymail.com',
    'trashmail.com',
    'yopmail.com',
    'yopmail.fr',
    'yopmail.net',
}

STUDENT_ID_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9/\- _]{3,38}[A-Za-z0-9]$')


def normalize_student_id(value):
    if not value:
        return ''
    return re.sub(r'[^A-Z0-9]', '', value.strip().upper())


def validate_student_id_number(value):
    cleaned = (value or '').strip()
    if not cleaned:
        raise ValidationError("Enter your official Student ID / registration number.")
    if not STUDENT_ID_PATTERN.match(cleaned):
        raise ValidationError(
            "Student ID must be 5–40 characters using letters, numbers, dashes, or slashes."
        )
    normalized = normalize_student_id(cleaned)
    if len(normalized) < 5 or not any(ch.isdigit() for ch in normalized):
        raise ValidationError(
            "Enter a valid official Student ID containing at least 5 characters and a number."
        )


def normalize_phone(value):
    digits = re.sub(r'[^\d+]', '', (value or '').strip())
    return digits


def canonicalize_email(email):
    """Return a canonical email key to prevent +tag and Gmail dot alias duplicates."""
    raw = (email or '').strip().lower()
    if '@' not in raw:
        return raw
    local, domain = raw.rsplit('@', 1)
    if '+' in local:
        local = local.split('+', 1)[0]
    if domain in ('gmail.com', 'googlemail.com'):
        domain = 'gmail.com'
        local = local.replace('.', '')
    return f"{local}@{domain}"


def validate_real_email_domain(email):
    raw = (email or '').strip().lower()
    if '@' not in raw:
        raise ValidationError("Enter a valid functional email address.")
    local, domain = raw.rsplit('@', 1)
    if not local or '.' not in domain:
        raise ValidationError("Enter a valid functional email address with a real domain.")
    tld = domain.rsplit('.', 1)[-1]
    if len(tld) < 2 or not tld.isalpha():
        raise ValidationError("Enter a valid functional email address.")
    if domain in DISPOSABLE_EMAIL_DOMAINS or any(
        domain.endswith('.' + blocked) for blocked in DISPOSABLE_EMAIL_DOMAINS
    ):
        raise ValidationError(
            "Disposable or temporary email addresses are not allowed. Use your real functional email."
        )


def compute_file_sha256(upload):
    if not upload:
        return ''
    hasher = hashlib.sha256()
    pos = upload.tell() if hasattr(upload, 'tell') else 0
    if hasattr(upload, 'seek'):
        upload.seek(0)
    if hasattr(upload, 'chunks'):
        for chunk in upload.chunks():
            hasher.update(chunk)
    else:
        hasher.update(upload.read())
    if hasattr(upload, 'seek'):
        upload.seek(pos)
    return hasher.hexdigest()


def validate_student_document(upload):
    name = upload.name.lower()
    extension = name[name.rfind('.'):] if '.' in name else ''
    if extension not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise ValidationError("Upload a JPG, PNG, or PDF document.")
    if upload.size > MAX_DOCUMENT_SIZE:
        raise ValidationError("Each document must be no larger than 5 MB.")

    upload.seek(0)
    if extension == '.pdf':
        is_valid = upload.read(5) == b'%PDF-'
    else:
        try:
            image = Image.open(upload)
            image.verify()
            is_valid = image.format in {'JPEG', 'PNG'}
        except (Image.DecompressionBombError, UnidentifiedImageError, OSError, SyntaxError):
            is_valid = False
    upload.seek(0)

    if not is_valid:
        raise ValidationError("The uploaded file is not a valid JPG, PNG, or PDF.")

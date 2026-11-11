from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError


ALLOWED_DOCUMENT_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.pdf'}
MAX_DOCUMENT_SIZE = 5 * 1024 * 1024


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

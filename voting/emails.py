import hashlib
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape


logger = logging.getLogger(__name__)
EMAIL_VERIFY_SALT = 'ovs-email-verification-v1'


def get_election_title():
    try:
        with open(settings.ELECTION_TITLE_PATH, 'r', encoding='utf-8') as f:
            title = f.read().strip()
            if title:
                return title
    except Exception:
        pass
    return 'University Election'


def generate_email_verification_token(user):
    signer = TimestampSigner(salt=EMAIL_VERIFY_SALT)
    return signer.sign(f"{user.pk}:{user.email.strip().lower()}")


def parse_email_verification_token(token, max_age=86400):
    signer = TimestampSigner(salt=EMAIL_VERIFY_SALT)
    try:
        unsigned = signer.unsign(token, max_age=max_age)
        user_id_str, email = unsigned.split(':', 1)
        return int(user_id_str), email.strip().lower()
    except (BadSignature, SignatureExpired, ValueError):
        return None


def generate_vote_receipt_code(voter_id, vote_ids, cast_at):
    raw = f"{settings.SECRET_KEY}:{voter_id}:{sorted(vote_ids)}:{cast_at.isoformat()}"
    digest = hashlib.sha256(raw.encode('utf-8')).hexdigest()[:10].upper()
    return f"OVS-{cast_at.year}-{digest}"


def send_verification_email(request, user):
    token = generate_email_verification_token(user)
    verify_url = request.build_absolute_uri(reverse('verify_email', args=[token]))
    election_title = get_election_title()
    full_name = f"{user.first_name} {user.last_name}".strip() or user.email

    subject = f"Verify your email — {election_title}"
    text_body = (
        f"Hello {full_name},\n\n"
        f"Thank you for registering for {election_title}.\n"
        f"Please verify your functional email address by opening the link below:\n\n"
        f"{verify_url}\n\n"
        f"This verification link expires in 24 hours. You must verify your email and have "
        f"your student identity documents approved before casting your one-time ballot.\n\n"
        f"If you did not register for this election, please ignore this email.\n"
        f"— The Electoral Commission"
    )
    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 560px; margin: 0 auto; padding: 24px; color: #121214;">
      <div style="background: #121214; color: #FFFFFF; padding: 20px 24px; border-radius: 16px 16px 0 0;">
        <div style="font-size: 11px; letter-spacing: 1.5px; text-transform: uppercase; color: #FBBF24; font-weight: 700;">The Electoral Commission</div>
        <h1 style="margin: 6px 0 0; font-size: 20px; font-weight: 700;">Verify Your Email Address</h1>
      </div>
      <div style="border: 1px solid #E4E4E7; border-top: 0; border-radius: 0 0 16px 16px; padding: 24px; background: #FFFFFF;">
        <p style="margin: 0 0 14px; font-size: 14px;">Hello <strong>{escape(full_name)}</strong>,</p>
        <p style="margin: 0 0 18px; font-size: 14px; color: #52525B; line-height: 1.6;">
          Confirm that this is your active, functional email address for <strong>{escape(election_title)}</strong>.
          You will also receive your official vote confirmation receipt at this address once you vote.
        </p>
        <p style="margin: 22px 0;">
          <a href="{escape(verify_url)}" style="display: inline-block; background: #121214; color: #FBBF24; text-decoration: none; font-weight: 700; font-size: 14px; padding: 12px 24px; border-radius: 999px;">
            Verify Email Address →
          </a>
        </p>
        <p style="margin: 18px 0 0; font-size: 12px; color: #71717A; word-break: break-all;">
          Or paste this link into your browser:<br>{escape(verify_url)}
        </p>
      </div>
    </div>
    """

    try:
        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[user.email],
        )
        msg.attach_alternative(html_body, 'text/html')
        msg.send(fail_silently=False)
        return True, verify_url
    except Exception:
        logger.exception("Failed to send verification email to %s", user.email)
        return False, verify_url


def send_vote_confirmation_email(voter, votes_count):
    user = voter.admin
    election_title = get_election_title()
    full_name = f"{user.first_name} {user.last_name}".strip() or user.email
    cast_time = voter.voted_at or timezone.now()
    timestamp_str = cast_time.strftime('%B %d, %Y at %H:%M:%S UTC')
    receipt = voter.vote_receipt_code or 'RECORDED'
    student_id = voter.student_id_number or f"VOT-{voter.id:03d}"

    subject = f"Vote Confirmation Receipt ({receipt}) — {election_title}"
    text_body = (
        f"Hello {full_name},\n\n"
        f"This is your official notification confirming that your ballot for {election_title} "
        f"has been securely recorded.\n\n"
        f"Receipt Reference: {receipt}\n"
        f"Voter ID: {student_id}\n"
        f"Positions Voted: {votes_count}\n"
        f"Timestamp: {timestamp_str}\n\n"
        f"Voting is strictly one-time per registered voter. Your ballot is now sealed and cannot "
        f"be modified or submitted again.\n\n"
        f"Thank you for participating.\n"
        f"— The Electoral Commission"
    )
    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 560px; margin: 0 auto; padding: 24px; color: #121214;">
      <div style="background: #121214; color: #FFFFFF; padding: 20px 24px; border-radius: 16px 16px 0 0;">
        <div style="font-size: 11px; letter-spacing: 1.5px; text-transform: uppercase; color: #FBBF24; font-weight: 700;">The Electoral Commission</div>
        <h1 style="margin: 6px 0 0; font-size: 20px; font-weight: 700;">Official Vote Confirmation</h1>
      </div>
      <div style="border: 1px solid #E4E4E7; border-top: 0; border-radius: 0 0 16px 16px; padding: 24px; background: #FFFFFF;">
        <p style="margin: 0 0 14px; font-size: 14px;">Hello <strong>{escape(full_name)}</strong>,</p>
        <p style="margin: 0 0 18px; font-size: 14px; color: #52525B; line-height: 1.6;">
          Your one-time digital ballot for <strong>{escape(election_title)}</strong> has been verified and permanently recorded.
        </p>
        <div style="background: #F7F7F9; border: 1px solid #E4E4E7; border-radius: 12px; padding: 16px; margin-bottom: 18px;">
          <table style="width: 100%; border-collapse: collapse; font-size: 13px;">
            <tr>
              <td style="padding: 5px 0; color: #71717A;">Receipt Code</td>
              <td style="padding: 5px 0; text-align: right; font-weight: 700; font-family: monospace; color: #121214;">{escape(receipt)}</td>
            </tr>
            <tr>
              <td style="padding: 5px 0; color: #71717A;">Student / Voter ID</td>
              <td style="padding: 5px 0; text-align: right; font-weight: 600; color: #121214;">{escape(student_id)}</td>
            </tr>
            <tr>
              <td style="padding: 5px 0; color: #71717A;">Positions Voted</td>
              <td style="padding: 5px 0; text-align: right; font-weight: 600; color: #121214;">{votes_count}</td>
            </tr>
            <tr>
              <td style="padding: 5px 0; color: #71717A;">Recorded At</td>
              <td style="padding: 5px 0; text-align: right; font-weight: 600; color: #121214;">{escape(timestamp_str)}</td>
            </tr>
          </table>
        </div>
        <p style="margin: 0; font-size: 12px; color: #71717A; line-height: 1.6;">
          Your ballot is now permanently locked and cannot be submitted again. Keep this receipt reference for your personal records.
        </p>
      </div>
    </div>
    """

    try:
        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[user.email],
        )
        msg.attach_alternative(html_body, 'text/html')
        msg.send(fail_silently=False)
        return True
    except Exception:
        logger.exception("Failed to send vote confirmation email to %s", user.email)
        return False

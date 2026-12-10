import json
import os
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.utils import timezone


DEFAULT_DURATION_SECONDS = (4 * 3600) + (12 * 60) + 30  # 04:12:30


def _timer_file_path():
    return getattr(
        settings,
        'ELECTION_TIMER_PATH',
        os.path.join(settings.BASE_DIR, 'election_timer.json'),
    )


def _format_hms(total_seconds):
    secs = max(0, int(total_seconds))
    hours = secs // 3600
    minutes = (secs % 3600) // 60
    seconds = secs % 60
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _parse_iso(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=dt_timezone.utc)
        return dt
    except Exception:
        return None


def load_poll_timer():
    now = timezone.now()
    path = _timer_file_path()
    raw = None
    if os.path.exists(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                raw = json.load(f)
        except Exception:
            raw = None

    if not isinstance(raw, dict):
        ends_at = now + timedelta(seconds=DEFAULT_DURATION_SECONDS)
        raw = {
            'status': 'open',
            'duration_seconds': DEFAULT_DURATION_SECONDS,
            'ends_at': ends_at.isoformat(),
            'remaining_seconds': DEFAULT_DURATION_SECONDS,
        }
        save_poll_timer_raw(raw)

    status = raw.get('status', 'open')
    duration = max(60, int(raw.get('duration_seconds') or DEFAULT_DURATION_SECONDS))
    ends_at = _parse_iso(raw.get('ends_at'))

    if status == 'open':
        if ends_at is None:
            ends_at = now + timedelta(seconds=duration)
        remaining = max(0, int((ends_at - now).total_seconds()))
        if remaining == 0:
            status = 'closed'
    elif status == 'paused':
        remaining = max(0, int(raw.get('remaining_seconds') or 0))
    else:
        status = 'closed'
        remaining = 0

    progress_pct = round(min(100, max(0, (remaining / duration) * 100)), 1) if duration else 0
    return {
        'status': status,
        'duration_seconds': duration,
        'remaining_seconds': remaining,
        'ends_at_iso': ends_at.isoformat() if (ends_at and status == 'open') else '',
        'ends_at_ms': int(ends_at.timestamp() * 1000) if (ends_at and status == 'open') else 0,
        'initial_display': _format_hms(remaining),
        'hours': remaining // 3600,
        'minutes': (remaining % 3600) // 60,
        'seconds': remaining % 60,
        'progress_pct': progress_pct,
    }


def save_poll_timer_raw(payload):
    path = _timer_file_path()
    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, indent=2)
    except Exception:
        pass


def update_poll_timer_state(action, hours=0, minutes=0, extend_minutes=60):
    now = timezone.now()
    current = load_poll_timer()
    duration = current['duration_seconds']
    remaining = current['remaining_seconds']

    if action == 'pause':
        payload = {
            'status': 'paused',
            'duration_seconds': duration,
            'ends_at': '',
            'remaining_seconds': remaining,
        }
    elif action == 'resume':
        resume_secs = remaining if remaining > 0 else DEFAULT_DURATION_SECONDS
        new_duration = max(duration, resume_secs)
        ends_at = now + timedelta(seconds=resume_secs)
        payload = {
            'status': 'open',
            'duration_seconds': new_duration,
            'ends_at': ends_at.isoformat(),
            'remaining_seconds': resume_secs,
        }
    elif action == 'extend':
        extra = max(1, int(extend_minutes)) * 60
        base_remaining = remaining if current['status'] != 'closed' else 0
        new_remaining = base_remaining + extra
        new_duration = max(duration, new_remaining)
        ends_at = now + timedelta(seconds=new_remaining)
        payload = {
            'status': 'open',
            'duration_seconds': new_duration,
            'ends_at': ends_at.isoformat(),
            'remaining_seconds': new_remaining,
        }
    elif action == 'close':
        payload = {
            'status': 'closed',
            'duration_seconds': duration,
            'ends_at': '',
            'remaining_seconds': 0,
        }
    else:  # 'set'
        total = max(60, (max(0, int(hours)) * 3600) + (max(0, int(minutes)) * 60))
        ends_at = now + timedelta(seconds=total)
        payload = {
            'status': 'open',
            'duration_seconds': total,
            'ends_at': ends_at.isoformat(),
            'remaining_seconds': total,
        }

    save_poll_timer_raw(payload)
    return load_poll_timer()

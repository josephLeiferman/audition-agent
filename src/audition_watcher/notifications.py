"""Notification providers and digest delivery."""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime
from typing import Protocol, runtime_checkable

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from audition_watcher.config import Settings
from audition_watcher.models import NotificationEventRecord
from audition_watcher.schemas import AuditionDigest, DeliveryStatus, DigestItem, Priority

_CRITERIA_LABELS = {
    "deadline_active": "Deadline is still open",
    "deadline_unknown_allowed": "Deadline not listed yet",
    "playing_age_overlap": "Age range fits",
    "playing_age_unspecified": "No age range listed",
    "gender_match": "Gender fits",
    "gender_open_or_unspecified": "Open / unspecified gender",
    "ethnicity_specific_match": "Ethnicity specifically matches",
    "ethnicity_open": "Open to all ethnicities",
    "ethnicity_unspecified_allowed": "No ethnicity requirement listed",
    "location_la_match": "Los Angeles area",
    "remote_eligible": "Remote-friendly",
    "self_tape_eligible": "Self-tape accepted",
    "travel_allowed_when_paid": "Travel possible (paid)",
    "location_unspecified": "Location not specified",
    "project_type_match": "Project type fits",
    "project_type_unspecified": "Project type not specified",
    "role_type_match": "Role type fits",
    "role_type_unspecified": "Role type not specified",
    "paid_allowed": "Paid",
    "unpaid_allowed": "Unpaid (allowed)",
    "compensation_unspecified": "Pay not listed",
}


def _friendly_date_safe(value: datetime) -> str:
    """Human-readable date, platform-safe (avoids %-d)."""
    return value.strftime(f"%A, %B {value.day}, %Y")


def _status_label(item: DigestItem) -> str:
    if item.observation.value == "new":
        return "New"
    if item.observation.value == "updated":
        return "Updated"
    return item.observation.value.replace("_", " ").title()


def _priority_label(item: DigestItem) -> str | None:
    if item.priority == Priority.HIGH:
        return "Strong match"
    if item.priority == Priority.LOW:
        return "Lower priority"
    return None


def _project_type_label(value: str | None) -> str | None:
    if not value:
        return None
    return value.replace("_", " ").title()


def _plain_why(item: DigestItem) -> list[str]:
    matched = item.match_explanation
    # Prefer structured criteria from explanation summary if present.
    match = re.search(r"matched=([^;]+)", matched)
    tokens: list[str] = []
    if match and match.group(1) != "none":
        tokens = [t.strip() for t in match.group(1).split(",") if t.strip()]
    labels = [_CRITERIA_LABELS.get(token, token.replace("_", " ")) for token in tokens]
    if not labels and item.match_score >= 0.8:
        labels = ["Looks like a strong fit based on your profile"]
    elif not labels:
        labels = ["Matches your saved search criteria"]
    return labels


def _escape(value: str | None) -> str:
    return html.escape(value or "")


def digest_subject(digest: AuditionDigest) -> str:
    count = len(digest.items)
    if count == 0:
        return "Audition Watcher — no new matches today"
    if count == 1:
        title = digest.items[0].project_title
        return f"1 audition match: {title}"
    return f"{count} audition matches for you"


def format_digest_text(digest: AuditionDigest) -> str:
    """Plain-text fallback for email clients that don't render HTML."""
    lines = [
        "Audition Watcher",
        _friendly_date_safe(digest.generated_at),
        "",
    ]
    if not digest.items:
        lines.extend(
            [
                "No new or updated audition matches today.",
                "We'll check again on the next scan.",
                "",
            ]
        )
    else:
        noun = "match" if len(digest.items) == 1 else "matches"
        verb = "is" if len(digest.items) == 1 else "are"
        lines.append(f"Here {verb} {len(digest.items)} {noun} worth a look:")
        lines.append("")
        for index, item in enumerate(digest.items, start=1):
            status = _status_label(item)
            priority = _priority_label(item)
            badge = status if not priority else f"{status} · {priority}"
            lines.append(f"{index}. {item.project_title}")
            lines.append(f"   Role: {item.role_name} ({badge})")
            if item.production_company:
                lines.append(f"   Company: {item.production_company}")
            if item.project_type:
                lines.append(f"   Type: {_project_type_label(item.project_type)}")
            if item.location:
                lines.append(f"   Location: {item.location}")
            if item.audition_format:
                lines.append(f"   Format: {item.audition_format}")
            if item.union_status:
                lines.append(f"   Union: {item.union_status}")
            if item.compensation:
                lines.append(f"   Pay: {item.compensation}")
            if item.deadline:
                lines.append(f"   Deadline: {item.deadline}")
            if item.production_dates:
                lines.append(f"   Dates: {item.production_dates}")
            why = _plain_why(item)
            lines.append(f"   Why it fits: {'; '.join(why)}")
            if item.concerns:
                friendly_concerns = [
                    c.replace("_", " ").replace("language_required:", "Language needed: ")
                    for c in item.concerns
                ]
                lines.append(f"   Notes: {'; '.join(friendly_concerns)}")
            lines.append(f"   Details: {item.canonical_url}")
            lines.append("")

    if digest.source_failures:
        lines.append("A few listing sites couldn't be checked this time.")
        lines.append("We'll try them again on the next scan.")
        lines.append("")

    lines.append("— Audition Watcher")
    return "\n".join(lines).strip() + "\n"


def format_digest_html(digest: AuditionDigest) -> str:
    """Styled HTML digest for non-technical readers."""
    date_label = _friendly_date_safe(digest.generated_at)
    count = len(digest.items)

    if count == 0:
        intro = "No new or updated audition matches today. We'll check again on the next scan."
    elif count == 1:
        intro = "Here's one audition that looks like a fit:"
    else:
        intro = f"Here are {count} auditions that look like a fit:"

    cards: list[str] = []
    for item in digest.items:
        status = _status_label(item)
        priority = _priority_label(item)
        meta_rows: list[tuple[str, str]] = []
        if item.production_company:
            meta_rows.append(("Company", item.production_company))
        if item.project_type:
            meta_rows.append(("Type", _project_type_label(item.project_type) or item.project_type))
        if item.location:
            meta_rows.append(("Location", item.location))
        if item.audition_format:
            meta_rows.append(("Format", item.audition_format))
        if item.union_status:
            meta_rows.append(("Union", item.union_status))
        if item.compensation:
            meta_rows.append(("Pay", item.compensation))
        if item.deadline:
            meta_rows.append(("Deadline", item.deadline))
        if item.production_dates:
            meta_rows.append(("Dates", item.production_dates))

        meta_html = "".join(
            (
                "<tr>"
                f'<td style="padding:4px 12px 4px 0;color:#6b635b;font-size:13px;'
                f'vertical-align:top;white-space:nowrap;">{_escape(label)}</td>'
                f'<td style="padding:4px 0;color:#1c1917;font-size:13px;">'
                f"{_escape(value)}</td>"
                "</tr>"
            )
            for label, value in meta_rows
        )

        why_items = "".join(
            f'<li style="margin:0 0 4px;">{_escape(reason)}</li>' for reason in _plain_why(item)
        )
        notes_html = ""
        if item.concerns:
            notes = "; ".join(
                c.replace("_", " ").replace("language_required:", "Language needed: ")
                for c in item.concerns
            )
            notes_html = (
                f'<p style="margin:12px 0 0;color:#8a5a2b;font-size:13px;">'
                f"<strong>Worth noting:</strong> {_escape(notes)}</p>"
            )

        badge = _escape(status)
        if priority:
            badge = f"{badge} · {_escape(priority)}"

        cards.append(
            f"""
            <table role="presentation" width="100%" cellspacing="0" cellpadding="0"
                   style="margin:0 0 20px;background:#ffffff;border:1px solid #e7e0d8;
                          border-radius:12px;">
              <tr>
                <td style="padding:22px 24px 24px;">
                  <p style="margin:0 0 8px;font-size:12px;letter-spacing:0.04em;
                            text-transform:uppercase;color:#9a6b3f;font-weight:600;">
                    {badge}
                  </p>
                  <h2 style="margin:0 0 4px;font-family:Georgia,'Times New Roman',serif;
                             font-size:22px;line-height:1.25;color:#1c1917;font-weight:normal;">
                    {_escape(item.project_title)}
                  </h2>
                  <p style="margin:0 0 16px;font-size:15px;color:#44403c;">
                    Role: <strong>{_escape(item.role_name)}</strong>
                  </p>
                  <table role="presentation" cellspacing="0" cellpadding="0"
                         style="margin:0 0 16px;">{meta_html}</table>
                  <p style="margin:0 0 6px;font-size:13px;color:#6b635b;font-weight:600;">
                    Why it fits
                  </p>
                  <ul style="margin:0;padding:0 0 0 18px;color:#1c1917;font-size:14px;line-height:1.45;">
                    {why_items}
                  </ul>
                  {notes_html}
                  <table role="presentation" cellspacing="0" cellpadding="0" style="margin:18px 0 0;">
                    <tr>
                      <td style="border-radius:8px;background:#1c1917;">
                        <a href="{_escape(item.canonical_url)}"
                           style="display:inline-block;padding:12px 18px;color:#faf7f2;
                                  text-decoration:none;font-size:14px;font-weight:600;">
                          View casting details
                        </a>
                      </td>
                    </tr>
                  </table>
                </td>
              </tr>
            </table>
            """
        )

    failures_html = ""
    if digest.source_failures:
        failures_html = """
        <p style="margin:8px 0 0;font-size:13px;color:#78716c;line-height:1.45;">
          A few listing sites couldn't be checked this time. We'll try them again next scan.
        </p>
        """

    cards_block = (
        "".join(cards)
        if cards
        else """
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0"
             style="margin:0 0 8px;background:#ffffff;border:1px solid #e7e0d8;border-radius:12px;">
        <tr>
          <td style="padding:28px 24px;text-align:center;">
            <p style="margin:0;font-family:Georgia,'Times New Roman',serif;font-size:20px;color:#1c1917;">
              All quiet for now
            </p>
            <p style="margin:10px 0 0;font-size:14px;color:#78716c;line-height:1.5;">
              No new matches turned up. Enjoy the break — we'll keep watching.
            </p>
          </td>
        </tr>
      </table>
    """
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{_escape(digest_subject(digest))}</title>
</head>
<body style="margin:0;padding:0;background:#f3efe8;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f3efe8;">
    <tr>
      <td style="padding:28px 16px;">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0"
               style="max-width:560px;margin:0 auto;">
          <tr>
            <td style="padding:0 4px 18px;">
              <p style="margin:0;font-family:Georgia,'Times New Roman',serif;
                        font-size:28px;line-height:1.2;color:#1c1917;">
                Audition Watcher
              </p>
              <p style="margin:8px 0 0;font-size:14px;color:#78716c;">{_escape(date_label)}</p>
              <p style="margin:14px 0 0;font-size:16px;line-height:1.5;color:#44403c;">
                {_escape(intro)}
              </p>
            </td>
          </tr>
          <tr>
            <td>
              {cards_block}
              {failures_html}
            </td>
          </tr>
          <tr>
            <td style="padding:12px 4px 0;">
              <p style="margin:0;font-size:12px;color:#a8a29e;line-height:1.5;">
                You're receiving this because Audition Watcher found updates matching your profile.
                This message is informational only — it never submits on your behalf.
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""


@runtime_checkable
class NotificationProvider(Protocol):
    name: str

    async def send_digest(self, digest: AuditionDigest) -> None: ...


class ConsoleNotificationProvider:
    name = "console"

    async def send_digest(self, digest: AuditionDigest) -> None:
        print(format_digest_text(digest))


class SlackNotificationProvider:
    name = "slack"

    def __init__(self, webhook_url: str) -> None:
        self.webhook_url = webhook_url

    async def send_digest(self, digest: AuditionDigest) -> None:
        text = format_digest_text(digest)
        if len(text) > 3500:
            text = text[:3400] + "\n…(truncated)\n"
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(self.webhook_url, json={"text": text})
            response.raise_for_status()


class ResendEmailNotificationProvider:
    name = "email"

    def __init__(self, *, api_key: str, email_from: str, email_to: str) -> None:
        self.api_key = api_key
        self.email_from = email_from
        self.email_to = email_to

    async def send_digest(self, digest: AuditionDigest) -> None:
        payload = {
            "from": self.email_from,
            "to": [self.email_to],
            "subject": digest_subject(digest),
            "text": format_digest_text(digest),
            "html": format_digest_html(digest),
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
            )
            response.raise_for_status()


def build_providers(
    settings: Settings, configured: list[str] | None = None
) -> list[NotificationProvider]:
    names = configured or settings.provider_names()
    providers: list[NotificationProvider] = []
    for name in names:
        key = name.lower().strip()
        if key == "console":
            providers.append(ConsoleNotificationProvider())
        elif key == "slack":
            if not settings.slack_webhook_url:
                msg = "SLACK_WEBHOOK_URL is required for slack notifications"
                raise ValueError(msg)
            providers.append(SlackNotificationProvider(settings.slack_webhook_url))
        elif key in {"email", "resend"}:
            if not (
                settings.resend_api_key
                and settings.notification_email_from
                and settings.notification_email_to
            ):
                msg = (
                    "RESEND_API_KEY, NOTIFICATION_EMAIL_FROM, and "
                    "NOTIFICATION_EMAIL_TO are required for email notifications"
                )
                raise ValueError(msg)
            providers.append(
                ResendEmailNotificationProvider(
                    api_key=settings.resend_api_key,
                    email_from=settings.notification_email_from,
                    email_to=settings.notification_email_to,
                )
            )
        else:
            msg = f"Unsupported notification provider: {name}"
            raise ValueError(msg)
    if not providers:
        providers.append(ConsoleNotificationProvider())
    return providers


def sort_digest_items(items: list[DigestItem]) -> list[DigestItem]:
    priority_rank = {Priority.HIGH: 0, Priority.NORMAL: 1, Priority.LOW: 2}

    def deadline_key(item: DigestItem) -> str:
        return item.deadline or "9999-12-31"

    return sorted(
        items,
        key=lambda item: (
            priority_rank.get(item.priority, 9),
            deadline_key(item),
            -item.match_score,
        ),
    )


def already_notified(
    session: Session,
    *,
    listing_id: int,
    role_id: int,
    content_hash: str,
    channel: str,
) -> bool:
    existing = session.scalar(
        select(NotificationEventRecord).where(
            NotificationEventRecord.listing_id == listing_id,
            NotificationEventRecord.role_id == role_id,
            NotificationEventRecord.content_hash == content_hash,
            NotificationEventRecord.channel == channel,
        )
    )
    return existing is not None


def record_notification(
    session: Session,
    *,
    listing_id: int,
    role_id: int,
    content_hash: str,
    channel: str,
    status: DeliveryStatus = DeliveryStatus.SENT,
) -> None:
    if already_notified(
        session,
        listing_id=listing_id,
        role_id=role_id,
        content_hash=content_hash,
        channel=channel,
    ):
        return
    session.add(
        NotificationEventRecord(
            listing_id=listing_id,
            role_id=role_id,
            content_hash=content_hash,
            channel=channel,
            notified_at=datetime.now(UTC),
            delivery_status=status.value,
        )
    )


async def send_digest(
    digest: AuditionDigest,
    providers: list[NotificationProvider],
) -> None:
    for provider in providers:
        await provider.send_digest(digest)

"""
Skill: Email Composer
======================
Shared skill for composing personalized emails and managing drafts.
Used by the Lead Intelligence Pipeline, Outbound Orchestrator,
and Meeting Prep plugins.
"""

from __future__ import annotations

from lib.utils import log_action


TEMPLATES = {
    "first_touch": {
        "subject": "Quick question for {name}",
        "body": (
            "Hi {first_name},\n\n"
            "I noticed you're the {title} at {company} — "
            "I'd love to share how we're helping similar teams "
            "drive results.\n\n"
            "Would you be open to a quick 15-minute chat this week?\n\n"
            "Best regards"
        ),
    },
    "follow_up": {
        "subject": "Re: Quick question for {name}",
        "body": (
            "Hi {first_name},\n\n"
            "Just wanted to bump this to the top of your inbox. "
            "I think there's a strong fit based on what {company} "
            "is working on.\n\n"
            "Happy to work around your schedule — even a quick "
            "10-minute call would be great.\n\n"
            "Cheers"
        ),
    },
    "meeting_follow_up": {
        "subject": "Great chatting, {first_name}!",
        "body": (
            "Hi {first_name},\n\n"
            "Thanks for taking the time to chat today. "
            "As discussed, here are the next steps:\n\n"
            "{action_items}\n\n"
            "Looking forward to moving this forward.\n\n"
            "Best"
        ),
    },
    "hot_reply_response": {
        "subject": "Re: {original_subject}",
        "body": (
            "Hi {first_name},\n\n"
            "Thanks for your interest! I'd love to set up a quick call "
            "to walk you through a demo.\n\n"
            "Here are a few times that work on my end:\n"
            "{available_times}\n\n"
            "Let me know what works best for you.\n\n"
            "Best"
        ),
    },
}


def compose_email(
    template_name: str,
    variables: dict[str, str],
) -> dict[str, str]:
    """
    Compose an email from a template with variable substitution.

    Returns: {"to": str, "subject": str, "body": str}
    """
    template = TEMPLATES.get(template_name)
    if not template:
        raise ValueError(f"Unknown template: {template_name}")

    # Derive first_name from name if not provided
    if "first_name" not in variables and "name" in variables:
        variables["first_name"] = variables["name"].split()[0]

    subject = template["subject"].format_map(_SafeDict(variables))
    body = template["body"].format_map(_SafeDict(variables))

    log_action("skill:email_composer", "compose", {
        "template": template_name,
        "to": variables.get("email", ""),
    })

    return {
        "to": variables.get("email", ""),
        "subject": subject,
        "body": body,
    }


def create_gmail_draft(
    to: str,
    subject: str,
    body: str,
) -> dict:
    """
    Create a Gmail draft for review before sending.

    MCP tool: mcp__Gmail__gmail_create_draft
    """
    log_action("skill:email_composer", "create_draft", {"to": to})
    return {"to": to, "subject": subject, "body": body, "status": "draft"}


class _SafeDict(dict):
    """Dict subclass that returns the key wrapped in braces for missing keys."""

    def __missing__(self, key: str) -> str:
        return f"{{{key}}}"

import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger(__name__)


def send_task_assignment_email(
    *,
    recipient_email: str,
    recipient_name: str,
    task_title: str,
    task_id: str,
    project_id: str,
) -> None:
    """
    Send a task assignment notification through SMTP.

    This is a synchronous function intentionally used with FastAPI
    BackgroundTasks, which runs synchronous background callables in
    a thread pool.
    """
    message = EmailMessage()

    safe_subject_title = task_title.replace("\r", " ").replace("\n", " ")

    message["Subject"] = f"TaskHub: You were assigned to {safe_subject_title}"
    message["From"] = settings.smtp_from_email
    message["To"] = recipient_email

    message.set_content(
        f"""Hello {recipient_name},

You have been assigned to a task in TaskHub.

Task: {task_title}
Task ID: {task_id}
Project ID: {project_id}

Please sign in to TaskHub to view the task.

This is an automated notification. Please do not reply.
"""
    )

    try:
        with smtplib.SMTP(
            host=settings.smtp_host,
            port=settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
        ) as smtp:
            if settings.smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())

            username = settings.smtp_username
            password = (
                settings.smtp_password.get_secret_value()
                if settings.smtp_password is not None
                else None
            )

            if username and password:
                smtp.login(username, password)

            smtp.send_message(message)

        logger.info(
            "Task assignment notification sent successfully for task_id=%s",
            task_id,
        )

    except OSError, smtplib.SMTPException, ValueError:
        logger.exception(
            "Failed to send task assignment notification for task_id=%s",
            task_id,
        )

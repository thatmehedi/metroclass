from django.core.management.base import BaseCommand

from notifications.tasks import send_deadline_reminders


class Command(BaseCommand):
    help = "Checks upcoming assignment deadlines and notifies students."

    def add_arguments(self, parser):
        parser.add_argument(
            "--hours",
            type=int,
            default=24,
            help="Send reminders for assignments due within this many hours (default: 24).",
        )

    def handle(self, *args, **options):
        hours = options["hours"]
        self.stdout.write(f"Checking deadlines due within the next {hours} hours...")
        count = send_deadline_reminders(hours_ahead=hours)
        self.stdout.write(self.style.SUCCESS(f"Done! Created {count} reminder(s)."))

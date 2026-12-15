"""Copy photos from the local media/ folder into the configured storage.

Run it once after turning on Supabase Storage, on each machine that has
uploaded photos. Files keep their names, so the paths the database already
holds keep working. Files already in storage are left alone.
"""

from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError

from apps.hotel.models import Room
from apps.restaurant.models import MenuItem


class Command(BaseCommand):
    help = "Upload local media/ photos to Supabase Storage and report missing ones."

    def handle(self, *args, **options):
        if not settings.USE_SUPABASE_STORAGE:
            raise CommandError(
                "Supabase Storage is not set up. Fill in the SUPABASE_* values "
                "in .env first (see .env.example)."
            )

        root = Path(settings.MEDIA_ROOT)
        uploaded = skipped = 0
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            name = path.relative_to(root).as_posix()
            if default_storage.exists(name):
                skipped += 1
                continue
            with path.open("rb") as fh:
                saved = default_storage.save(name, File(fh))
            if saved != name:
                raise CommandError(f"{name} was stored as {saved}; stopping.")
            uploaded += 1
            self.stdout.write(f"  uploaded {name}")
        self.stdout.write(f"Uploaded {uploaded}, already there {skipped}.")

        missing = [
            f"{label} {obj}: {obj.image.name}"
            for label, model in (("Room", Room), ("Dish", MenuItem))
            for obj in model.objects.exclude(image="")
            if not default_storage.exists(obj.image.name)
        ]
        if missing:
            self.stdout.write(self.style.WARNING(
                "These photos are in the database but not in storage. Run this "
                "command on the machine that uploaded them, or upload them again:"
            ))
            for line in missing:
                self.stdout.write(f"  {line}")
        else:
            self.stdout.write(self.style.SUCCESS("Every photo the site uses is in storage."))

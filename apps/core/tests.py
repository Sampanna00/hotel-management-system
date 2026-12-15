from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase


class PhotoStorageTests(SimpleTestCase):
    def test_tests_never_use_the_real_bucket(self):
        self.assertFalse(settings.USE_SUPABASE_STORAGE)
        self.assertEqual(
            settings.STORAGES["default"]["BACKEND"],
            "django.core.files.storage.FileSystemStorage",
        )

    def test_upload_command_explains_missing_setup(self):
        with self.assertRaisesMessage(CommandError, "Supabase Storage is not set up"):
            call_command("upload_media")

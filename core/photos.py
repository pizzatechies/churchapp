"""
Profile photos for members (Member.photo) and staff logins (AccountProfile.photo), and event posters
(Event.poster).

Uploads are re-saved as a 512×512 JPEG: cropped to a square around the middle, turned the right
way up, and stripped of everything else the file carried (camera details, the GPS location a phone
adds). They are served only through views that check who is asking (see photo_response), never
as public media files.
"""

import hashlib
import io
import uuid

from django import forms
from django.core.files.base import ContentFile
from django.db import connection
from django.http import FileResponse, Http404

PHOTO_SIZE = 512
MAX_MB = 10
# iPhones turn their HEIC photos into JPEG when a page only accepts these.
ACCEPT = "image/jpeg,image/png,image/webp"


def delete_replaced_files(model, field_name):
    """Deletes a record's stored picture when it is replaced or removed, or the record is deleted,
    so old photos and posters don't linger in storage (see the privacy policy)."""
    from django.db.models.signals import post_delete, post_save, pre_save

    uid = f"tidy-{model._meta.label}-{field_name}"

    def remember(sender, instance, **kwargs):
        instance._previous_file = (
            sender._base_manager.filter(pk=instance.pk).values_list(field_name, flat=True).first() if instance.pk else ""
        ) or ""

    def tidy(sender, instance, **kwargs):
        previous = getattr(instance, "_previous_file", "")
        field = getattr(instance, field_name)
        if previous and previous != (field.name or ""):
            field.storage.delete(previous)

    def gone(sender, instance, **kwargs):
        field = getattr(instance, field_name)
        if field:
            field.storage.delete(field.name)

    pre_save.connect(remember, sender=model, weak=False, dispatch_uid=uid + "-pre")
    post_save.connect(tidy, sender=model, weak=False, dispatch_uid=uid + "-post")
    post_delete.connect(gone, sender=model, weak=False, dispatch_uid=uid + "-delete")


def photo_upload_path(instance, filename):
    return f"photos/{connection.schema_name}/{uuid.uuid4().hex[:16]}.jpg"


def poster_upload_path(instance, filename):
    return f"posters/{connection.schema_name}/{uuid.uuid4().hex[:16]}.jpg"


POSTER_MAX_SIDE = 1600


def process_poster(upload):
    """A poster kept whole (not cropped), at most 1600 pixels on its long side, as a JPEG without hidden details."""
    from PIL import Image, ImageOps

    upload.seek(0)
    image = Image.open(upload)
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255, 255))
        background.alpha_composite(image)
        image = background
    image = image.convert("RGB")
    image.thumbnail((POSTER_MAX_SIDE, POSTER_MAX_SIDE), Image.Resampling.LANCZOS)  # never enlarges
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85, optimize=True, progressive=True)
    return ContentFile(out.getvalue(), name="poster.jpg")


def small_copy(fieldfile, max_side):
    """A smaller JPEG copy of a stored picture, made when asked for (e.g. for the phone widgets)."""
    from PIL import Image

    with fieldfile.open("rb") as f:
        image = Image.open(f)
        image.load()
    image = image.convert("RGB")
    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=82, optimize=True)
    return out.getvalue()


def clean_image_upload(upload, processor):
    """Checks an uploaded picture and returns it processed; raises a ValidationError members can act on."""
    if upload.size > MAX_MB * 1024 * 1024:
        raise forms.ValidationError(f"The picture is too big: up to {MAX_MB} MB, please.")
    try:
        return processor(upload)
    except Exception:  # noqa: BLE001 - anything Pillow can't read
        raise forms.ValidationError("That file isn't a picture we can read. Use a JPG or PNG image.") from None


def process(upload):
    """A 512×512 JPEG made from an uploaded picture, without its hidden details."""
    from PIL import Image, ImageOps

    upload.seek(0)
    image = Image.open(upload)
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255, 255))
        background.alpha_composite(image)
        image = background
    image = ImageOps.fit(image.convert("RGB"), (PHOTO_SIZE, PHOTO_SIZE), Image.Resampling.LANCZOS, centering=(0.5, 0.4))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85, optimize=True)  # a fresh file: no EXIF, no location
    return ContentFile(out.getvalue(), name="photo.jpg")


def version(fieldfile):
    return hashlib.sha1(fieldfile.name.encode()).hexdigest()[:10] if fieldfile else ""


def photo_response(fieldfile):
    if not fieldfile:
        raise Http404
    try:
        response = FileResponse(fieldfile.open("rb"), content_type="image/jpeg")
    except (FileNotFoundError, OSError):
        raise Http404 from None
    response["Cache-Control"] = "private, max-age=86400"
    return response


class PhotoFormMixin:
    """Adds a photo upload ("photo" model field) and a "remove photo" box to a ModelForm."""

    photo_field = "photo"

    def setup_photo(self, label="Profile photo"):
        field = self.fields[self.photo_field]
        field.label = label
        field.required = False
        field.widget = forms.FileInput(attrs={"accept": ACCEPT, "class": "form-control"})
        field.help_text = "A clear photo of your face works best. It's cropped to a square."
        self.fields["remove_photo"] = forms.BooleanField(required=False, label="Remove the photo")
        self.fields["remove_photo"].widget.attrs.setdefault("class", "form-check-input")

    def clean_photo(self):
        photo = self.cleaned_data.get(self.photo_field)
        if photo and hasattr(photo, "content_type"):  # a new upload (a stored photo has no content type)
            if photo.size > MAX_MB * 1024 * 1024:
                raise forms.ValidationError(f"The photo is too big: up to {MAX_MB} MB, please.")
            try:
                return process(photo)
            except Exception:  # noqa: BLE001 - anything Pillow can't read
                raise forms.ValidationError("That file isn't a photo we can read. Use a JPG or PNG picture.") from None
        return photo

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("remove_photo") and self.photo_field not in self.files:
            cleaned[self.photo_field] = False
        return cleaned

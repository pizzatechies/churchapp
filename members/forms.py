from django import forms
from django.conf import settings
from django.db.models import Q

from core.forms import StyledForm, StyledModelForm
from core.models import ChurchProfile
from core.photos import ACCEPT, PhotoFormMixin, clean_image_upload, process_poster
from core.utils import today

from .models import Event, Group, GroupMembership, Member, Sermon


class MemberForm(PhotoFormMixin, StyledModelForm):
    class Meta:
        model = Member
        fields = [
            "title", "first_name", "middle_name", "last_name", "gender", "date_of_birth", "marital_status",
            "phone", "email", "residence", "town", "county", "postal_address", "country", "occupation", "national_id",
            "status", "date_joined", "baptized", "baptism_date", "emergency_contact_name", "emergency_contact_phone", "notes",
            "photo",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setup_photo()
        self.fields["photo"].help_text = "Members can also add or change their own photo in the members app."

    def clean_date_of_birth(self):
        dob = self.cleaned_data.get("date_of_birth")
        if dob and dob > today():
            raise forms.ValidationError("The date of birth is in the future.")
        return dob


class GroupForm(StyledModelForm):
    class Meta:
        model = Group
        fields = [
            "name", "group_type", "description", "gender_restriction", "min_age", "max_age",
            "meeting_day", "meeting_time", "meeting_frequency", "meeting_place", "open_to_requests", "is_active",
        ]
        widgets = {"meeting_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M")}

    def clean(self):
        data = super().clean()
        if data.get("min_age") and data.get("max_age") and data["min_age"] > data["max_age"]:
            self.add_error("max_age", "The maximum age is below the minimum age.")
        return data


class MemberChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, m):
        return f"{m.last_name}, {m.first_name} ({m.member_number})"


class InductForm(StyledForm):
    """Induct one member into a group (from the member's page)."""

    group = forms.ModelChoiceField(queryset=Group.objects.filter(is_active=True))
    role = forms.ChoiceField(choices=GroupMembership.ROLE_CHOICES, initial=GroupMembership.MEMBER)
    inducted_on = forms.DateField(initial=today, label="Inducted on")


def _years_ago(years):
    t = today()
    try:
        return t.replace(year=t.year - years)
    except ValueError:  # 29 February
        return t.replace(year=t.year - years, day=28)


class BulkInductForm(StyledForm):
    """Induct several members into one group (from the group's page)."""

    members = forms.ModelMultipleChoiceField(queryset=Member.objects.none(), widget=forms.SelectMultiple(attrs={"size": 10}))
    role = forms.ChoiceField(choices=GroupMembership.ROLE_CHOICES, initial=GroupMembership.MEMBER)
    inducted_on = forms.DateField(initial=today, label="Inducted on")

    def __init__(self, *args, group=None, **kwargs):
        super().__init__(*args, **kwargs)
        current = group.memberships.filter(status=GroupMembership.ACTIVE).values("member") if group else []
        qs = Member.objects.filter(status__in=Member.CURRENT).exclude(pk__in=current)
        if group and group.gender_restriction != Group.ANYONE:
            qs = qs.filter(gender=group.gender_restriction)
        # Age limits, matching Group.eligibility(): people with no date of birth stay eligible.
        if group and group.min_age is not None:
            qs = qs.filter(Q(date_of_birth__isnull=True) | Q(date_of_birth__lte=_years_ago(group.min_age)))
        if group and group.max_age is not None:
            qs = qs.filter(Q(date_of_birth__isnull=True) | Q(date_of_birth__gt=_years_ago(group.max_age + 1)))
        self.fields["members"].queryset = qs
        self.fields["members"].label_from_instance = lambda m: f"{m.last_name}, {m.first_name} · {m.get_gender_display()}{f' · {m.age}' if m.age is not None else ''}"
        self.fields["members"].help_text = "Hold Ctrl (or Cmd) to choose several. Only people eligible for this group are listed."


class PortalAccountForm(StyledForm):
    username = forms.CharField(max_length=150)
    password = forms.CharField(min_length=8, widget=forms.PasswordInput(render_value=False),
                               help_text="At least 8 characters. Share it privately; they can change it after signing in.")


class SermonForm(StyledModelForm):
    class Meta:
        model = Sermon
        fields = ["title", "preacher", "date", "series", "scripture", "summary", "video_url", "audio_file", "video_file",
                  "notes_file", "is_published"]
        widgets = {"summary": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Videos are added as links. A sermon that already has an uploaded video keeps the box, to change or remove it.
        if not settings.SERMON_VIDEO_UPLOADS and not self.instance.video_file:
            del self.fields["video_file"]
        self.fields["video_url"].help_text = (
            "Paste the YouTube, Vimeo or Facebook link (on YouTube: Share → Copy link). Members watch it in the app."
        )

    def clean(self):
        data = super().clean()
        limit = settings.SERMON_MAX_UPLOAD_SIZE
        for name in ("audio_file", "video_file", "notes_file"):
            if name not in self.fields:
                continue
            f = data.get(name)
            if f and hasattr(f, "size") and f.size > limit:
                self.add_error(name, f"Files must be smaller than {limit // (1024 * 1024)} MB. Use a video link for long videos.")
        return data


class EventForm(StyledModelForm):
    class Meta:
        model = Event
        fields = ["title", "summary", "description", "repeat", "weekday", "week_of_month", "date", "end_date", "start_time", "end_time", "is_online",
                  "join_url", "location", "map_url", "programme", "what_to_expect", "poster", "is_featured", "is_published"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "programme": forms.Textarea(attrs={"rows": 3}),
            "what_to_expect": forms.Textarea(attrs={"rows": 3}),
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "end_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.from_website:
            # It comes from the church's website: change it there. Its poster and whether members see it are set here.
            for name in list(self.fields):
                if name not in ("poster", "is_published"):
                    del self.fields[name]
        poster = self.fields["poster"]
        poster.widget = forms.FileInput(attrs={"accept": ACCEPT, "class": "form-control"})
        poster.error_messages["invalid_image"] = "That file isn't a picture we can read. Use a JPG or PNG image."
        self.fields["remove_poster"] = forms.BooleanField(required=False, label="Remove the poster")
        self.fields["remove_poster"].widget.attrs["class"] = "form-check-input"

    def clean_poster(self):
        poster = self.cleaned_data.get("poster")
        if poster and hasattr(poster, "content_type"):  # a new upload
            return clean_image_upload(poster, process_poster)
        return poster

    def clean(self):
        data = super().clean()
        if data.get("remove_poster") and "poster" not in self.files:
            data["poster"] = False
        if self.instance.from_website:
            return data
        repeat = data.get("repeat")
        if repeat in (Event.WEEKLY, Event.MONTHLY) and data.get("weekday") is None:
            self.add_error("weekday", "Choose the day it happens each week." if repeat == Event.WEEKLY else "Choose the day.")
        if repeat == Event.MONTHLY and not data.get("week_of_month"):
            self.add_error("week_of_month", "Choose which week of the month, e.g. the first.")
        if repeat == Event.ONCE:
            first, last = data.get("date"), data.get("end_date")
            if not first:
                self.add_error("date", "Choose the date.")
            elif not self.instance.pk and (last or first) < today():
                self.add_error("date", "That date has passed.")
            elif last and last < first:
                self.add_error("end_date", "The last day can't be before the first day.")
            elif last == first:
                data["end_date"] = None
        if repeat != Event.ONCE:
            data["date"] = data["end_date"] = None
        if repeat != Event.MONTHLY:
            data["week_of_month"] = None
        if repeat == Event.ONCE:
            data["weekday"] = None
        if data.get("is_online") and not data.get("join_url"):
            self.add_error("join_url", "Add the link people use to join.")
        return data


class EventsPageForm(StyledModelForm):
    class Meta:
        model = ChurchProfile
        fields = ["events_page"]


class MemberImportForm(StyledForm):
    file = forms.FileField(label="CSV file", help_text="UTF-8 CSV with a header row.")

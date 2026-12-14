"""
Congregation records: members, groups & fellowships, sermons and events.

Nothing in this app is financial. It is shared by the admin app (where staff
manage it) and the members app, Ecclesia Connect (where members see their own
groups, browse fellowships and listen to sermons).
"""

import re
from datetime import date, datetime, time, timedelta
from datetime import timezone as dt_timezone
from urllib.parse import quote, urlsplit

from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.urls import reverse
from django.utils import timezone

from core.photos import photo_upload_path, poster_upload_path
from core.utils import today


class Member(models.Model):
    FEMALE = "female"
    MALE = "male"
    UNSPECIFIED = "unspecified"
    GENDER_CHOICES = [(FEMALE, "Female"), (MALE, "Male"), (UNSPECIFIED, "Prefer not to say")]

    TITLE_CHOICES = [(t, t) for t in [
        "Mr", "Mrs", "Ms", "Miss", "Dr", "Prof", "Rev", "Pastor", "Bishop", "Apostle", "Evangelist",
        "Elder", "Deacon", "Deaconess",
    ]]
    MARITAL_CHOICES = [
        ("single", "Single"), ("married", "Married"), ("widowed", "Widowed"),
        ("divorced", "Divorced"), ("separated", "Separated"),
    ]

    VISITOR = "visitor"
    ATTENDER = "attender"
    MEMBER = "member"
    INACTIVE = "inactive"
    TRANSFERRED = "transferred"
    DECEASED = "deceased"
    STATUS_CHOICES = [
        (VISITOR, "Visitor"), (ATTENDER, "Regular attender"), (MEMBER, "Full member"),
        (INACTIVE, "Inactive"), (TRANSFERRED, "Transferred out"), (DECEASED, "Deceased"),
    ]
    CURRENT = {VISITOR, ATTENDER, MEMBER}

    AGE_GROUPS = [
        ("children", "Children (0–12)", 0, 12),
        ("teens", "Teens (13–17)", 13, 17),
        ("youth", "Youth (18–35)", 18, 35),
        ("adults", "Adults (36–59)", 36, 59),
        ("seniors", "Seniors (60+)", 60, 200),
    ]

    member_number = models.CharField(max_length=20, unique=True, editable=False)
    title = models.CharField(max_length=20, choices=TITLE_CHOICES, blank=True)
    first_name = models.CharField(max_length=80)
    middle_name = models.CharField(max_length=80, blank=True)
    last_name = models.CharField(max_length=80)
    gender = models.CharField(max_length=12, choices=GENDER_CHOICES)
    date_of_birth = models.DateField(null=True, blank=True)
    marital_status = models.CharField(max_length=12, choices=MARITAL_CHOICES, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    residence = models.CharField("Estate / area of residence", max_length=120, blank=True)
    town = models.CharField("Town / city", max_length=80, blank=True)
    county = models.CharField("County / region", max_length=80, blank=True)
    postal_address = models.CharField("Postal address", max_length=120, blank=True)
    country = models.CharField(max_length=80, blank=True, default="Kenya")
    occupation = models.CharField(max_length=120, blank=True)
    national_id = models.CharField("National ID / passport no.", max_length=40, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=MEMBER, db_index=True)
    date_joined = models.DateField("Joined the church", null=True, blank=True)
    baptized = models.BooleanField(default=False)
    baptism_date = models.DateField(null=True, blank=True)
    emergency_contact_name = models.CharField(max_length=120, blank=True)
    emergency_contact_phone = models.CharField(max_length=40, blank=True)
    photo = models.ImageField("Profile photo", upload_to=photo_upload_path, blank=True)
    notes = models.TextField("Pastoral / office notes", blank=True, help_text="Only visible to church staff, never in the members app.")
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="member_profile",
        help_text="Login for the members app.",
    )
    donor = models.OneToOneField(
        "giving.Donor", null=True, blank=True, on_delete=models.SET_NULL, related_name="member",
        help_text="Their giving record (visible to finance staff only).",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        indexes = [models.Index(fields=["gender", "status"])]

    @property
    def photo_version(self):
        from core.photos import version

        return version(self.photo)

    def __str__(self):
        return self.full_name

    def save(self, *args, **kwargs):
        if not self.member_number:
            self.member_number = next_member_number()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("members:member_detail", args=[self.pk])

    @property
    def full_name(self):
        return " ".join(p for p in [self.first_name, self.middle_name, self.last_name] if p)

    @property
    def display_name(self):
        return f"{self.title} {self.full_name}".strip()

    @property
    def initials(self):
        return (self.first_name[:1] + self.last_name[:1]).upper()

    @property
    def age(self):
        if not self.date_of_birth:
            return None
        t = today()
        return t.year - self.date_of_birth.year - ((t.month, t.day) < (self.date_of_birth.month, self.date_of_birth.day))

    @property
    def age_group(self):
        age = self.age
        if age is None:
            return None
        for key, label, low, high in self.AGE_GROUPS:
            if low <= age <= high:
                return key
        return None

    @property
    def age_group_label(self):
        return dict((k, label) for k, label, *_ in self.AGE_GROUPS).get(self.age_group, "Age not recorded")

    @property
    def is_current(self):
        return self.status in self.CURRENT

    def active_memberships(self):
        return self.group_memberships.filter(status=GroupMembership.ACTIVE).select_related("group")

    @classmethod
    def birth_range_for(cls, age_group):
        """(earliest, latest) date of birth for an age group, for filtering."""
        for key, _, low, high in cls.AGE_GROUPS:
            if key == age_group:
                t = today()
                latest = date(t.year - low, t.month, min(t.day, 28))
                earliest = date(t.year - high - 1, t.month, min(t.day, 28))
                return earliest, latest
        return None


def next_member_number():
    numbers = Member.objects.values_list("member_number", flat=True)
    highest = max((int(m.group(1)) for n in numbers if (m := re.search(r"(\d+)$", n or ""))), default=0)
    return f"M{highest + 1:05d}"


class Group(models.Model):
    FELLOWSHIP = "fellowship"
    MINISTRY = "ministry"
    CELL = "cell"
    WORSHIP = "worship"
    CLASS = "class"
    COMMITTEE = "committee"
    TYPE_CHOICES = [
        (FELLOWSHIP, "Fellowship"),
        (MINISTRY, "Ministry / department"),
        (CELL, "Home cell / small group"),
        (WORSHIP, "Choir / worship team"),
        (CLASS, "Class / discipleship"),
        (COMMITTEE, "Committee / board"),
    ]
    TYPE_ICONS = {
        FELLOWSHIP: "bi-people-fill", MINISTRY: "bi-heart-pulse", CELL: "bi-house-heart", WORSHIP: "bi-music-note-beamed",
        CLASS: "bi-book", COMMITTEE: "bi-briefcase",
    }
    ANYONE = "any"
    GENDER_RESTRICTION_CHOICES = [(ANYONE, "Everyone"), (Member.FEMALE, "Women only"), (Member.MALE, "Men only")]
    DAY_CHOICES = [
        ("", "—"), ("monday", "Monday"), ("tuesday", "Tuesday"), ("wednesday", "Wednesday"), ("thursday", "Thursday"),
        ("friday", "Friday"), ("saturday", "Saturday"), ("sunday", "Sunday"), ("varies", "Varies"),
    ]
    FREQUENCY_CHOICES = [
        ("weekly", "Weekly"), ("fortnightly", "Every two weeks"), ("monthly", "Monthly"), ("announced", "As announced"),
    ]

    name = models.CharField(max_length=120, unique=True)
    group_type = models.CharField("Type", max_length=12, choices=TYPE_CHOICES, default=FELLOWSHIP)
    description = models.TextField(blank=True)
    gender_restriction = models.CharField(
        "Open to", max_length=12, choices=GENDER_RESTRICTION_CHOICES, default=ANYONE,
        help_text="e.g. Women's Fellowship: women only. Enforced when members are inducted.",
    )
    min_age = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Optional, e.g. 18 for Youth.")
    max_age = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Optional, e.g. 35 for Youth.")
    meeting_day = models.CharField(max_length=10, choices=DAY_CHOICES, blank=True)
    meeting_time = models.TimeField(null=True, blank=True)
    meeting_frequency = models.CharField(max_length=12, choices=FREQUENCY_CHOICES, default="weekly")
    meeting_place = models.CharField(max_length=150, blank=True)
    open_to_requests = models.BooleanField(
        "Members can ask to join", default=True,
        help_text="Shows a “Request to join” button in the members app. A leader or the church office approves requests.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["group_type", "name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("members:group_detail", args=[self.pk])

    @property
    def icon(self):
        return self.TYPE_ICONS.get(self.group_type, "bi-people")

    @property
    def meeting_summary(self):
        parts = []
        if self.meeting_frequency and self.meeting_frequency != "announced":
            parts.append(self.get_meeting_frequency_display())
        if self.meeting_day:
            parts.append(("on " if parts else "") + self.get_meeting_day_display() + ("s" if self.meeting_frequency == "weekly" and self.meeting_day != "varies" else ""))
        if self.meeting_time:
            parts.append(f"at {self.meeting_time:%I:%M %p}".replace(" 0", " "))
        if self.meeting_frequency == "announced" and not parts:
            parts.append("As announced")
        return " ".join(parts)

    @property
    def audience(self):
        bits = []
        if self.gender_restriction != self.ANYONE:
            bits.append(self.get_gender_restriction_display())
        if self.min_age and self.max_age:
            bits.append(f"ages {self.min_age}–{self.max_age}")
        elif self.min_age:
            bits.append(f"ages {self.min_age}+")
        elif self.max_age:
            bits.append(f"up to age {self.max_age}")
        return ", ".join(bits) or "Everyone"

    def eligibility(self, member):
        """(allowed, reason) for adding this member to the group."""
        if not member.is_current:
            return False, f"{member.full_name} is marked {member.get_status_display().lower()}."
        if self.gender_restriction != self.ANYONE and member.gender != self.gender_restriction:
            return False, f"{self.name} is for {self.get_gender_restriction_display().lower()}."
        age = member.age
        too_young = age is not None and self.min_age is not None and age < self.min_age
        too_old = age is not None and self.max_age is not None and age > self.max_age
        if too_young or too_old:
            return False, f"{self.name} is for {self.audience.lower()} ({member.first_name} is {age})."
        return True, ""

    def active(self):
        return self.memberships.filter(status=GroupMembership.ACTIVE).select_related("member")

    def leaders(self):
        return self.active().exclude(role=GroupMembership.MEMBER).order_by(GroupMembership.role_order())

    def gender_counts(self):
        rows = self.active().values("member__gender").annotate(n=Count("id"))
        counts = {Member.FEMALE: 0, Member.MALE: 0, Member.UNSPECIFIED: 0}
        for r in rows:
            counts[r["member__gender"]] = r["n"]
        counts["total"] = sum(counts.values())
        return counts

    @classmethod
    def with_counts(cls):
        active = Q(memberships__status=GroupMembership.ACTIVE)
        return cls.objects.annotate(
            total=Count("memberships", filter=active),
            women=Count("memberships", filter=active & Q(memberships__member__gender=Member.FEMALE)),
            men=Count("memberships", filter=active & Q(memberships__member__gender=Member.MALE)),
            pending=Count("memberships", filter=Q(memberships__status=GroupMembership.PENDING)),
        )


class GroupMembership(models.Model):
    PENDING = "pending"
    ACTIVE = "active"
    LEFT = "left"
    DECLINED = "declined"
    STATUS_CHOICES = [(PENDING, "Requested"), (ACTIVE, "Active"), (LEFT, "Left"), (DECLINED, "Request declined")]

    MEMBER = "member"
    ROLE_CHOICES = [
        ("leader", "Leader / chairperson"),
        ("assistant", "Assistant leader"),
        ("secretary", "Secretary"),
        ("treasurer", "Treasurer"),
        ("patron", "Patron / overseer"),
        (MEMBER, "Member"),
    ]

    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="memberships")
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="group_memberships")
    role = models.CharField(max_length=12, choices=ROLE_CHOICES, default=MEMBER)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=ACTIVE, db_index=True)
    requested_at = models.DateTimeField(null=True, blank=True)
    inducted_on = models.DateField(null=True, blank=True)
    inducted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    left_on = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        unique_together = [("group", "member")]
        ordering = ["group__name", "member__last_name"]

    def __str__(self):
        return f"{self.member} in {self.group}"

    @classmethod
    def role_order(cls):
        """Order expression: leader first, then assistant, secretary, treasurer, patron, member."""
        return Case(*[When(role=code, then=Value(i)) for i, (code, _) in enumerate(cls.ROLE_CHOICES)],
                    output_field=IntegerField())


def sermon_audio_path(instance, filename):
    return f"sermons/audio/{instance.date:%Y}/{filename}"


def sermon_video_path(instance, filename):
    return f"sermons/video/{instance.date:%Y}/{filename}"


def sermon_notes_path(instance, filename):
    return f"sermons/notes/{instance.date:%Y}/{filename}"


AUDIO_TYPES = ["mp3", "m4a", "aac", "wav", "ogg", "oga", "opus"]
VIDEO_TYPES = ["mp4", "webm", "mov", "m4v"]
NOTES_TYPES = ["pdf", "doc", "docx", "ppt", "pptx", "txt", "odt"]


class Sermon(models.Model):
    title = models.CharField(max_length=200)
    preacher = models.CharField(max_length=120)
    date = models.DateField(default=today)
    series = models.CharField(max_length=120, blank=True)
    scripture = models.CharField("Scripture reading", max_length=200, blank=True, help_text="e.g. John 15:1–17")
    summary = models.TextField(blank=True)
    video_url = models.URLField(
        "Video link", blank=True,
        help_text="YouTube, Vimeo or Facebook link. Recommended for video: it streams better than uploading large files.",
    )
    audio_file = models.FileField(upload_to=sermon_audio_path, blank=True,
                                  validators=[FileExtensionValidator(AUDIO_TYPES)], help_text="MP3 or M4A recommended.")
    video_file = models.FileField(upload_to=sermon_video_path, blank=True,
                                  validators=[FileExtensionValidator(VIDEO_TYPES)], help_text="MP4 recommended.")
    notes_file = models.FileField("Sermon notes / slides", upload_to=sermon_notes_path, blank=True,
                                  validators=[FileExtensionValidator(NOTES_TYPES)])
    is_published = models.BooleanField("Published to members", default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("members:sermon_edit", args=[self.pk])

    @property
    def youtube_id(self):
        m = re.search(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|live/|shorts/|embed/)|youtu\.be/)([\w-]{11})", self.video_url or "")
        return m.group(1) if m else None

    @property
    def embed_url(self):
        """An embeddable player URL for YouTube or Vimeo links (others open in a new tab)."""
        url = self.video_url or ""
        if self.youtube_id:
            return f"https://www.youtube.com/embed/{self.youtube_id}"
        m = re.search(r"vimeo\.com/(?:video/)?(\d+)", url)
        if m:
            return f"https://player.vimeo.com/video/{m.group(1)}"
        return None

    @property
    def has_media(self):
        return bool(self.video_url or self.audio_file or self.video_file)


def nth_weekday(year, month, weekday, n):
    """The date of the nth weekday of a month (n = 1 to 4, or -1 for the last one)."""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def clock(t):
    """9:30 am, 8:00 pm (the way the church's website writes times)."""
    return f"{t.hour % 12 or 12}:{t.minute:02d} {'pm' if t.hour >= 12 else 'am'}"


def clock_range(start, end):
    """9:30 am – 12:30 pm, or 8:00 – 9:00 pm when both are in the same half of the day."""
    if not end:
        return clock(start)
    if (start.hour >= 12) == (end.hour >= 12):
        return f"{clock(start)[:-3]} – {clock(end)}"
    return f"{clock(start)} – {clock(end)}"


class Event(models.Model):
    """
    A gathering members see in the members app: a weekly or monthly service or meeting, or an event on
    one date or over a few days (a conference, a camp).

    Events either come from the church's website (source_key is set, and members/website_events.py keeps
    them the same as the website) or are added in the admin app.
    """

    WEEKLY = "weekly"
    MONTHLY = "monthly"
    ONCE = "once"
    REPEAT_CHOICES = [(WEEKLY, "Every week"), (MONTHLY, "Every month"), (ONCE, "On a date, or over a few days")]
    WEEKS = [(1, "First"), (2, "Second"), (3, "Third"), (4, "Fourth"), (-1, "Last")]
    WEEKDAYS = [(0, "Monday"), (1, "Tuesday"), (2, "Wednesday"), (3, "Thursday"), (4, "Friday"), (5, "Saturday"), (6, "Sunday")]

    title = models.CharField(max_length=120)
    summary = models.CharField(max_length=300, blank=True, help_text="One sentence. Also used in calendar invites.")
    description = models.TextField(blank=True)
    repeat = models.CharField("Happens", max_length=10, choices=REPEAT_CHOICES, default=WEEKLY)
    weekday = models.PositiveSmallIntegerField("Day", choices=WEEKDAYS, null=True, blank=True)
    week_of_month = models.SmallIntegerField(
        "Which week", choices=WEEKS, null=True, blank=True, help_text="For a monthly event, e.g. the first Sunday of every month.",
    )
    date = models.DateField(null=True, blank=True, help_text="The day it happens, or its first day.")
    end_date = models.DateField(
        "Last day", null=True, blank=True, help_text="Only for an event over several days, such as a conference or a camp.",
    )
    start_time = models.TimeField("Starts")
    end_time = models.TimeField("Ends", null=True, blank=True)
    is_online = models.BooleanField("Held online", default=False)
    join_url = models.URLField("Online meeting link", blank=True, help_text="A Google Meet, Zoom or YouTube live link.")
    location = models.CharField("Where", max_length=200, blank=True, help_text="For gatherings in person.")
    map_url = models.URLField("Map link", blank=True, help_text="Google Maps → Share → Copy link.")
    programme = models.TextField(
        blank=True, help_text="Optional. One part per line: time | name | note, e.g. 10:00 – 11:00 am | Worship | An hour of praise.",
    )
    what_to_expect = models.TextField(blank=True, help_text="Optional. One point per line.")
    poster = models.ImageField(
        upload_to=poster_upload_path, blank=True,
        help_text="Optional. The event's flyer as a JPG or PNG picture, like the one you share on WhatsApp. "
                  "Members see it in the app.",
    )
    is_featured = models.BooleanField("Highlight it", default=False)
    is_published = models.BooleanField("Shown to members", default=True)
    source_key = models.CharField(max_length=120, blank=True, editable=False, help_text="Set for events that come from the church's website.")
    position = models.PositiveSmallIntegerField(default=0, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["position", "weekday", "date", "start_time", "id"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("members:event_edit", args=[self.pk])

    @property
    def from_website(self):
        return bool(self.source_key)

    @property
    def poster_version(self):
        from core.photos import version

        return version(self.poster)

    # ------------------------------------------------------------- when it happens
    @property
    def is_multi_day(self):
        return self.repeat == self.ONCE and bool(self.date and self.end_date and self.end_date > self.date)

    @property
    def duration(self):
        if not self.end_time:
            return timedelta(hours=1)
        span = datetime.combine(date.min, self.end_time) - datetime.combine(date.min, self.start_time)
        return span if span > timedelta(0) else span + timedelta(days=1)  # ends after midnight

    def occurrence(self, now=None):
        """(start, end) of the time it is on now or next, as aware datetimes. None once a one-date event is over."""
        now = now or timezone.now()
        tz = timezone.get_current_timezone()
        if self.repeat == self.ONCE:
            if not self.date:
                return None
            start = datetime.combine(self.date, self.start_time, tzinfo=tz)
            if self.is_multi_day:
                end = datetime.combine(self.end_date, self.end_time or time(23, 59), tzinfo=tz)
            else:
                end = start + self.duration
            return (start, end) if end > now else None
        if self.weekday is None:
            return None
        local = timezone.localtime(now, tz).date()
        if self.repeat == self.MONTHLY:
            if not self.week_of_month:
                return None
            year, month = (local.year, local.month - 1) if local.month > 1 else (local.year - 1, 12)  # last month's first
            for _ in range(4):
                start = datetime.combine(nth_weekday(year, month, self.weekday, self.week_of_month), self.start_time, tzinfo=tz)
                end = start + self.duration
                if end > now:
                    return start, end
                year, month = (year, month + 1) if month < 12 else (year + 1, 1)
            return None
        day = local + timedelta(days=(self.weekday - local.weekday()) % 7 - 7)  # last week's, in case it's still on
        for _ in range(3):
            start = datetime.combine(day, self.start_time, tzinfo=tz)
            end = start + self.duration
            if end > now:
                return start, end
            day += timedelta(days=7)
        return None

    @classmethod
    def upcoming(cls, now=None, queryset=None):
        """Published events that are on now or still to come, soonest first, each with .start, .end and .live."""
        now = now or timezone.now()
        events = []
        for event in (queryset if queryset is not None else cls.objects.filter(is_published=True)):
            occ = event.occurrence(now)
            if occ:
                event.start, event.end = occ
                event.live = event.start <= now
                event.at_label = clock(timezone.localtime(event.start).time())
                event.until_label = event.until_text(event.start, event.end)
                events.append(event)
        return sorted(events, key=lambda e: (not e.live, e.start, e.position))

    def until_text(self, start, end):
        """9:00 pm, or Sun 2:00 pm when it ends on another day."""
        start, end = timezone.localtime(start), timezone.localtime(end)
        return clock(end.time()) if start.date() == end.date() else f"{end:%a} {clock(end.time())}"

    @property
    def day_badge(self):
        """SUN, or 14 FEB for an event on one date."""
        if self.repeat == self.ONCE and self.date:
            return self.date.strftime("%d %b").lstrip("0").upper()
        return self.get_weekday_display()[:3].upper() if self.weekday is not None else ""

    @property
    def day_label(self):
        """Every Sunday, First Sunday of every month, Saturday 14 February 2027 or Friday 12 – Sunday 14 June 2027."""
        if self.repeat == self.ONCE:
            if not self.date:
                return ""
            if self.is_multi_day:
                first, last = self.date, self.end_date
                if (first.year, first.month) == (last.year, last.month):
                    return f"{first:%A} {first.day} – {last:%A} {last.day} {last:%B %Y}"
                if first.year == last.year:
                    return f"{first:%A} {first.day} {first:%B} – {last:%A} {last.day} {last:%B %Y}"
                return f"{first:%A} {first.day} {first:%B %Y} – {last:%A} {last.day} {last:%B %Y}"
            return f"{self.date:%A} {self.date.day} {self.date:%B %Y}"
        if self.weekday is None:
            return ""
        if self.repeat == self.MONTHLY:
            return f"{self.get_week_of_month_display()} {self.get_weekday_display()} of every month" if self.week_of_month else ""
        return f"Every {self.get_weekday_display()}"

    @property
    def time_label(self):
        if self.is_multi_day:
            if self.end_time:
                return f"{clock(self.start_time)} {self.date:%a} – {clock(self.end_time)} {self.end_date:%a}"
            return f"From {clock(self.start_time)} {self.date:%a}"
        return clock_range(self.start_time, self.end_time)

    @property
    def repeat_label(self):
        if self.repeat == self.WEEKLY:
            return "Every week"
        if self.repeat == self.MONTHLY:
            return "Every month"
        if self.is_multi_day:
            return f"{(self.end_date - self.date).days + 1} days"
        return "One date"

    def status_label(self, now=None):
        """Happening now · until 12:30 pm / Starts in 20 min / Tonight at 8:00 pm / Tomorrow at 9:30 am / Sunday at 9:30 am."""
        now = now or timezone.now()
        occ = getattr(self, "start", None) and (self.start, self.end) or self.occurrence(now)
        if not occ:
            return ""
        start, end = occ
        if start <= now:
            return f"Happening now · until {self.until_text(start, end)}"
        minutes = int((start - now).total_seconds() // 60)
        at = clock(timezone.localtime(start).time())
        if minutes < 60:
            return f"Starts in {max(minutes, 1)} min · {at}"
        days = (timezone.localtime(start).date() - timezone.localtime(now).date()).days
        if days == 0:
            return f"{'Tonight' if start.astimezone(timezone.get_current_timezone()).hour >= 17 else 'Today'} at {at}"
        if days == 1:
            return f"Tomorrow at {at}"
        if days < 7:
            return f"{timezone.localtime(start):%A} at {at}"
        if days == 7:
            return f"Next {timezone.localtime(start):%A} at {at}"
        return f"{timezone.localtime(start):%a} {timezone.localtime(start).day} {timezone.localtime(start):%b} at {at}"

    # ------------------------------------------------------------- what it says
    @property
    def programme_items(self):
        items = []
        for line in self.programme.splitlines():
            parts = [p.strip() for p in line.split("|")]
            if any(parts):
                parts += [""] * (3 - len(parts))
                items.append({"time": parts[0], "title": parts[1], "note": " | ".join(parts[2:]).strip(" |")})
        return items

    @property
    def expect_items(self):
        return [line.strip() for line in self.what_to_expect.splitlines() if line.strip()]

    @property
    def join_label(self):
        host = (urlsplit(self.join_url).hostname or "").lower()
        if host.endswith("meet.google.com"):
            return "Join on Google Meet"
        if host.endswith("zoom.us"):
            return "Join on Zoom"
        if "youtube" in host or host == "youtu.be":
            return "Watch on YouTube"
        if "facebook" in host:
            return "Watch on Facebook"
        return "Join online"

    @property
    def join_now_label(self):
        return "Watch now" if self.join_label.startswith("Watch") else "Join now"

    @property
    def online_label(self):
        return self.join_label.replace("Join on ", "").replace("Watch on ", "").replace("Join online", "Online")

    # ------------------------------------------------------------- calendars
    def _calendar_text(self):
        text = self.summary or self.description
        if self.join_url:
            text = (text + "\n" if text else "") + f"{self.join_label}: {self.join_url}"
        return text

    def _calendar_place(self):
        return self.join_url if self.is_online and self.join_url else (self.location or self.map_url)

    def _calendar_times(self, now=None):
        start, end = self.occurrence(now) or (None, None)
        if not start:
            return None
        stamp = lambda d: d.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
        byday = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"][start.astimezone(dt_timezone.utc).weekday()]
        rule = ""
        if self.repeat == self.WEEKLY:
            rule = f"RRULE:FREQ=WEEKLY;BYDAY={byday}"
        elif self.repeat == self.MONTHLY:
            rule = f"RRULE:FREQ=MONTHLY;BYDAY={self.week_of_month}{byday}"
        return stamp(start), stamp(end), rule

    def google_calendar_url(self, church_name="", now=None):
        times = self._calendar_times(now)
        if not times:
            return ""
        start, end, rule = times
        parts = [
            "action=TEMPLATE", "text=" + quote(f"{self.title} — {church_name}" if church_name else self.title),
            f"dates={start}/{end}", "details=" + quote(self._calendar_text()),
        ]
        if rule:
            parts.append("recur=" + quote(rule))
        if self._calendar_place():
            parts.append("location=" + quote(self._calendar_place()))
        return "https://calendar.google.com/calendar/render?" + "&".join(parts)

    def ics(self, church_name="", host="ecclesia", now=None):
        """A calendar invite (.ics) that Apple Calendar, Outlook and Google Calendar can add."""
        times = self._calendar_times(now)
        if not times:
            return ""
        start, end, rule = times

        def esc(text):
            return str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")

        def fold(line):
            out = []
            while len(line.encode()) > 74:
                cut = 74
                while len(line[:cut].encode()) > 74:
                    cut -= 1
                out.append(line[:cut])
                line = line[cut:]
            return "\r\n ".join(out + [line])

        lines = [
            "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Pizza Technologies//Ecclesia//EN", "CALSCALE:GREGORIAN",
            "METHOD:PUBLISH", "BEGIN:VEVENT", f"UID:event-{self.pk}@{host}",
            "DTSTAMP:" + timezone.now().astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
            f"DTSTART:{start}", f"DTEND:{end}",
        ]
        if rule:
            lines.append(rule)
        lines += ["SUMMARY:" + esc(f"{self.title} — {church_name}" if church_name else self.title),
                  "DESCRIPTION:" + esc(self._calendar_text())]
        if self._calendar_place():
            lines.append("LOCATION:" + esc(self._calendar_place()))
        if self.join_url:
            lines.append("URL:" + self.join_url)
        lines += ["END:VEVENT", "END:VCALENDAR"]
        return "\r\n".join(fold(line) for line in lines) + "\r\n"


# Replaced or removed photos and posters are deleted from storage, not kept.
from core.photos import delete_replaced_files  # noqa: E402

delete_replaced_files(Member, "photo")
delete_replaced_files(Event, "poster")

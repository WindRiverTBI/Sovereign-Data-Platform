from typing import Any, ClassVar

from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from django.contrib.gis.admin import GISModelAdmin
from django.db.models import Model, QuerySet
from django.http import HttpRequest
from django.utils import timezone
from simple_history.admin import SimpleHistoryAdmin

from buffalo.models import (
    Animal,
    Attachment,
    ConditionReport,
    Lab,
    Location,
    MannerOfDeath,
    Sample,
    SampleType,
    Tracked,
    Tribe,
    TribeAccessRequest,
    TribeMembership,
)

# ── Users and tribe access ────────────────────────────────────────────────────


class TribeMembershipInline(admin.TabularInline):
    model = TribeMembership
    extra = 1
    verbose_name = "tribe access"
    verbose_name_plural = "tribe access (membership grants read access)"


admin.site.unregister(User)


@admin.register(User)
class BuffaloUserAdmin(UserAdmin):
    inlines: ClassVar = [TribeMembershipInline]
    list_display = ("username", "email", "first_name", "last_name", "is_active", "is_staff")


@admin.register(TribeAccessRequest)
class TribeAccessRequestAdmin(admin.ModelAdmin):
    list_display = ("user", "user_email", "tribe", "status", "requested_at", "decided_by")
    list_filter = ("status", "tribe")
    search_fields = ("user__username", "user__email", "user__first_name", "user__last_name")
    readonly_fields = ("user", "tribe", "requested_at", "status", "decided_at", "decided_by")
    actions = ("approve", "decline")

    @admin.display(description="email", ordering="user__email")
    def user_email(self, obj: TribeAccessRequest) -> str:
        return obj.user.email

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    @admin.action(description="Approve selected requests (grants read access)")
    def approve(self, request: HttpRequest, queryset: QuerySet[TribeAccessRequest]) -> None:
        approved = 0
        for access_request in queryset.exclude(status=TribeAccessRequest.Status.APPROVED):
            TribeMembership.objects.get_or_create(
                user=access_request.user, tribe=access_request.tribe
            )
            self._decide(request, access_request, TribeAccessRequest.Status.APPROVED)
            approved += 1
        self.message_user(request, f"Approved {approved} request(s).", messages.SUCCESS)

    @admin.action(description="Decline selected requests")
    def decline(self, request: HttpRequest, queryset: QuerySet[TribeAccessRequest]) -> None:
        # Declining leaves any membership an admin has already granted in place.
        pending = queryset.filter(status=TribeAccessRequest.Status.PENDING)
        declined = 0
        for access_request in pending:
            self._decide(request, access_request, TribeAccessRequest.Status.DECLINED)
            declined += 1
        self.message_user(request, f"Declined {declined} request(s).", messages.SUCCESS)

    def _decide(
        self, request: HttpRequest, access_request: TribeAccessRequest, status: str
    ) -> None:
        access_request.status = status
        access_request.decided_at = timezone.now()
        access_request.decided_by = request.user  # type: ignore[assignment]
        access_request.save(update_fields=["status", "decided_at", "decided_by"])


# ── Lookups ───────────────────────────────────────────────────────────────────


@admin.register(Tribe, Lab, SampleType, MannerOfDeath)
class LookupAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(Location)
class LocationAdmin(GISModelAdmin):
    list_display = ("name", "point")
    search_fields = ("name",)


# ── Records ───────────────────────────────────────────────────────────────────

TRACKED_FIELDS = ("created_by", "created_at", "updated_by", "updated_at")


class TrackedAdmin(SimpleHistoryAdmin, GISModelAdmin):
    readonly_fields = TRACKED_FIELDS

    def save_model(self, request: HttpRequest, obj: Tracked, form: Any, change: bool) -> None:
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


class AttachmentInline(admin.TabularInline):
    model = Attachment
    extra = 0
    fields = (
        "original_filename",
        "file",
        "condition_report",
        "sample",
        "uploaded_by",
        "uploaded_at",
    )
    readonly_fields = ("original_filename", "file", "uploaded_by", "uploaded_at")
    can_delete = True

    def has_add_permission(self, request: HttpRequest, obj: Model | None = None) -> bool:
        # Uploads go through the app so thumbnails and metadata are filled in.
        return False


@admin.register(Animal)
class AnimalAdmin(TrackedAdmin):
    list_display = ("animal_id", "tribe", "gender", "year_born", "intake_date", "date_of_death")
    list_filter = ("tribe", "gender", "original_location")
    search_fields = ("animal_id", "comments")
    date_hierarchy = "intake_date"
    autocomplete_fields = ("mother",)
    inlines: ClassVar = [AttachmentInline]


@admin.register(ConditionReport)
class ConditionReportAdmin(TrackedAdmin):
    list_display = ("animal", "visit_date", "body_score", "weight", "height", "injury")
    list_filter = ("animal__tribe", "injury", "body_score")
    search_fields = ("animal__animal_id", "comments")
    date_hierarchy = "visit_date"
    autocomplete_fields = ("animal",)


@admin.register(Sample)
class SampleAdmin(TrackedAdmin):
    list_display = ("animal", "sample_date", "sample_type", "lab", "result_value", "result_date")
    list_filter = ("animal__tribe", "sample_type", "lab")
    search_fields = ("animal__animal_id", "result_value", "comments")
    date_hierarchy = "sample_date"
    autocomplete_fields = ("animal",)


@admin.register(Attachment)
class AttachmentAdmin(SimpleHistoryAdmin):
    list_display = (
        "original_filename",
        "animal",
        "content_type",
        "size",
        "uploaded_by",
        "uploaded_at",
    )
    list_filter = ("animal__tribe",)
    search_fields = ("original_filename", "animal__animal_id", "description")
    readonly_fields = ("thumbnail", "content_type", "size", "uploaded_by", "uploaded_at")
    autocomplete_fields = ("animal",)

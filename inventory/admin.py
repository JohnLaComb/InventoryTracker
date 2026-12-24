
from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError

from .models import (
    Category,
    InventoryItem,
    Location,
    StockLevel,
    StockTransaction,
)


# Only these three groups are available as application roles.
APPLICATION_ROLES = ["Viewer", "Staff", "Administrator"]


class RoleUserCreationForm(UserCreationForm):
    application_role = forms.ModelChoiceField(
        queryset=Group.objects.filter(name__in=APPLICATION_ROLES),
        label="Application role",
        help_text="Select the user's application role.",
    )

    class Meta(UserCreationForm.Meta):
        fields = ("username", "application_role")

    def clean(self):
        cleaned_data = super().clean()

        if not cleaned_data.get("application_role"):
            raise ValidationError("Please select an application role.")

        return cleaned_data


class RoleUserChangeForm(UserChangeForm):
    application_role = forms.ModelChoiceField(
        queryset=Group.objects.filter(name__in=APPLICATION_ROLES),
        label="Application role",
        required=False,
        help_text="Select exactly one application role.",
    )

    class Meta(UserChangeForm.Meta):
        exclude = ("groups", "user_permissions")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Show the user's existing application role.
        if self.instance and self.instance.pk:
            current_role = self.instance.groups.filter(
                name__in=APPLICATION_ROLES
            ).first()

            self.fields["application_role"].initial = current_role

    def clean(self):
        cleaned_data = super().clean()

        role = cleaned_data.get("application_role")

        # Ordinary users must have one application role.
        if not self.instance.is_superuser and not role:
            raise ValidationError(
                "Please select an application role."
            )

        return cleaned_data


admin.site.unregister(User)


@admin.register(User)
class ApplicationUserAdmin(UserAdmin):
    form = RoleUserChangeForm
    add_form = RoleUserCreationForm

    fieldsets = (
        (None, {"fields": ("username", "password")}),
        (
            "Personal information",
            {"fields": ("first_name", "last_name", "email")},
        ),
        (
            "Application role",
            {"fields": ("application_role",)},
        ),
        (
            "Account permissions",
            {"fields": ("is_active", "is_staff", "is_superuser")},
        ),
        (
            "Important dates",
            {"fields": ("last_login", "date_joined")},
        ),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "username",
                    "application_role",
                    "password1",
                    "password2",
                ),
            },
        ),
    )

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)

        # Assign only the selected application role.
        role = form.cleaned_data.get("application_role")

        if role:
            form.instance.groups.set([role])
        else:
            form.instance.groups.clear()


# Users will receive their permissions through application roles.
# Prevent manual editing of groups and their permissions in Django Admin.
admin.site.unregister(Group)


admin.site.register(Category)
admin.site.register(InventoryItem)
admin.site.register(Location)
admin.site.register(StockLevel)


@admin.register(StockTransaction)
class StockTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "item",
        "transaction_type",
        "quantity",
        "source_location",
        "destination_location",
        "performed_by",
        "timestamp",
    )

    list_filter = ("transaction_type", "timestamp")
    search_fields = ("item__name", "reason", "performed_by__username")
    readonly_fields = (
        "item",
        "transaction_type",
        "quantity",
        "source_location",
        "destination_location",
        "performed_by",
        "timestamp",
        "reason",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

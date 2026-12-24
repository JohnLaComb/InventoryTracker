from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.models import Group

from .models import (
    Category,
    InventoryItem,
    Location,
    PhysicalCountSession,
    EquipmentAsset,
)

User = get_user_model()


class StockOperationForm(forms.Form):
    item = forms.ModelChoiceField(
        queryset=InventoryItem.objects.filter(
            is_active=True
        ).order_by("name"),
        label="Inventory item",
    )

    location = forms.ModelChoiceField(
        queryset=Location.objects.filter(
            is_active=True
        ).order_by("name"),
        label="Location",
    )

    quantity = forms.IntegerField(
        min_value=1,
        label="Quantity",
    )

    reason = forms.CharField(
        max_length=500,
        label="Reason",
        widget=forms.Textarea(attrs={"rows": 3}),
    )


class ReceiveStockForm(StockOperationForm):
    pass


class IssueStockForm(StockOperationForm):
    pass


class TransferStockForm(forms.Form):
    item = forms.ModelChoiceField(
        queryset=InventoryItem.objects.filter(
            is_active=True
        ).order_by("name"),
        label="Inventory item",
    )

    source_location = forms.ModelChoiceField(
        queryset=Location.objects.filter(
            is_active=True
        ).order_by("name"),
        label="Transfer from",
    )

    destination_location = forms.ModelChoiceField(
        queryset=Location.objects.filter(
            is_active=True
        ).order_by("name"),
        label="Transfer to",
    )

    quantity = forms.IntegerField(
        min_value=1,
        label="Quantity",
    )

    reason = forms.CharField(
        max_length=500,
        label="Reason",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def clean(self):
        cleaned_data = super().clean()

        source = cleaned_data.get("source_location")
        destination = cleaned_data.get("destination_location")

        if source and destination and source == destination:
            self.add_error(
                "destination_location",
                "The destination must be different from the source.",
            )

        return cleaned_data


class ReturnStockForm(TransferStockForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["source_location"].label = "Return from"
        self.fields["destination_location"].label = "Return to"


class StockCorrectionForm(forms.Form):
    DIRECTION_CHOICES = [
        ("IN", "Increase stock"),
        ("OUT", "Decrease stock"),
    ]

    item = forms.ModelChoiceField(
        queryset=InventoryItem.objects.filter(is_active=True).order_by("name"),
        label="Inventory item",
    )

    location = forms.ModelChoiceField(
        queryset=Location.objects.filter(is_active=True).order_by("name"),
        label="Location",
    )

    direction = forms.ChoiceField(
        choices=DIRECTION_CHOICES,
        label="Correction type",
    )

    quantity = forms.IntegerField(
        min_value=1,
        label="Quantity to correct",
    )

    reason = forms.CharField(
        max_length=500,
        label="Reason for correction",
        widget=forms.Textarea(attrs={"rows": 3}),
    )


class InventoryItemForm(forms.ModelForm):
    class Meta:
        model = InventoryItem

        fields = [
            "name",
            "description",
            "category",
            "unit_of_measure",
            "low_stock_threshold",
        ]

        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Restrict the dropdown to active categories only.
        self.fields["category"].queryset = Category.objects.filter(
            is_active=True
        ).order_by("name")


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = [
            "name",
            "description",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class LocationForm(forms.ModelForm):
    class Meta:
        model = Location
        fields = [
            "name",
            "description",
            "is_central_stockroom",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }


APPLICATION_ROLE_CHOICES = [
    ("Viewer", "Viewer (Read-only)"),
    ("Staff", "Staff (Can perform stock movements)"),
    ("Administrator", "Administrator (Full access & user management)"),
]


class UserCreateForm(forms.ModelForm):
    role = forms.ChoiceField(
        choices=APPLICATION_ROLE_CHOICES,
        initial="Viewer",
        required=True,
        label="Application Role",
        help_text="Determines the permission level of the account.",
    )
    password = forms.CharField(
        widget=forms.PasswordInput,
        required=True,
        label="Initial Password",
        help_text="Password must meet standard Django security complexity rules.",
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput,
        required=True,
        label="Confirm Password",
    )

    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "is_active",
        ]

    def clean_username(self):
        username = self.cleaned_data.get("username", "").strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("A user with that username already exists.")
        return username

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        confirm = cleaned_data.get("confirm_password")

        if password and confirm and password != confirm:
            self.add_error("confirm_password", "Passwords do not match.")

        if password:
            user_instance = User(
                username=cleaned_data.get("username", ""),
                first_name=cleaned_data.get("first_name", ""),
                last_name=cleaned_data.get("last_name", ""),
                email=cleaned_data.get("email", ""),
            )
            try:
                password_validation.validate_password(password, user=user_instance)
            except forms.ValidationError as error:
                self.add_error("password", error)

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
            role_name = self.cleaned_data.get("role")
            if role_name:
                group, _ = Group.objects.get_or_create(name=role_name)
                user.groups.set([group])
        return user


class UserEditForm(forms.ModelForm):
    role = forms.ChoiceField(
        choices=APPLICATION_ROLE_CHOICES,
        required=True,
        label="Application Role",
        help_text="Permission level assigned to this user.",
    )

    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "email",
            "is_active",
        ]

    def __init__(self, *args, target_user=None, current_user=None, **kwargs):
        self.target_user = target_user
        self.current_user = current_user
        super().__init__(*args, **kwargs)

        if self.target_user:
            self.fields["first_name"].initial = self.target_user.first_name
            self.fields["last_name"].initial = self.target_user.last_name
            self.fields["email"].initial = self.target_user.email
            self.fields["is_active"].initial = self.target_user.is_active

            current_group = self.target_user.groups.first()
            if current_group:
                self.fields["role"].initial = current_group.name

            if self.current_user and self.current_user.pk == self.target_user.pk:
                self.fields["role"].disabled = True
                self.fields["role"].help_text = "You cannot modify your own role to prevent administrative lockout."
                self.fields["is_active"].disabled = True
                self.fields["is_active"].help_text = "You cannot deactivate your own account."

    def save(self):
        user = self.target_user
        user.first_name = self.cleaned_data.get("first_name", "").strip()
        user.last_name = self.cleaned_data.get("last_name", "").strip()
        user.email = self.cleaned_data.get("email", "").strip()

        if not (self.current_user and self.current_user.pk == user.pk):
            user.is_active = self.cleaned_data.get("is_active", True)
            selected_role = self.cleaned_data.get("role")
            if selected_role:
                group, _ = Group.objects.get_or_create(name=selected_role)
                user.groups.set([group])

        user.save()
        return user


class PhysicalCountSessionForm(forms.ModelForm):
    location = forms.ModelChoiceField(
        queryset=Location.objects.filter(is_active=True).order_by("name"),
        label="Location to Count",
        empty_label="Select storage location...",
    )
    notes = forms.CharField(
        required=False,
        label="Session Notes / Instructions",
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Optional count instructions or purpose..."}),
    )

    class Meta:
        model = PhysicalCountSession
        fields = ["location", "notes"]


class CSVImportForm(forms.Form):
    file = forms.FileField(
        label="CSV File",
        help_text="Upload a UTF-8 encoded .csv file containing item catalog data.",
    )
    create_missing_categories = forms.BooleanField(
        required=False,
        initial=True,
        label="Automatically create missing categories",
        help_text="If checked, categories named in the CSV that do not exist will be created automatically.",
    )

    def clean_file(self):
        uploaded = self.cleaned_data.get("file")
        if uploaded:
            if not uploaded.name.lower().endswith(".csv"):
                raise forms.ValidationError("Only .csv files are supported.")
            if uploaded.size > 5 * 1024 * 1024:
                raise forms.ValidationError("File size must not exceed 5 MB.")
        return uploaded


# ==============================================================================
# EQUIPMENT TRACKING FORMS (PHASE 3)
# ==============================================================================


class EquipmentRegisterForm(forms.ModelForm):
    asset_tag = forms.CharField(
        required=False,
        max_length=50,
        label="Asset Tag / Identifier",
        help_text="Leave blank to automatically generate sequential identifier (e.g. EQ-00001).",
        widget=forms.TextInput(attrs={"placeholder": "e.g. EQ-00001 (or leave blank for auto-generate)"}),
    )
    serial_number = forms.CharField(
        required=False,
        max_length=100,
        label="Manufacturer Serial Number",
        widget=forms.TextInput(attrs={"placeholder": "Optional manufacturer serial"}),
    )
    deduct_from_stock = forms.BooleanField(
        required=False,
        initial=False,
        label="Deduct 1 unit from bulk inventory at this location",
        help_text="Check this if this equipment was taken from existing un-serialized stock.",
    )
    registration_reason = forms.CharField(
        required=False,
        max_length=255,
        label="Reason / Purchase Order",
        widget=forms.TextInput(attrs={"placeholder": "e.g. New purchase PO-4921, or initial inventory setup"}),
    )

    class Meta:
        model = EquipmentAsset
        fields = [
            "item",
            "asset_tag",
            "serial_number",
            "current_location",
            "condition",
            "department_or_station",
            "purchase_date",
            "purchase_cost",
            "warranty_expiration",
            "notes",
        ]
        widgets = {
            "purchase_date": forms.DateInput(attrs={"type": "date"}),
            "warranty_expiration": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 2, "placeholder": "Optional initial notes..."}),
            "department_or_station": forms.TextInput(attrs={"placeholder": "e.g. Main Lobby, Lane 2, Server Room"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["item"].queryset = InventoryItem.objects.filter(is_active=True).order_by("name")
        self.fields["current_location"].queryset = Location.objects.filter(is_active=True).order_by("name")
        self.fields["current_location"].label = "Initial Location"


class EquipmentAssignForm(forms.Form):
    location = forms.ModelChoiceField(
        queryset=Location.objects.filter(is_active=True).order_by("name"),
        label="Station / Assigned Location",
    )
    assigned_to_user = forms.ModelChoiceField(
        queryset=User.objects.filter(is_active=True).order_by("username"),
        required=False,
        label="Assignee / Custodian (Optional)",
        help_text="Select an employee or user custodian if assigned individually.",
    )
    department_or_station = forms.CharField(
        required=False,
        max_length=100,
        label="Workstation, Lane, or Department",
        widget=forms.TextInput(attrs={"placeholder": "e.g. POS Station 3, Terminal 1B"}),
    )
    reason = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Explain the purpose of this assignment..."}),
        label="Assignment Reason",
    )


class EquipmentTransferForm(forms.Form):
    location = forms.ModelChoiceField(
        queryset=Location.objects.filter(is_active=True).order_by("name"),
        label="New Location",
    )
    department_or_station = forms.CharField(
        required=False,
        max_length=100,
        label="New Workstation / Department",
        widget=forms.TextInput(attrs={"placeholder": "e.g. Customer Service Desk"}),
    )
    reason = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Explain reason for relocating equipment..."}),
        label="Transfer Reason",
    )


class EquipmentReturnForm(forms.Form):
    location = forms.ModelChoiceField(
        queryset=Location.objects.filter(is_active=True).order_by("name"),
        label="Return to Storage Location",
    )
    condition = forms.ChoiceField(
        choices=EquipmentAsset.Condition.choices,
        initial=EquipmentAsset.Condition.GOOD,
        label="Condition Upon Return",
    )
    reason = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Reason for return (e.g. Event ended, employee departure)..."}),
        label="Return Reason",
    )


class EquipmentDamagedForm(forms.Form):
    condition = forms.ChoiceField(
        choices=[
            (EquipmentAsset.Condition.DAMAGED, "Damaged / Non-functional"),
            (EquipmentAsset.Condition.POOR, "Poor / Degraded Performance"),
        ],
        label="Current Condition",
    )
    move_to_location = forms.ModelChoiceField(
        queryset=Location.objects.filter(is_active=True).order_by("name"),
        required=False,
        label="Move to Maintenance Location (Optional)",
        help_text="Leave blank to keep at current location while in maintenance.",
    )
    reason = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Describe specific symptoms, damage, or malfunction..."}),
        label="Damage / Fault Description",
    )


class EquipmentRepairForm(forms.Form):
    condition = forms.ChoiceField(
        choices=[
            (EquipmentAsset.Condition.GOOD, "Good / Operational"),
            (EquipmentAsset.Condition.NEW, "New / Fully Restored"),
            (EquipmentAsset.Condition.FAIR, "Fair / Minor Cosmetic Wear"),
        ],
        initial=EquipmentAsset.Condition.GOOD,
        label="Restored Condition",
    )
    return_to_location = forms.ModelChoiceField(
        queryset=Location.objects.filter(is_active=True).order_by("name"),
        required=False,
        label="Storage Location for Restored Equipment (Optional)",
    )
    repair_notes = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Detail diagnostic findings, repairs performed, and parts replaced..."}),
        label="Repair Notes / Resolution",
    )


class EquipmentReplaceForm(forms.Form):
    replacement_asset = forms.ModelChoiceField(
        queryset=EquipmentAsset.objects.none(),
        label="Replacement Asset (Available Spare)",
        empty_label="Select available replacement device...",
    )
    maintenance_location = forms.ModelChoiceField(
        queryset=Location.objects.filter(is_active=True).order_by("name"),
        required=False,
        label="Relocate Damaged Asset To (Optional)",
        help_text="Location to send the damaged unit for repair or inspection.",
    )
    reason = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Describe failure and reason for replacement swap..."}),
        label="Failure Reason / Swap Justification",
    )
    override_item_mismatch = forms.BooleanField(
        required=False,
        initial=False,
        label="Authorize substitute model (Admin Override)",
        help_text="Permit replacing with an equipment asset of a different catalog model.",
    )

    def __init__(self, damaged_asset, *args, is_admin=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.damaged_asset = damaged_asset
        qs = EquipmentAsset.objects.filter(
            status=EquipmentAsset.Status.AVAILABLE
        ).exclude(pk=damaged_asset.pk).select_related("item", "current_location")

        if not is_admin:
            # Strictly same model for non-admins
            qs = qs.filter(item=damaged_asset.item)
            self.fields.pop("override_item_mismatch", None)

        self.fields["replacement_asset"].queryset = qs


class EquipmentNoteForm(forms.Form):
    note = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Add an operational note or observation..."}),
        label="Operational Note",
    )


class EquipmentRetireForm(forms.Form):
    reason = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Explain justification for decommissioning or retiring this equipment..."}),
        label="Retirement Reason",
    )


class EquipmentReactivateForm(forms.Form):
    location = forms.ModelChoiceField(
        queryset=Location.objects.filter(is_active=True).order_by("name"),
        label="Active Storage Location",
    )
    reason = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Reason for bringing this equipment back into active service..."}),
        label="Reactivation Reason",
    )


class EquipmentMetadataForm(forms.ModelForm):
    reason = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "e.g. Corrected serial number, updated warranty info"}),
        label="Reason for Changes",
    )

    class Meta:
        model = EquipmentAsset
        fields = [
            "serial_number",
            "condition",
            "department_or_station",
            "purchase_date",
            "purchase_cost",
            "warranty_expiration",
            "notes",
        ]
        widgets = {
            "purchase_date": forms.DateInput(attrs={"type": "date"}),
            "warranty_expiration": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class InventoryItem(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="items",
    )
    unit_of_measure = models.CharField(max_length=30, default="each")
    low_stock_threshold = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Location(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_central_stockroom = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class StockLevel(models.Model):
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="stock_levels",
    )
    location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        related_name="stock_levels",
    )
    # Can go below zero when more is taken than the records showed.
    quantity = models.IntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["item", "location"],
                name="unique_item_location_stock",
            ),
        ]


class StockTransaction(models.Model):
    class TransactionType(models.TextChoices):
        RECEIVE = "RECEIVE", "Receive"
        ISSUE = "ISSUE", "Issue"
        TRANSFER = "TRANSFER", "Transfer"
        RETURN = "RETURN", "Return"
        CORRECTION_IN = "CORRECTION_IN", "Correction (increase)"
        CORRECTION_OUT = "CORRECTION_OUT", "Correction (decrease)"

    class Meta:
        permissions = [
            ("can_receive_stock", "Can receive stock"),
            ("can_issue_stock", "Can issue stock"),
            ("can_transfer_stock", "Can transfer stock"),
            ("can_return_stock", "Can return stock"),
            ("can_correct_stock", "Can correct stock"),
        ]

    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="transactions",
    )

    transaction_type = models.CharField(
        max_length=20,
        choices=TransactionType.choices,
    )

    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )

    source_location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        related_name="outgoing_transactions",
        null=True,
        blank=True,
    )

    destination_location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        related_name="incoming_transactions",
        null=True,
        blank=True,
    )

    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="stock_transactions",
    )

    timestamp = models.DateTimeField(auto_now_add=True)

    reason = models.TextField()

    def __str__(self):
        return (
            f"{self.get_transaction_type_display()} - "
            f"{self.item.name} - {self.quantity}"
        )


class PhysicalCountSession(models.Model):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        related_name="count_sessions",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_count_sessions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reviewed_count_sessions",
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"Count #{self.id} - {self.location.name} ({self.get_status_display()})"


class PhysicalCountLine(models.Model):
    session = models.ForeignKey(
        PhysicalCountSession,
        on_delete=models.CASCADE,
        related_name="lines",
    )
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="count_lines",
    )
    expected_quantity = models.IntegerField(default=0)
    counted_quantity = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "item"],
                name="unique_session_item_count",
            ),
        ]
        ordering = ["item__name", "id"]

    def __str__(self):
        return f"{self.item.name} - Expected: {self.expected_quantity}, Counted: {self.counted_quantity}"

    @property
    def discrepancy(self):
        if self.counted_quantity is None:
            return 0
        return self.counted_quantity - self.expected_quantity


class EquipmentAsset(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        ASSIGNED = "ASSIGNED", "Assigned"
        IN_MAINTENANCE = "IN_MAINTENANCE", "In Maintenance"
        RETIRED = "RETIRED", "Retired"

    class Condition(models.TextChoices):
        NEW = "NEW", "New / Excellent"
        GOOD = "GOOD", "Good / Operational"
        FAIR = "FAIR", "Fair / Minor Wear"
        POOR = "POOR", "Poor / Degraded"
        DAMAGED = "DAMAGED", "Damaged / Non-functional"

    class Meta:
        ordering = ["asset_tag"]
        permissions = [
            ("can_assign_equipment", "Can assign equipment to locations and users"),
            ("can_transfer_equipment", "Can transfer equipment between locations"),
            ("can_return_equipment", "Can return equipment to storage"),
            ("can_maintain_equipment", "Can report damage, record repairs, and perform equipment replacements"),
            ("can_retire_equipment", "Can retire or reactivate equipment assets"),
        ]

    asset_tag = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
        help_text="Unique asset tag (e.g., EQ-00001).",
    )
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="equipment_assets",
        help_text="Product catalog specification.",
    )
    serial_number = models.CharField(
        max_length=100,
        blank=True,
        db_index=True,
        help_text="Manufacturer serial number (optional).",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AVAILABLE,
        db_index=True,
    )
    condition = models.CharField(
        max_length=20,
        choices=Condition.choices,
        default=Condition.GOOD,
    )
    current_location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        related_name="equipment_assets",
        help_text="Current physical location of the equipment.",
    )
    assigned_to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_equipment",
        help_text="Current user custodian (if assigned to an individual).",
    )
    department_or_station = models.CharField(
        max_length=100,
        blank=True,
        help_text="Designated workstation, lane, or department (e.g., Cashier Lane 3).",
    )
    purchase_date = models.DateField(null=True, blank=True)
    purchase_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    warranty_expiration = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.asset_tag} - {self.item.name} ({self.get_status_display()})"

    @property
    def is_under_warranty(self):
        if self.warranty_expiration:
            return self.warranty_expiration >= timezone.now().date()
        return False

    def delete(self, *args, **kwargs):
        if self.history_logs.exists():
            raise models.ProtectedError(
                "Cannot delete equipment asset with existing history. Please retire the asset instead.",
                [self],
            )
        return super().delete(*args, **kwargs)


class EquipmentHistory(models.Model):
    class Action(models.TextChoices):
        REGISTERED = "REGISTERED", "Registered"
        ASSIGNED = "ASSIGNED", "Assigned"
        TRANSFERRED = "TRANSFERRED", "Transferred"
        RETURNED = "RETURNED", "Returned to Storage"
        DAMAGED = "DAMAGED", "Reported Damaged"
        REPAIRED = "REPAIRED", "Repaired / Returned to Service"
        REPLACED = "REPLACED", "Replaced with Spare"
        NOTE_ADDED = "NOTE_ADDED", "Operational Note Added"
        RETIRED = "RETIRED", "Retired"
        REACTIVATED = "REACTIVATED", "Reactivated"
        METADATA_EDIT = "METADATA_EDIT", "Metadata Updated"

    class Meta:
        ordering = ["-timestamp", "-id"]

    asset = models.ForeignKey(
        EquipmentAsset,
        on_delete=models.PROTECT,
        related_name="history_logs",
    )
    action = models.CharField(
        max_length=30,
        choices=Action.choices,
    )
    from_location = models.ForeignKey(
        Location,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    to_location = models.ForeignKey(
        Location,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    from_department = models.CharField(max_length=100, blank=True)
    to_department = models.CharField(max_length=100, blank=True)
    previous_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20, blank=True)
    previous_condition = models.CharField(max_length=20, blank=True)
    new_condition = models.CharField(max_length=20, blank=True)
    related_asset = models.ForeignKey(
        EquipmentAsset,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="related_history_logs",
        help_text="Cross-referenced equipment asset (e.g. for replacement swaps).",
    )
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="equipment_actions",
    )
    timestamp = models.DateTimeField(auto_now_add=True)
    reason = models.TextField(help_text="Operational explanation for this action.")

    def __str__(self):
        return f"{self.asset.asset_tag} - {self.get_action_display()} ({self.timestamp:%Y-%m-%d %H:%M})"



class UserTutorialProgress(models.Model):
    class Status(models.TextChoices):
        NOT_STARTED = "not_started", "Not Started"
        IN_PROGRESS = "in_progress", "In Progress"
        COMPLETED = "completed", "Completed"
        SKIPPED = "skipped", "Skipped"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tutorial_progress",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.NOT_STARTED,
        db_index=True,
    )
    current_step = models.IntegerField(default=1)
    completed_steps = models.JSONField(default=list, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    last_updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username} - Tutorial: {self.get_status_display()} (Step {self.current_step})"

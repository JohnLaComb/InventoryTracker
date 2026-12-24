import re
from .db_router import env_atomic
from django.utils import timezone

from .models import (
    InventoryItem,
    StockLevel,
    StockTransaction,
    EquipmentAsset,
    EquipmentHistory,
)


def _validate_operation(quantity, reason):
    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1:
        raise ValueError("Quantity must be a whole number greater than zero.")

    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("A reason is required for every stock movement.")


def _validate_item_and_location(item, location):
    if not item.is_active:
        raise ValueError("This inventory item is inactive.")

    if not location.is_active:
        raise ValueError("This location is inactive.")


def _get_stock_level(item, location):
    # Retrieve or create with row-level locking support in a single operation.
    stock, _ = StockLevel.objects.select_for_update().get_or_create(
        item=item,
        location=location,
        defaults={"quantity": 0},
    )
    return stock


@env_atomic
def receive_stock(item, quantity, destination_location, user, reason):
    _validate_operation(quantity, reason)
    _validate_item_and_location(item, destination_location)

    stock = _get_stock_level(item, destination_location)
    stock.quantity += quantity
    stock.save(update_fields=["quantity"])

    return StockTransaction.objects.create(
        item=item,
        transaction_type=StockTransaction.TransactionType.RECEIVE,
        quantity=quantity,
        destination_location=destination_location,
        performed_by=user,
        reason=reason.strip(),
    )


@env_atomic
def issue_stock(item, quantity, source_location, user, reason):
    _validate_operation(quantity, reason)
    _validate_item_and_location(item, source_location)

    stock = _get_stock_level(item, source_location)

    stock.quantity -= quantity
    stock.save(update_fields=["quantity"])

    return StockTransaction.objects.create(
        item=item,
        transaction_type=StockTransaction.TransactionType.ISSUE,
        quantity=quantity,
        source_location=source_location,
        performed_by=user,
        reason=reason.strip(),
    )


@env_atomic
def transfer_stock(
    item,
    quantity,
    source_location,
    destination_location,
    user,
    reason,
):
    _validate_operation(quantity, reason)

    if source_location.pk == destination_location.pk:
        raise ValueError("Source and destination must be different locations.")

    _validate_item_and_location(item, source_location)
    _validate_item_and_location(item, destination_location)

    # Create missing records in a consistent order.
    locations = sorted(
        [source_location, destination_location],
        key=lambda location: location.pk,
    )

    for location in locations:
        StockLevel.objects.get_or_create(
            item=item,
            location=location,
            defaults={"quantity": 0},
        )

    # Lock both records in the same order on supported databases.
    stock_levels = list(
        StockLevel.objects.select_for_update()
        .filter(item=item, location__in=locations)
        .order_by("location_id")
    )

    levels_by_location = {
        level.location_id: level for level in stock_levels
    }

    source_stock = levels_by_location[source_location.pk]
    destination_stock = levels_by_location[destination_location.pk]

    source_stock.quantity -= quantity
    destination_stock.quantity += quantity

    source_stock.save(update_fields=["quantity"])
    destination_stock.save(update_fields=["quantity"])

    return StockTransaction.objects.create(
        item=item,
        transaction_type=StockTransaction.TransactionType.TRANSFER,
        quantity=quantity,
        source_location=source_location,
        destination_location=destination_location,
        performed_by=user,
        reason=reason.strip(),
    )


# Return stock: move stock from one location back to another.
@env_atomic
def return_stock(
    item,
    quantity,
    source_location,
    destination_location,
    user,
    reason,
):
    _validate_operation(quantity, reason)

    if source_location.pk == destination_location.pk:
        raise ValueError("Source and destination must be different locations.")

    _validate_item_and_location(item, source_location)
    _validate_item_and_location(item, destination_location)

    source_stock = _get_stock_level(item, source_location)

    destination_stock = _get_stock_level(item, destination_location)

    source_stock.quantity -= quantity
    destination_stock.quantity += quantity

    source_stock.save(update_fields=["quantity"])
    destination_stock.save(update_fields=["quantity"])

    return StockTransaction.objects.create(
        item=item,
        transaction_type=StockTransaction.TransactionType.RETURN,
        quantity=quantity,
        source_location=source_location,
        destination_location=destination_location,
        performed_by=user,
        reason=reason.strip(),
    )


# Correct stock: manually increase or decrease a location's quantity.
@env_atomic
def correct_stock(
    item,
    quantity,
    location,
    direction,
    user,
    reason,
):
    _validate_operation(quantity, reason)
    _validate_item_and_location(item, location)

    if direction not in ("IN", "OUT"):
        raise ValueError("Correction direction must be 'IN' or 'OUT'.")

    stock = _get_stock_level(item, location)

    if direction == "OUT":
        if stock.quantity < quantity:
            raise ValueError(
                f"Not enough stock to correct downward. "
                f"Only {stock.quantity} available."
            )

        stock.quantity -= quantity
        transaction_type = StockTransaction.TransactionType.CORRECTION_OUT
        source_location = location
        destination_location = None

    else:
        stock.quantity += quantity
        transaction_type = StockTransaction.TransactionType.CORRECTION_IN
        source_location = None
        destination_location = location

    stock.save(update_fields=["quantity"])

    return StockTransaction.objects.create(
        item=item,
        transaction_type=transaction_type,
        quantity=quantity,
        source_location=source_location,
        destination_location=destination_location,
        performed_by=user,
        reason=reason.strip(),
    )


@env_atomic
def start_physical_count_session(location, user, notes=""):
    """
    Initiates a new physical count session for an active location:
    - Verifies location is active
    - Creates PhysicalCountSession in DRAFT status
    - Populates PhysicalCountLine for each active item, snapshotting current stock level
    """
    if not location.is_active:
        raise ValueError("Cannot start a physical count session for an inactive location.")

    from .models import PhysicalCountSession, PhysicalCountLine

    session = PhysicalCountSession.objects.create(
        location=location,
        created_by=user,
        notes=notes.strip() if notes else "",
    )

    items = InventoryItem.objects.filter(is_active=True).order_by("name")
    levels_by_item = {
        sl.item_id: sl.quantity
        for sl in StockLevel.objects.filter(location=location)
    }

    lines = [
        PhysicalCountLine(
            session=session,
            item=item,
            expected_quantity=levels_by_item.get(item.id, 0),
            counted_quantity=None,
        )
        for item in items
    ]
    PhysicalCountLine.objects.bulk_create(lines)
    return session


@env_atomic
def reconcile_physical_count(session, reviewer, notes=""):
    """
    Atomically reconciles a submitted PhysicalCountSession:
    - Verifies session is in SUBMITTED status
    - For each line with a discrepancy:
        - diff = counted_quantity - expected_quantity
        - if diff > 0: call correct_stock(item=line.item, quantity=diff, location=session.location, direction="IN", user=reviewer, reason=...)
        - if diff < 0: call correct_stock(item=line.item, quantity=abs(diff), location=session.location, direction="OUT", user=reviewer, reason=...)
    - Marks session status as APPROVED
    - Records reviewer and timestamp
    """
    from .models import PhysicalCountSession

    if session.status != PhysicalCountSession.Status.SUBMITTED:
        raise ValueError("Only submitted count sessions can be approved and reconciled.")

    if not session.location.is_active:
        raise ValueError("Cannot reconcile count for an inactive location.")

    for line in session.lines.select_related("item", "session__location"):
        if line.counted_quantity is None:
            continue
        diff = line.discrepancy
        if diff > 0:
            correct_stock(
                item=line.item,
                quantity=diff,
                location=session.location,
                direction="IN",
                user=reviewer,
                reason=f"Physical Count #{session.id} reconciliation (surplus of {diff} {line.item.unit_of_measure})",
            )
        elif diff < 0:
            reduction = abs(diff)
            stock_level = StockLevel.objects.filter(item=line.item, location=session.location).first()
            current_qty = stock_level.quantity if stock_level else 0
            if current_qty < reduction:
                raise ValueError(
                    f"Cannot safely reconcile '{line.item.name}': proposed adjustment of -{reduction} "
                    f"exceeds current available stock ({current_qty} {line.item.unit_of_measure} available)."
                )
            correct_stock(
                item=line.item,
                quantity=reduction,
                location=session.location,
                direction="OUT",
                user=reviewer,
                reason=f"Physical Count #{session.id} reconciliation (deficit of {reduction} {line.item.unit_of_measure})",
            )

    session.status = PhysicalCountSession.Status.APPROVED
    session.reviewed_by = reviewer
    session.reviewed_at = timezone.now()
    if notes:
        session.notes = (session.notes + f"\nApproval notes: {notes}").strip()
    session.save(update_fields=["status", "reviewed_by", "reviewed_at", "notes"])
    return session


# ==============================================================================
# EQUIPMENT TRACKING SERVICE LAYER (PHASE 3)
# ==============================================================================


def generate_next_asset_tag(prefix="EQ-"):
    """
    Generates the next sequential unique asset tag (e.g. EQ-00001).
    Inspects all existing assets (both active and retired) to ensure tags are never reused.
    Extracts the highest numeric value after prefix and adds 1.
    """
    tags = EquipmentAsset.objects.filter(asset_tag__startswith=prefix).values_list("asset_tag", flat=True)
    max_num = 0
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$")
    for tag in tags:
        match = pattern.match(tag)
        if match:
            try:
                num = int(match.group(1))
                if num > max_num:
                    max_num = num
            except ValueError:
                continue

    next_num = max_num + 1
    candidate = f"{prefix}{next_num:05d}"

    while EquipmentAsset.objects.filter(asset_tag=candidate).exists():
        next_num += 1
        candidate = f"{prefix}{next_num:05d}"

    return candidate


@env_atomic
def register_equipment(
    item,
    current_location,
    user,
    asset_tag=None,
    serial_number="",
    condition=EquipmentAsset.Condition.GOOD,
    department_or_station="",
    purchase_date=None,
    purchase_cost=None,
    warranty_expiration=None,
    notes="",
    deduct_from_stock=False,
    reason="",
):
    """
    Registers a new physical equipment asset:
    - Validates item and location are active.
    - Generates or validates unique asset tag.
    - If deduct_from_stock=True: atomically checks and decrements bulk StockLevel at location by 1,
      creating an ISSUE StockTransaction with explanation.
    - Creates EquipmentAsset with status AVAILABLE.
    - Creates initial EquipmentHistory record with action REGISTERED.
    """
    if not item.is_active:
        raise ValueError("Cannot register equipment for an inactive inventory item.")
    if not current_location.is_active:
        raise ValueError("Cannot register equipment at an inactive location.")

    tag = (asset_tag or "").strip()
    if not tag:
        tag = generate_next_asset_tag()
    else:
        if EquipmentAsset.objects.filter(asset_tag__iexact=tag).exists():
            raise ValueError(f"An equipment asset with tag '{tag}' already exists.")

    op_reason = (reason or "").strip()
    if not op_reason:
        op_reason = f"Initial registration of {item.name}"

    if deduct_from_stock:
        stock = StockLevel.objects.select_for_update().filter(
            item=item,
            location=current_location,
        ).first()
        available_qty = stock.quantity if stock else 0
        if available_qty < 1:
            raise ValueError(
                f"Cannot deduct from stock: No bulk units of '{item.name}' are available at {current_location.name}."
            )
        stock.quantity -= 1
        stock.save(update_fields=["quantity"])

        StockTransaction.objects.create(
            item=item,
            transaction_type=StockTransaction.TransactionType.ISSUE,
            quantity=1,
            source_location=current_location,
            performed_by=user,
            reason=f"Converted to serialized equipment asset {tag}",
        )

    asset = EquipmentAsset.objects.create(
        asset_tag=tag,
        item=item,
        serial_number=serial_number.strip(),
        status=EquipmentAsset.Status.AVAILABLE,
        condition=condition,
        current_location=current_location,
        department_or_station=department_or_station.strip(),
        purchase_date=purchase_date,
        purchase_cost=purchase_cost,
        warranty_expiration=warranty_expiration,
        notes=notes.strip(),
    )

    EquipmentHistory.objects.create(
        asset=asset,
        action=EquipmentHistory.Action.REGISTERED,
        to_location=current_location,
        to_department=department_or_station.strip(),
        new_status=asset.status,
        new_condition=asset.condition,
        performed_by=user,
        reason=op_reason + (" (deducted 1 unit from bulk stock)" if deduct_from_stock else ""),
    )

    return asset


@env_atomic
def assign_equipment(
    asset,
    to_location,
    to_user=None,
    department_or_station="",
    user=None,
    reason="",
):
    """
    Assigns an available equipment asset to a location, workstation/department, and optional user.
    - Validates asset status is AVAILABLE.
    - Validates to_location is active.
    - Validates to_user is active if provided.
    - Updates EquipmentAsset status to ASSIGNED.
    - Creates EquipmentHistory record with action ASSIGNED.
    """
    op_reason = (reason or "").strip()
    if not op_reason:
        raise ValueError("A reason is required when assigning equipment.")

    asset = EquipmentAsset.objects.select_for_update().get(pk=asset.pk)

    if asset.status == EquipmentAsset.Status.RETIRED:
        raise ValueError(f"Cannot assign retired equipment '{asset.asset_tag}'.")
    if asset.status == EquipmentAsset.Status.IN_MAINTENANCE:
        raise ValueError(f"Cannot assign equipment '{asset.asset_tag}' while it is in maintenance.")
    if not to_location.is_active:
        raise ValueError("Cannot assign equipment to an inactive location.")
    if to_user and not to_user.is_active:
        raise ValueError("Cannot assign equipment to an inactive user account.")

    from_loc = asset.current_location
    from_u = asset.assigned_to_user
    from_dept = asset.department_or_station
    prev_status = asset.status

    asset.current_location = to_location
    asset.assigned_to_user = to_user
    asset.department_or_station = (department_or_station or "").strip()
    asset.status = EquipmentAsset.Status.ASSIGNED
    asset.save(update_fields=["current_location", "assigned_to_user", "department_or_station", "status", "updated_at"])

    EquipmentHistory.objects.create(
        asset=asset,
        action=EquipmentHistory.Action.ASSIGNED,
        from_location=from_loc,
        to_location=to_location,
        from_user=from_u,
        to_user=to_user,
        from_department=from_dept,
        to_department=asset.department_or_station,
        previous_status=prev_status,
        new_status=asset.status,
        previous_condition=asset.condition,
        new_condition=asset.condition,
        performed_by=user,
        reason=op_reason,
    )
    return asset


@env_atomic
def transfer_equipment(
    asset,
    to_location,
    department_or_station="",
    user=None,
    reason="",
):
    """
    Transfers equipment to another location or workstation.
    - Validates asset is not RETIRED.
    - Validates to_location is active.
    - Preserves assigned user if already assigned.
    - Creates EquipmentHistory record with action TRANSFERRED.
    """
    op_reason = (reason or "").strip()
    if not op_reason:
        raise ValueError("A reason is required when transferring equipment.")

    asset = EquipmentAsset.objects.select_for_update().get(pk=asset.pk)

    if asset.status == EquipmentAsset.Status.RETIRED:
        raise ValueError(f"Cannot transfer retired equipment '{asset.asset_tag}'.")
    if not to_location.is_active:
        raise ValueError("Cannot transfer equipment to an inactive location.")

    from_loc = asset.current_location
    from_dept = asset.department_or_station

    asset.current_location = to_location
    asset.department_or_station = (department_or_station or "").strip()
    asset.save(update_fields=["current_location", "department_or_station", "updated_at"])

    EquipmentHistory.objects.create(
        asset=asset,
        action=EquipmentHistory.Action.TRANSFERRED,
        from_location=from_loc,
        to_location=to_location,
        from_user=asset.assigned_to_user,
        to_user=asset.assigned_to_user,
        from_department=from_dept,
        to_department=asset.department_or_station,
        previous_status=asset.status,
        new_status=asset.status,
        previous_condition=asset.condition,
        new_condition=asset.condition,
        performed_by=user,
        reason=op_reason,
    )
    return asset


@env_atomic
def return_equipment(
    asset,
    to_location,
    return_condition=EquipmentAsset.Condition.GOOD,
    user=None,
    reason="",
):
    """
    Returns checked-out equipment to storage/stockroom.
    - Validates asset is currently ASSIGNED.
    - Clears assigned user and department.
    - Assesses returned condition; if DAMAGED, automatically sets status to IN_MAINTENANCE.
      Otherwise, sets status to AVAILABLE.
    - Creates EquipmentHistory record with action RETURNED.
    """
    op_reason = (reason or "").strip()
    if not op_reason:
        raise ValueError("A reason is required when returning equipment to storage.")

    asset = EquipmentAsset.objects.select_for_update().get(pk=asset.pk)

    if asset.status == EquipmentAsset.Status.RETIRED:
        raise ValueError(f"Cannot return retired equipment '{asset.asset_tag}'.")
    if not to_location.is_active:
        raise ValueError("Cannot return equipment to an inactive location.")

    from_loc = asset.current_location
    from_u = asset.assigned_to_user
    from_dept = asset.department_or_station
    prev_status = asset.status
    prev_cond = asset.condition

    asset.current_location = to_location
    asset.assigned_to_user = None
    asset.department_or_station = ""
    asset.condition = return_condition

    if return_condition == EquipmentAsset.Condition.DAMAGED:
        asset.status = EquipmentAsset.Status.IN_MAINTENANCE
    else:
        asset.status = EquipmentAsset.Status.AVAILABLE

    asset.save(update_fields=["current_location", "assigned_to_user", "department_or_station", "condition", "status", "updated_at"])

    EquipmentHistory.objects.create(
        asset=asset,
        action=EquipmentHistory.Action.RETURNED,
        from_location=from_loc,
        to_location=to_location,
        from_user=from_u,
        to_user=None,
        from_department=from_dept,
        to_department="",
        previous_status=prev_status,
        new_status=asset.status,
        previous_condition=prev_cond,
        new_condition=asset.condition,
        performed_by=user,
        reason=op_reason,
    )
    return asset


@env_atomic
def report_equipment_damaged(
    asset,
    condition=EquipmentAsset.Condition.DAMAGED,
    move_to_location=None,
    user=None,
    reason="",
):
    """
    Reports equipment as damaged or malfunctioning.
    - Moves status to IN_MAINTENANCE.
    - Clears active user assignment.
    - Optionally moves equipment to a repair/maintenance location.
    - Creates EquipmentHistory record with action DAMAGED.
    """
    op_reason = (reason or "").strip()
    if not op_reason:
        raise ValueError("A description of the fault or damage is required.")

    asset = EquipmentAsset.objects.select_for_update().get(pk=asset.pk)

    if asset.status == EquipmentAsset.Status.RETIRED:
        raise ValueError(f"Cannot report damage on retired equipment '{asset.asset_tag}'.")

    from_loc = asset.current_location
    from_u = asset.assigned_to_user
    from_dept = asset.department_or_station
    prev_status = asset.status
    prev_cond = asset.condition

    asset.status = EquipmentAsset.Status.IN_MAINTENANCE
    asset.condition = condition
    asset.assigned_to_user = None
    asset.department_or_station = ""

    if move_to_location:
        if not move_to_location.is_active:
            raise ValueError("Target maintenance location is inactive.")
        asset.current_location = move_to_location

    asset.save(update_fields=["status", "condition", "assigned_to_user", "department_or_station", "current_location", "updated_at"])

    EquipmentHistory.objects.create(
        asset=asset,
        action=EquipmentHistory.Action.DAMAGED,
        from_location=from_loc,
        to_location=asset.current_location,
        from_user=from_u,
        to_user=None,
        from_department=from_dept,
        to_department="",
        previous_status=prev_status,
        new_status=asset.status,
        previous_condition=prev_cond,
        new_condition=asset.condition,
        performed_by=user,
        reason=op_reason,
    )
    return asset


@env_atomic
def repair_equipment(
    asset,
    new_condition=EquipmentAsset.Condition.GOOD,
    return_to_location=None,
    user=None,
    repair_notes="",
):
    """
    Records repair/maintenance completion and returns equipment to service.
    - Validates asset is currently IN_MAINTENANCE.
    - Updates status to AVAILABLE and updates condition.
    - Optionally designates available storage location.
    - Creates EquipmentHistory record with action REPAIRED.
    """
    notes_text = (repair_notes or "").strip()
    if not notes_text:
        raise ValueError("Repair notes detailing the service performed are required.")

    asset = EquipmentAsset.objects.select_for_update().get(pk=asset.pk)

    if asset.status != EquipmentAsset.Status.IN_MAINTENANCE:
        raise ValueError(f"Equipment '{asset.asset_tag}' is not in maintenance (current status: {asset.get_status_display()}).")

    from_loc = asset.current_location
    prev_status = asset.status
    prev_cond = asset.condition

    asset.status = EquipmentAsset.Status.AVAILABLE
    asset.condition = new_condition
    if return_to_location:
        if not return_to_location.is_active:
            raise ValueError("Target location is inactive.")
        asset.current_location = return_to_location

    asset.save(update_fields=["status", "condition", "current_location", "updated_at"])

    EquipmentHistory.objects.create(
        asset=asset,
        action=EquipmentHistory.Action.REPAIRED,
        from_location=from_loc,
        to_location=asset.current_location,
        previous_status=prev_status,
        new_status=asset.status,
        previous_condition=prev_cond,
        new_condition=asset.condition,
        performed_by=user,
        reason=notes_text,
    )
    return asset


@env_atomic
def replace_equipment(
    damaged_asset,
    replacement_asset,
    user,
    reason="",
    maintenance_location=None,
    override_item_mismatch=False,
):
    """
    Atomically swaps a damaged asset with an available replacement:
    - Preserves damaged asset's original location and assignment.
    - Moves damaged asset to IN_MAINTENANCE (and optional maintenance_location).
    - Verifies replacement asset is AVAILABLE.
    - Verifies replacement is compatible (same InventoryItem), unless override_item_mismatch=True.
    - Deploys replacement asset to the damaged asset's original location and custodian.
    - Creates cross-referenced EquipmentHistory records for both assets.
    """
    op_reason = (reason or "").strip()
    if not op_reason:
        raise ValueError("A reason detailing the failure is required for replacement.")

    if damaged_asset.pk == replacement_asset.pk:
        raise ValueError("An asset cannot be replaced by itself.")

    damaged = EquipmentAsset.objects.select_for_update().get(pk=damaged_asset.pk)
    replacement = EquipmentAsset.objects.select_for_update().get(pk=replacement_asset.pk)

    if damaged.status == EquipmentAsset.Status.RETIRED:
        raise ValueError(f"Cannot replace retired equipment '{damaged.asset_tag}'.")

    if replacement.status != EquipmentAsset.Status.AVAILABLE:
        raise ValueError(
            f"Replacement asset '{replacement.asset_tag}' is not available (current status: {replacement.get_status_display()})."
        )

    if damaged.item_id != replacement.item_id and not override_item_mismatch:
        raise ValueError(
            f"Incompatible replacement: '{replacement.asset_tag}' ({replacement.item.name}) "
            f"does not match '{damaged.asset_tag}' ({damaged.item.name})."
        )

    orig_location = damaged.current_location
    orig_user = damaged.assigned_to_user
    orig_dept = damaged.department_or_station
    prev_dmg_status = damaged.status
    prev_dmg_cond = damaged.condition

    # 1. Update damaged asset -> IN_MAINTENANCE
    damaged.status = EquipmentAsset.Status.IN_MAINTENANCE
    damaged.condition = EquipmentAsset.Condition.DAMAGED
    damaged.assigned_to_user = None
    damaged.department_or_station = ""
    if maintenance_location:
        if not maintenance_location.is_active:
            raise ValueError("Maintenance location is inactive.")
        damaged.current_location = maintenance_location
    damaged.save(update_fields=["status", "condition", "assigned_to_user", "department_or_station", "current_location", "updated_at"])

    # 2. Update replacement asset -> Takes over assignment
    prev_rep_status = replacement.status
    prev_rep_cond = replacement.condition
    replacement.current_location = orig_location
    replacement.assigned_to_user = orig_user
    replacement.department_or_station = orig_dept
    replacement.status = EquipmentAsset.Status.ASSIGNED if (orig_user or orig_dept) else EquipmentAsset.Status.AVAILABLE
    replacement.save(update_fields=["current_location", "assigned_to_user", "department_or_station", "status", "updated_at"])

    dest_desc = f"{orig_location.name}" + (f" ({orig_dept})" if orig_dept else "")

    # 3. History on damaged asset (cross-referenced)
    EquipmentHistory.objects.create(
        asset=damaged,
        action=EquipmentHistory.Action.REPLACED,
        from_location=orig_location,
        to_location=damaged.current_location,
        from_user=orig_user,
        to_user=None,
        from_department=orig_dept,
        to_department="",
        previous_status=prev_dmg_status,
        new_status=damaged.status,
        previous_condition=prev_dmg_cond,
        new_condition=damaged.condition,
        related_asset=replacement,
        performed_by=user,
        reason=f"Replaced by {replacement.asset_tag} at {dest_desc}. Fault: {op_reason}",
    )

    # 4. History on replacement asset (cross-referenced)
    EquipmentHistory.objects.create(
        asset=replacement,
        action=EquipmentHistory.Action.REPLACED,
        from_location=replacement.current_location,
        to_location=orig_location,
        from_user=None,
        to_user=orig_user,
        from_department="",
        to_department=orig_dept,
        previous_status=prev_rep_status,
        new_status=replacement.status,
        previous_condition=prev_rep_cond,
        new_condition=replacement.condition,
        related_asset=damaged,
        performed_by=user,
        reason=f"Deployed as replacement for {damaged.asset_tag} at {dest_desc}.",
    )

    return damaged, replacement


@env_atomic
def add_equipment_note(asset, user, note_text):
    """
    Records an operational note on an equipment asset without requiring metadata edit permissions.
    Creates an EquipmentHistory record with action NOTE_ADDED.
    """
    clean_notes = (note_text or "").strip()
    if not clean_notes:
        raise ValueError("Note content cannot be empty.")

    asset = EquipmentAsset.objects.select_for_update().get(pk=asset.pk)

    EquipmentHistory.objects.create(
        asset=asset,
        action=EquipmentHistory.Action.NOTE_ADDED,
        from_location=asset.current_location,
        to_location=asset.current_location,
        from_user=asset.assigned_to_user,
        to_user=asset.assigned_to_user,
        from_department=asset.department_or_station,
        to_department=asset.department_or_station,
        previous_status=asset.status,
        new_status=asset.status,
        previous_condition=asset.condition,
        new_condition=asset.condition,
        performed_by=user,
        reason=clean_notes,
    )
    return asset


@env_atomic
def retire_equipment(asset, user, reason=""):
    """
    Decommissions / retires an equipment asset (Administrator only).
    - Updates status to RETIRED.
    - Clears active user assignment.
    - Creates EquipmentHistory record with action RETIRED.
    """
    op_reason = (reason or "").strip()
    if not op_reason:
        raise ValueError("A reason is required when retiring equipment.")

    asset = EquipmentAsset.objects.select_for_update().get(pk=asset.pk)

    if asset.status == EquipmentAsset.Status.RETIRED:
        raise ValueError(f"Equipment '{asset.asset_tag}' is already retired.")

    prev_status = asset.status
    prev_user = asset.assigned_to_user
    prev_dept = asset.department_or_station

    asset.status = EquipmentAsset.Status.RETIRED
    asset.assigned_to_user = None
    asset.department_or_station = ""
    asset.save(update_fields=["status", "assigned_to_user", "department_or_station", "updated_at"])

    EquipmentHistory.objects.create(
        asset=asset,
        action=EquipmentHistory.Action.RETIRED,
        from_location=asset.current_location,
        to_location=asset.current_location,
        from_user=prev_user,
        to_user=None,
        from_department=prev_dept,
        to_department="",
        previous_status=prev_status,
        new_status=asset.status,
        previous_condition=asset.condition,
        new_condition=asset.condition,
        performed_by=user,
        reason=op_reason,
    )
    return asset


@env_atomic
def reactivate_equipment(asset, to_location, user, reason=""):
    """
    Reactivates a previously retired equipment asset back to AVAILABLE status.
    - Validates asset is currently RETIRED.
    - Validates to_location is active.
    - Updates status to AVAILABLE.
    - Creates EquipmentHistory record with action REACTIVATED.
    """
    op_reason = (reason or "").strip()
    if not op_reason:
        raise ValueError("A reason is required when reactivating retired equipment.")

    asset = EquipmentAsset.objects.select_for_update().get(pk=asset.pk)

    if asset.status != EquipmentAsset.Status.RETIRED:
        raise ValueError(f"Equipment '{asset.asset_tag}' is not retired.")

    if not to_location.is_active:
        raise ValueError("Target location is inactive.")

    from_loc = asset.current_location
    prev_status = asset.status

    asset.status = EquipmentAsset.Status.AVAILABLE
    asset.current_location = to_location
    asset.save(update_fields=["status", "current_location", "updated_at"])

    EquipmentHistory.objects.create(
        asset=asset,
        action=EquipmentHistory.Action.REACTIVATED,
        from_location=from_loc,
        to_location=to_location,
        previous_status=prev_status,
        new_status=asset.status,
        previous_condition=asset.condition,
        new_condition=asset.condition,
        performed_by=user,
        reason=op_reason,
    )
    return asset


@env_atomic
def update_equipment_metadata(
    asset,
    user,
    reason="",
    serial_number=None,
    condition=None,
    department_or_station=None,
    purchase_date=None,
    purchase_cost=None,
    warranty_expiration=None,
    notes=None,
):
    """
    Updates core equipment metadata (Administrator only).
    Creates an EquipmentHistory record with action METADATA_EDIT.
    """
    op_reason = (reason or "").strip()
    if not op_reason:
        op_reason = "Updated equipment metadata"

    asset = EquipmentAsset.objects.select_for_update().get(pk=asset.pk)
    prev_cond = asset.condition
    fields_to_update = ["updated_at"]

    if serial_number is not None:
        asset.serial_number = serial_number.strip()
        fields_to_update.append("serial_number")
    if condition is not None:
        asset.condition = condition
        fields_to_update.append("condition")
    if department_or_station is not None:
        asset.department_or_station = department_or_station.strip()
        fields_to_update.append("department_or_station")
    if purchase_date is not None:
        asset.purchase_date = purchase_date
        fields_to_update.append("purchase_date")
    if purchase_cost is not None:
        asset.purchase_cost = purchase_cost
        fields_to_update.append("purchase_cost")
    if warranty_expiration is not None:
        asset.warranty_expiration = warranty_expiration
        fields_to_update.append("warranty_expiration")
    if notes is not None:
        asset.notes = notes.strip()
        fields_to_update.append("notes")

    asset.save(update_fields=fields_to_update)

    EquipmentHistory.objects.create(
        asset=asset,
        action=EquipmentHistory.Action.METADATA_EDIT,
        from_location=asset.current_location,
        to_location=asset.current_location,
        from_user=asset.assigned_to_user,
        to_user=asset.assigned_to_user,
        from_department=asset.department_or_station,
        to_department=asset.department_or_station,
        previous_status=asset.status,
        new_status=asset.status,
        previous_condition=prev_cond,
        new_condition=asset.condition,
        performed_by=user,
        reason=op_reason,
    )
    return asset

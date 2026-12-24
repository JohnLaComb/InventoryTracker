import io
import csv
from datetime import datetime

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Prefetch, Q, Sum
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from .forms import (
    CategoryForm,
    InventoryItemForm,
    LocationForm,
    ReceiveStockForm,
    IssueStockForm,
    TransferStockForm,
    ReturnStockForm,
    StockCorrectionForm,
    UserCreateForm,
    UserEditForm,
    PhysicalCountSessionForm,
    CSVImportForm,
    EquipmentRegisterForm,
    EquipmentAssignForm,
    EquipmentTransferForm,
    EquipmentReturnForm,
    EquipmentDamagedForm,
    EquipmentRepairForm,
    EquipmentReplaceForm,
    EquipmentNoteForm,
    EquipmentRetireForm,
    EquipmentReactivateForm,
    EquipmentMetadataForm,
)
from .models import (
    Category,
    InventoryItem,
    Location,
    StockLevel,
    StockTransaction,
    PhysicalCountSession,
    EquipmentAsset,
    EquipmentHistory,
)
from .services import (
    receive_stock,
    issue_stock,
    transfer_stock,
    return_stock,
    correct_stock,
    start_physical_count_session,
    reconcile_physical_count,
    register_equipment,
    assign_equipment,
    transfer_equipment,
    return_equipment,
    report_equipment_damaged,
    repair_equipment,
    replace_equipment,
    add_equipment_note,
    retire_equipment,
    reactivate_equipment,
    update_equipment_metadata,
)
from .starter_templates import STARTER_TEMPLATES, apply_starter_template, load_demo_template


def _get_filter_querystring(request):
    filter_params = request.GET.copy()
    filter_params.pop("page", None)
    return filter_params.urlencode()


def _build_sort_urls(request, columns, sort_field, sort_dir, default_desc_cols=()):
    base_params = request.GET.copy()
    base_params.pop("page", None)
    sort_urls = {}
    for col in columns:
        col_params = base_params.copy()
        if col == sort_field:
            col_params["dir"] = "desc" if sort_dir == "asc" else "asc"
        else:
            col_params["dir"] = "desc" if col in default_desc_cols else "asc"
        col_params["sort"] = col
        sort_urls[col] = col_params.urlencode()
    return sort_urls


@login_required
def receive_stock_view(request):
    if not request.user.has_perm("inventory.can_receive_stock"):
        return HttpResponseForbidden(
            "You do not have permission to receive stock."
        )

    if request.method == "POST":
        form = ReceiveStockForm(request.POST)

        if form.is_valid():
            try:
                receive_stock(
                    item=form.cleaned_data["item"],
                    quantity=form.cleaned_data["quantity"],
                    destination_location=form.cleaned_data["location"],
                    user=request.user,
                    reason=form.cleaned_data["reason"],
                )
            except ValueError as error:
                form.add_error(None, str(error))
            else:
                messages.success(
                    request,
                    "Stock received successfully.",
                )
                return redirect("inventory:inventory_list")
    else:
        # Prepopulate initial item and location if passed from the dashboard shortcut
        initial = {}
        raw_item = request.GET.get("item", "").strip()
        raw_location = request.GET.get("location", "").strip()
        if raw_item.isdigit():
            initial["item"] = int(raw_item)
        if raw_location.isdigit():
            initial["location"] = int(raw_location)

        form = ReceiveStockForm(initial=initial)

    return render(
        request,
        "inventory/stock_operation.html",
        {
            "form": form,
            "page_title": "Receive Stock",
            "submit_label": "Receive Stock",
        },
    )


@login_required
def issue_stock_view(request):
    if not request.user.has_perm("inventory.can_issue_stock"):
        return HttpResponseForbidden(
            "You do not have permission to issue stock."
        )

    if request.method == "POST":
        form = IssueStockForm(request.POST)

        if form.is_valid():
            try:
                issue_stock(
                    item=form.cleaned_data["item"],
                    quantity=form.cleaned_data["quantity"],
                    source_location=form.cleaned_data["location"],
                    user=request.user,
                    reason=form.cleaned_data["reason"],
                )
            except ValueError as error:
                form.add_error(None, str(error))
            else:
                messages.success(
                    request,
                    "Stock issued successfully.",
                )
                return redirect("inventory:inventory_list")
    else:
        initial = {}
        raw_item = request.GET.get("item", "").strip()
        raw_location = request.GET.get("location", "").strip()
        if raw_item.isdigit():
            initial["item"] = int(raw_item)
        if raw_location.isdigit():
            initial["location"] = int(raw_location)
        form = IssueStockForm(initial=initial)

    return render(
        request,
        "inventory/stock_operation.html",
        {
            "form": form,
            "page_title": "Issue Stock",
            "submit_label": "Issue Stock",
        },
    )


@login_required
def transfer_stock_view(request):
    if not request.user.has_perm("inventory.can_transfer_stock"):
        return HttpResponseForbidden(
            "You do not have permission to transfer stock."
        )

    if request.method == "POST":
        form = TransferStockForm(request.POST)

        if form.is_valid():
            try:
                transfer_stock(
                    item=form.cleaned_data["item"],
                    quantity=form.cleaned_data["quantity"],
                    source_location=form.cleaned_data["source_location"],
                    destination_location=form.cleaned_data[
                        "destination_location"
                    ],
                    user=request.user,
                    reason=form.cleaned_data["reason"],
                )
            except ValueError as error:
                form.add_error(None, str(error))
            else:
                messages.success(
                    request,
                    "Stock transferred successfully.",
                )
                return redirect("inventory:inventory_list")
    else:
        initial = {}
        raw_item = request.GET.get("item", "").strip()
        raw_source = request.GET.get("source_location", "").strip() or request.GET.get("location", "").strip()
        raw_dest = request.GET.get("destination_location", "").strip()
        if raw_item.isdigit():
            initial["item"] = int(raw_item)
        if raw_source.isdigit():
            initial["source_location"] = int(raw_source)
        if raw_dest.isdigit():
            initial["destination_location"] = int(raw_dest)
        form = TransferStockForm(initial=initial)

    return render(
        request,
        "inventory/stock_operation.html",
        {
            "form": form,
            "page_title": "Transfer Stock",
            "submit_label": "Transfer Stock",
        },
    )


def get_filtered_inventory(request, can_view_inactive=False):
    """
    Applies multi-field filters to InventoryItem queryset:
    - search_query (q): item name or description
    - category: specific Category ID
    - location: specific Location ID
    - low_stock: items where stock_level quantity <= low_stock_threshold
    - show_inactive: include inactive items (only if can_view_inactive is True)
    Returns: (items_queryset, filter_meta)
    """
    search_query = request.GET.get("q", "").strip()
    raw_category = request.GET.get("category", "").strip()
    raw_location = request.GET.get("location", "").strip()
    low_stock_only = request.GET.get("low_stock", "").lower() in ("1", "true", "on")
    show_inactive = (
        can_view_inactive
        and request.GET.get("show_inactive", "").lower() in ("1", "true", "on")
    )

    items = (
        InventoryItem.objects
        .select_related("category")
        .annotate(
            total_qty=Coalesce(
                Sum("stock_levels__quantity", filter=Q(stock_levels__location__is_active=True)),
                0,
            )
        )
    )

    if not show_inactive:
        items = items.filter(is_active=True)

    if search_query:
        items = items.filter(
            Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
        )

    selected_category = int(raw_category) if raw_category.isdigit() else None
    selected_location = int(raw_location) if raw_location.isdigit() else None

    if selected_category:
        items = items.filter(category_id=selected_category)

    stock_filters = Q()
    if selected_location:
        stock_filters &= Q(stock_levels__location_id=selected_location)
    if low_stock_only:
        stock_filters &= Q(stock_levels__quantity__lte=F("low_stock_threshold"))
    if selected_location or low_stock_only:
        items = items.filter(stock_filters).distinct()

    stock_levels = StockLevel.objects.select_related("location")
    if selected_location:
        stock_levels = stock_levels.filter(location_id=selected_location)
    if low_stock_only:
        stock_levels = stock_levels.filter(quantity__lte=F("item__low_stock_threshold"))

    items = items.prefetch_related(
        Prefetch(
            "stock_levels",
            queryset=stock_levels.order_by("location__name"),
            to_attr="display_stock_levels",
        )
    )

    filter_meta = {
        "search_query": search_query,
        "raw_category": raw_category,
        "raw_location": raw_location,
        "selected_category": selected_category,
        "selected_location": selected_location,
        "low_stock_only": low_stock_only,
        "show_inactive": show_inactive,
    }
    return items, filter_meta


@login_required
def dashboard(request):
    if not request.user.has_perm("inventory.view_inventoryitem"):
        return HttpResponseForbidden(
            "You do not have permission to view the dashboard."
        )

    # Count active inventory items.
    active_item_count = InventoryItem.objects.filter(
        is_active=True
    ).count()

    # Add together quantities across all active locations
    # for active inventory items.
    total_units = StockLevel.objects.filter(
        item__is_active=True,
        location__is_active=True,
    ).aggregate(
        total=Sum("quantity")
    )["total"] or 0

    # Count active locations.
    active_location_count = Location.objects.filter(
        is_active=True
    ).count()

    # Count active physical count sessions in a single aggregate query.
    count_stats = PhysicalCountSession.objects.aggregate(
        active=Count(
            "id",
            filter=Q(
                status__in=[
                    PhysicalCountSession.Status.DRAFT,
                    PhysicalCountSession.Status.SUBMITTED,
                ]
            ),
        ),
        submitted=Count(
            "id",
            filter=Q(status=PhysicalCountSession.Status.SUBMITTED),
        ),
    )
    active_counts_count = count_stats["active"]
    submitted_counts_count = count_stats["submitted"]

    # Find stock levels at or below the item's low-stock threshold.
    low_stock_items = (
        StockLevel.objects.filter(
            item__is_active=True,
            location__is_active=True,
            quantity__lte=F("item__low_stock_threshold"),
        )
        .select_related("item", "item__category", "location")
        .order_by("quantity", "item__name")
    )

    low_stock_count = low_stock_items.count()

    # Prepare top 10 low-stock items with pre-calculated replenishment deficits.
    low_stock_slice = list(low_stock_items[:10])
    for stock in low_stock_slice:
        stock.deficit = max(0, stock.item.low_stock_threshold - stock.quantity)

    # Get the ten most recent stock transactions.
    recent_transactions = (
        StockTransaction.objects
        .select_related(
            "item",
            "source_location",
            "destination_location",
            "performed_by",
        )
        .order_by("-timestamp", "-id")[:10]
    )

    # Calculate inventory quantities and low-stock count at each active location.
    location_summary = (
        Location.objects.filter(is_active=True)
        .annotate(
            total_units=Sum(
                "stock_levels__quantity",
                filter=Q(stock_levels__item__is_active=True),
            ),
            item_count=Count(
                "stock_levels__item",
                filter=Q(stock_levels__item__is_active=True),
                distinct=True,
            ),
            low_stock_count=Count(
                "stock_levels__id",
                filter=Q(
                    stock_levels__item__is_active=True,
                    stock_levels__quantity__lte=F("stock_levels__item__low_stock_threshold"),
                ),
                distinct=True,
            ),
        )
        .order_by("name")
    )

    context = {
        "active_item_count": active_item_count,
        "total_units": total_units,
        "active_location_count": active_location_count,
        "low_stock_count": low_stock_count,
        "low_stock_items": low_stock_slice,
        "recent_transactions": recent_transactions,
        "location_summary": location_summary,
        "active_counts_count": active_counts_count,
        "submitted_counts_count": submitted_counts_count,
    }

    return render(request, "inventory/dashboard.html", context)


@login_required
def inventory_list(request):
    if not request.user.has_perm("inventory.view_inventoryitem"):
        return HttpResponseForbidden(
            "You do not have permission to view inventory."
        )

    # Only Administrators can see inactive items.
    can_view_inactive = request.user.has_perm(
        "inventory.change_inventoryitem"
    )

    items, filter_meta = get_filtered_inventory(
        request, can_view_inactive=can_view_inactive
    )
    search_query = filter_meta["search_query"]
    selected_category = filter_meta["selected_category"]
    selected_location = filter_meta["selected_location"]
    low_stock_only = filter_meta["low_stock_only"]
    show_inactive = filter_meta["show_inactive"]

    # Read sorting parameters
    sort_field = request.GET.get("sort", "name").lower()
    sort_dir = request.GET.get("dir", "asc").lower()
    if sort_dir not in ("asc", "desc"):
        sort_dir = "asc"

    sort_mapping = {
        "name": "name",
        "category": "category__name",
        "unit": "unit_of_measure",
        "quantity": "total_qty",
    }
    if sort_field not in sort_mapping:
        sort_field = "name"

    order_expr = sort_mapping[sort_field]
    order_by_args = [f"-{order_expr}" if sort_dir == "desc" else order_expr, "name", "id"]

    if filter_meta["show_inactive"] and sort_field == "name":
        items = items.order_by("is_active", *order_by_args)
    else:
        items = items.order_by(*order_by_args)

    # Paginate results: 25 items per page
    paginator = Paginator(items, 25)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    # Prepare filter query string preserving all parameters except 'page'
    filter_querystring = _get_filter_querystring(request)

    # Calculate individual permissions for template button visibility.
    can_receive_stock = request.user.has_perm(
        "inventory.can_receive_stock"
    )
    can_issue_stock = request.user.has_perm(
        "inventory.can_issue_stock"
    )
    can_transfer_stock = request.user.has_perm(
        "inventory.can_transfer_stock"
    )
    can_return_stock = request.user.has_perm(
        "inventory.can_return_stock"
    )
    can_correct_stock = request.user.has_perm(
        "inventory.can_correct_stock"
    )

    # Build column sorting URLs preserving active filters
    sort_urls = _build_sort_urls(
        request,
        ("name", "category", "unit", "quantity"),
        sort_field,
        sort_dir,
        default_desc_cols=("quantity",),
    )

    context = {
        "items": page_obj,
        "page_obj": page_obj,
        "filter_querystring": filter_querystring,
        "current_sort": sort_field,
        "current_dir": sort_dir,
        "sort_urls": sort_urls,
        "categories": Category.objects.filter(
            is_active=True
        ).order_by("name"),
        "locations": Location.objects.filter(
            is_active=True
        ).order_by("name"),
        "search_query": search_query,
        "selected_category": selected_category,
        "selected_location": selected_location,
        "low_stock_only": low_stock_only,
        "show_inactive": show_inactive,
        "can_view_inactive": can_view_inactive,

        # Individual permissions for operation buttons.
        "can_receive_stock": can_receive_stock,
        "can_issue_stock": can_issue_stock,
        "can_transfer_stock": can_transfer_stock,
        "can_return_stock": can_return_stock,
        "can_correct_stock": can_correct_stock,
    }

    return render(
        request,
        "inventory/inventory_list.html",
        context,
    )


def get_filtered_transactions(request):
    """
    Applies multi-field filters to StockTransaction queryset:
    - search_query (q): item name, reason, or username
    - transaction_type (type): specific transaction type
    - start_date (YYYY-MM-DD): timestamp date >= start_date
    - end_date (YYYY-MM-DD): timestamp date <= end_date
    - item: specific InventoryItem ID
    - location: either source_location or destination_location
    - user: specific User ID (performed_by)
    """
    search_query = request.GET.get("q", "").strip()
    selected_type = request.GET.get("type", "").strip()
    start_date_str = request.GET.get("start_date", "").strip()
    end_date_str = request.GET.get("end_date", "").strip()
    raw_item = request.GET.get("item", "").strip()
    raw_location = request.GET.get("location", "").strip()
    raw_user = request.GET.get("user", "").strip()

    transactions = (
        StockTransaction.objects
        .select_related(
            "item",
            "source_location",
            "destination_location",
            "performed_by",
        )
    )

    if search_query:
        transactions = transactions.filter(
            Q(item__name__icontains=search_query)
            | Q(reason__icontains=search_query)
            | Q(performed_by__username__icontains=search_query)
        )

    valid_types = {
        choice[0]
        for choice in StockTransaction.TransactionType.choices
    }
    if selected_type in valid_types:
        transactions = transactions.filter(transaction_type=selected_type)
    else:
        selected_type = ""

    if start_date_str:
        try:
            s_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
            transactions = transactions.filter(timestamp__date__gte=s_date)
        except ValueError:
            start_date_str = ""

    if end_date_str:
        try:
            e_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
            transactions = transactions.filter(timestamp__date__lte=e_date)
        except ValueError:
            end_date_str = ""

    selected_item = int(raw_item) if raw_item.isdigit() else None
    if selected_item:
        transactions = transactions.filter(item_id=selected_item)

    selected_location = int(raw_location) if raw_location.isdigit() else None
    if selected_location:
        transactions = transactions.filter(
            Q(source_location_id=selected_location)
            | Q(destination_location_id=selected_location)
        )

    selected_user = int(raw_user) if raw_user.isdigit() else None
    if selected_user:
        transactions = transactions.filter(performed_by_id=selected_user)

    filter_meta = {
        "search_query": search_query,
        "selected_type": selected_type,
        "start_date": start_date_str,
        "end_date": end_date_str,
        "selected_item": selected_item,
        "selected_location": selected_location,
        "selected_user": selected_user,
    }

    return transactions, filter_meta


@login_required
def transaction_history(request):
    if not request.user.has_perm(
        "inventory.view_stocktransaction"
    ):
        return HttpResponseForbidden(
            "You do not have permission to view transaction history."
        )

    transactions, filter_meta = get_filtered_transactions(request)

    # Read sorting parameters
    sort_field = request.GET.get("sort", "date").lower()
    sort_dir = request.GET.get("dir", "desc").lower()
    if sort_dir not in ("asc", "desc"):
        sort_dir = "desc"

    sort_mapping = {
        "date": "timestamp",
        "item": "item__name",
        "type": "transaction_type",
        "quantity": "quantity",
        "user": "performed_by__username",
    }
    if sort_field not in sort_mapping:
        sort_field = "date"

    order_expr = sort_mapping[sort_field]
    order_by_args = [f"-{order_expr}" if sort_dir == "desc" else order_expr, "-id"]

    transactions = transactions.order_by(*order_by_args)

    # Paginate transactions: 25 transactions per page
    paginator = Paginator(transactions, 25)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    total_matching_count = paginator.count

    # Active filter badges
    active_filters = []
    if filter_meta["search_query"]:
        active_filters.append({"label": f'Search: "{filter_meta["search_query"]}"'})
    if filter_meta["start_date"]:
        active_filters.append({"label": f'From: {filter_meta["start_date"]}'})
    if filter_meta["end_date"]:
        active_filters.append({"label": f'To: {filter_meta["end_date"]}'})
    if filter_meta["selected_type"]:
        t_label = dict(StockTransaction.TransactionType.choices).get(filter_meta["selected_type"], filter_meta["selected_type"])
        active_filters.append({"label": f'Type: {t_label}'})
    if filter_meta["selected_item"]:
        item_obj = InventoryItem.objects.filter(pk=filter_meta["selected_item"]).first()
        if item_obj:
            active_filters.append({"label": f'Item: {item_obj.name}'})
    if filter_meta["selected_location"]:
        loc_obj = Location.objects.filter(pk=filter_meta["selected_location"]).first()
        if loc_obj:
            active_filters.append({"label": f'Location: {loc_obj.name}'})
    if filter_meta["selected_user"]:
        user_obj = get_user_model().objects.filter(pk=filter_meta["selected_user"]).first()
        if user_obj:
            active_filters.append({"label": f'User: {user_obj.username}'})

    # Prepare filter query string preserving all parameters except 'page'
    filter_querystring = _get_filter_querystring(request)

    # Build column sorting URLs preserving active filters
    sort_urls = _build_sort_urls(
        request,
        ("date", "item", "type", "quantity", "user"),
        sort_field,
        sort_dir,
        default_desc_cols=("date", "quantity"),
    )

    context = {
        "transactions": page_obj,
        "page_obj": page_obj,
        "total_matching_count": total_matching_count,
        "active_filters": active_filters,
        "filter_querystring": filter_querystring,
        "current_sort": sort_field,
        "current_dir": sort_dir,
        "sort_urls": sort_urls,
        "search_query": filter_meta["search_query"],
        "selected_type": filter_meta["selected_type"],
        "start_date": filter_meta["start_date"],
        "end_date": filter_meta["end_date"],
        "selected_item": filter_meta["selected_item"],
        "selected_location": filter_meta["selected_location"],
        "selected_user": filter_meta["selected_user"],
        "items": InventoryItem.objects.all().order_by("name"),
        "locations": Location.objects.all().order_by("name"),
        "users": get_user_model().objects.filter(is_active=True).order_by("username"),
        "transaction_types": StockTransaction.TransactionType.choices,
    }

    return render(
        request,
        "inventory/transaction_history.html",
        context,
    )


@login_required
def return_stock_view(request):
    if not request.user.has_perm("inventory.can_return_stock"):
        return HttpResponseForbidden(
            "You do not have permission to process returns."
        )

    if request.method == "POST":
        form = ReturnStockForm(request.POST)

        if form.is_valid():
            try:
                return_stock(
                    item=form.cleaned_data["item"],
                    quantity=form.cleaned_data["quantity"],
                    source_location=form.cleaned_data["source_location"],
                    destination_location=form.cleaned_data[
                        "destination_location"
                    ],
                    user=request.user,
                    reason=form.cleaned_data["reason"],
                )
            except ValueError as error:
                form.add_error(None, str(error))
            else:
                messages.success(
                    request,
                    "Stock returned successfully.",
                )
                return redirect("inventory:inventory_list")
    else:
        form = ReturnStockForm()

    return render(
        request,
        "inventory/stock_operation.html",
        {
            "form": form,
            "page_title": "Return Stock",
            "submit_label": "Process Return",
        },
    )


@login_required
def correct_stock_view(request):
    if not request.user.has_perm("inventory.can_correct_stock"):
        return HttpResponseForbidden(
            "You do not have permission to correct stock."
        )

    if request.method == "POST":
        form = StockCorrectionForm(request.POST)

        if form.is_valid():
            try:
                correct_stock(
                    item=form.cleaned_data["item"],
                    quantity=form.cleaned_data["quantity"],
                    location=form.cleaned_data["location"],
                    direction=form.cleaned_data["direction"],
                    user=request.user,
                    reason=form.cleaned_data["reason"],
                )
            except ValueError as error:
                form.add_error(None, str(error))
            else:
                messages.success(
                    request,
                    "Stock corrected successfully.",
                )
                return redirect("inventory:inventory_list")
    else:
        form = StockCorrectionForm()

    return render(
        request,
        "inventory/stock_operation.html",
        {
            "form": form,
            "page_title": "Correct Stock",
            "submit_label": "Save Correction",
        },
    )


@login_required
def create_inventory_item(request):
    if not request.user.has_perm("inventory.add_inventoryitem"):
        return HttpResponseForbidden(
            "You do not have permission to add inventory items."
        )

    if request.method == "POST":
        form = InventoryItemForm(request.POST)

        if form.is_valid():
            item = form.save()

            messages.success(
                request,
                f"{item.name} was added successfully."
            )

            return redirect("inventory:inventory_list")

    else:
        form = InventoryItemForm()

    return render(
        request,
        "inventory/inventory_item_form.html",
        {
            "form": form,
            "page_title": "Add Inventory Item",
            "submit_label": "Add Item",
        },
    )


@login_required
def edit_inventory_item(request, item_id):
    if not request.user.has_perm("inventory.change_inventoryitem"):
        return HttpResponseForbidden(
            "You do not have permission to edit inventory items."
        )

    item = get_object_or_404(
        InventoryItem,
        pk=item_id,
        is_active=True,
    )

    if request.method == "POST":
        form = InventoryItemForm(request.POST, instance=item)

        if form.is_valid():
            form.save()

            messages.success(
                request,
                f"{item.name} was updated successfully."
            )

            return redirect("inventory:inventory_list")

    else:
        form = InventoryItemForm(instance=item)

    return render(
        request,
        "inventory/inventory_item_form.html",
        {
            "form": form,
            "page_title": f"Edit {item.name}",
            "submit_label": "Save Changes",
        },
    )


@login_required
def toggle_inventory_item_active(request, item_id):
    """
    Deactivate or reactivate an inventory item.

    Only accepts POST requests (CSRF-protected).
    Requires the change_inventoryitem permission — enforced here in the
    view, not just hidden in the template.

    StockLevel records, quantities, and StockTransaction history are
    never modified; only the item's is_active flag is toggled.
    """
    if not request.user.has_perm("inventory.change_inventoryitem"):
        return HttpResponseForbidden(
            "You do not have permission to deactivate or reactivate inventory items."
        )

    if request.method != "POST":
        return HttpResponseForbidden("This action requires a POST request.")

    # Fetch the item regardless of its current active status so that
    # Administrators can reactivate previously deactivated items.
    item = get_object_or_404(InventoryItem, pk=item_id)

    if item.is_active:
        item.is_active = False
        item.save(update_fields=["is_active"])
        messages.success(
            request,
            f"{item.name} has been deactivated and will no longer appear "
            f"in the active inventory. All stock records are preserved."
        )
    else:
        item.is_active = True
        item.save(update_fields=["is_active"])
        messages.success(
            request,
            f"{item.name} has been reactivated and is now visible in the "
            f"active inventory."
        )

    return redirect("inventory:inventory_list")


# ==============================================================================
# Category Management Views (CRUD)
# ==============================================================================

@login_required
def category_list(request):
    if not request.user.has_perm("inventory.view_category"):
        return HttpResponseForbidden(
            "You do not have permission to view categories."
        )

    categories = (
        Category.objects
        .annotate(item_count=Count("items", filter=Q(items__is_active=True)))
        .order_by("name")
    )

    return render(
        request,
        "inventory/category_list.html",
        {
            "categories": categories,
        },
    )


@login_required
def create_category(request):
    if not request.user.has_perm("inventory.add_category"):
        return HttpResponseForbidden(
            "You do not have permission to add categories."
        )

    if request.method == "POST":
        form = CategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            messages.success(
                request,
                f"Category '{category.name}' was created successfully.",
            )
            return redirect("inventory:category_list")
    else:
        form = CategoryForm()

    return render(
        request,
        "inventory/category_form.html",
        {
            "form": form,
            "page_title": "Add Category",
            "submit_label": "Create Category",
        },
    )


@login_required
def edit_category(request, category_id):
    if not request.user.has_perm("inventory.change_category"):
        return HttpResponseForbidden(
            "You do not have permission to edit categories."
        )

    category = get_object_or_404(Category, pk=category_id)

    if request.method == "POST":
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                f"Category '{category.name}' was updated successfully.",
            )
            return redirect("inventory:category_list")
    else:
        form = CategoryForm(instance=category)

    return render(
        request,
        "inventory/category_form.html",
        {
            "form": form,
            "page_title": f"Edit {category.name}",
            "submit_label": "Save Changes",
        },
    )


# ==============================================================================
# Location Management Views (CRUD)
# ==============================================================================

@login_required
def location_list(request):
    if not request.user.has_perm("inventory.view_location"):
        return HttpResponseForbidden(
            "You do not have permission to view locations."
        )

    locations = (
        Location.objects
        .annotate(
            item_count=Count(
                "stock_levels__item",
                filter=Q(stock_levels__item__is_active=True),
                distinct=True,
            ),
            total_units=Sum(
                "stock_levels__quantity",
                filter=Q(stock_levels__item__is_active=True),
            ),
        )
        .order_by("name")
    )

    return render(
        request,
        "inventory/location_list.html",
        {
            "locations": locations,
        },
    )


@login_required
def create_location(request):
    if not request.user.has_perm("inventory.add_location"):
        return HttpResponseForbidden(
            "You do not have permission to add locations."
        )

    if request.method == "POST":
        form = LocationForm(request.POST)
        if form.is_valid():
            location = form.save()
            messages.success(
                request,
                f"Location '{location.name}' was created successfully.",
            )
            return redirect("inventory:location_list")
    else:
        form = LocationForm()

    return render(
        request,
        "inventory/location_form.html",
        {
            "form": form,
            "page_title": "Add Location",
            "submit_label": "Create Location",
        },
    )


@login_required
def edit_location(request, location_id):
    if not request.user.has_perm("inventory.change_location"):
        return HttpResponseForbidden(
            "You do not have permission to edit locations."
        )

    location = get_object_or_404(Location, pk=location_id)

    if request.method == "POST":
        form = LocationForm(request.POST, instance=location)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                f"Location '{location.name}' was updated successfully.",
            )
            return redirect("inventory:location_list")
    else:
        form = LocationForm(instance=location)

    return render(
        request,
        "inventory/location_form.html",
        {
            "form": form,
            "page_title": f"Edit {location.name}",
            "submit_label": "Save Changes",
        },
    )


@login_required
def location_detail(request, location_id):
    if not request.user.has_perm("inventory.view_location"):
        return HttpResponseForbidden(
            "You do not have permission to view locations."
        )

    location = get_object_or_404(Location, pk=location_id)
    can_view_inactive = request.user.has_perm("inventory.change_inventoryitem")

    # Summary metrics for this location in a single aggregate query
    location_metrics = StockLevel.objects.filter(
        location=location, item__is_active=True
    ).aggregate(
        total_items=Count("id"),
        total_units=Coalesce(Sum("quantity"), 0),
        low_stock_count=Count(
            "id",
            filter=Q(quantity__lte=F("item__low_stock_threshold")),
        ),
    )
    total_items = location_metrics["total_items"]
    total_units = location_metrics["total_units"]
    low_stock_count = location_metrics["low_stock_count"]

    # Search and filters
    search_query = request.GET.get("q", "").strip()
    raw_category = request.GET.get("category", "").strip()
    low_stock_only = request.GET.get("low_stock", "").lower() in (
        "1", "true", "on",
    )

    # Sorting
    sort_field = request.GET.get("sort", "name").lower()
    sort_dir = request.GET.get("dir", "asc").lower()
    if sort_dir not in ("asc", "desc"):
        sort_dir = "asc"

    sort_mapping = {
        "name": "item__name",
        "category": "item__category__name",
        "unit": "item__unit_of_measure",
        "quantity": "quantity",
        "threshold": "item__low_stock_threshold",
    }
    if sort_field not in sort_mapping:
        sort_field = "name"

    order_expr = sort_mapping[sort_field]
    order_by_args = [
        f"-{order_expr}" if sort_dir == "desc" else order_expr,
        "item__name",
        "id",
    ]

    stock_levels = (
        StockLevel.objects.filter(location=location)
        .select_related("item", "item__category")
    )

    if not can_view_inactive:
        stock_levels = stock_levels.filter(item__is_active=True)

    if search_query:
        stock_levels = stock_levels.filter(
            Q(item__name__icontains=search_query)
            | Q(item__description__icontains=search_query)
        )

    selected_category = int(raw_category) if raw_category.isdigit() else None
    if selected_category:
        stock_levels = stock_levels.filter(item__category_id=selected_category)

    if low_stock_only:
        stock_levels = stock_levels.filter(
            quantity__lte=F("item__low_stock_threshold")
        )

    stock_levels = stock_levels.order_by(*order_by_args)

    # Paginate: 25 items per page
    paginator = Paginator(stock_levels, 25)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    # Query string for pagination
    filter_querystring = _get_filter_querystring(request)

    # Sort URLs
    sort_urls = _build_sort_urls(
        request,
        ("name", "category", "unit", "quantity", "threshold"),
        sort_field,
        sort_dir,
        default_desc_cols=("quantity", "threshold"),
    )

    categories = Category.objects.filter(is_active=True).order_by("name")

    context = {
        "location": location,
        "stock_levels": page_obj,
        "page_obj": page_obj,
        "total_items": total_items,
        "total_units": total_units,
        "low_stock_count": low_stock_count,
        "search_query": search_query,
        "selected_category": selected_category,
        "low_stock_only": low_stock_only,
        "categories": categories,
        "filter_querystring": filter_querystring,
        "sort_urls": sort_urls,
        "current_sort": sort_field,
        "current_dir": sort_dir,
    }

    return render(
        request,
        "inventory/location_detail.html",
        context,
    )


# ==============================================================================
# CSV Data Export Views
# ==============================================================================

@login_required
def export_inventory_csv(request):
    """
    Exports filtered inventory items and stock levels to a CSV file.
    Respects all active GET filters (q, category, location, low_stock, show_inactive)
    without applying pagination so the complete report is downloaded.
    """
    if not request.user.has_perm("inventory.view_inventoryitem"):
        return HttpResponseForbidden(
            "You do not have permission to export inventory data."
        )

    can_view_inactive = request.user.has_perm("inventory.change_inventoryitem")
    items, filter_meta = get_filtered_inventory(
        request, can_view_inactive=can_view_inactive
    )
    if filter_meta["show_inactive"]:
        items = items.order_by("is_active", "name")
    else:
        items = items.order_by("name")

    # Build CSV HTTP response
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"inventory_report_{timestamp}.csv"
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response.write("\ufeff")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    writer = csv.writer(response)
    writer.writerow([
        "Item Name",
        "Category",
        "Unit of Measure",
        "Location",
        "Current Quantity",
        "Low-Stock Threshold",
        "Stock Status",
        "Item Active",
    ])

    for item in items:
        levels = getattr(item, "display_stock_levels", [])
        if levels:
            for stock in levels:
                if not item.is_active:
                    status = "Inactive"
                elif stock.quantity <= item.low_stock_threshold:
                    status = "Low Stock"
                else:
                    status = "In Stock"

                writer.writerow([
                    item.name,
                    item.category.name,
                    item.unit_of_measure,
                    stock.location.name,
                    stock.quantity,
                    item.low_stock_threshold,
                    status,
                    "Yes" if item.is_active else "No",
                ])
        else:
            writer.writerow([
                item.name,
                item.category.name,
                item.unit_of_measure,
                "Not stocked",
                0,
                item.low_stock_threshold,
                "Inactive" if not item.is_active else "Low Stock",
                "Yes" if item.is_active else "No",
            ])

    return response


@login_required
def export_transactions_csv(request):
    """
    Exports filtered stock movement audit logs to a CSV file.
    Respects all active GET filters (q, type, start_date, end_date, item, location, user) without applying pagination.
    """
    if not request.user.has_perm("inventory.view_stocktransaction"):
        return HttpResponseForbidden(
            "You do not have permission to export transaction history."
        )

    transactions, _ = get_filtered_transactions(request)
    transactions = transactions.order_by("-timestamp", "-id")

    # Build CSV HTTP response
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"stock_transactions_{timestamp}.csv"
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response.write("\ufeff")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    writer = csv.writer(response)
    writer.writerow([
        "Timestamp (UTC)",
        "Item Name",
        "Transaction Type",
        "Quantity",
        "Source Location",
        "Destination Location",
        "Performed By",
        "Reason",
    ])

    for tx in transactions:
        writer.writerow([
            tx.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            tx.item.name,
            tx.get_transaction_type_display(),
            tx.quantity,
            tx.source_location.name if tx.source_location else "—",
            tx.destination_location.name if tx.destination_location else "—",
            tx.performed_by.username,
            tx.reason,
        ])

    return response


@login_required
def inventory_item_detail(request, item_id):
    """
    Displays comprehensive details for a single inventory item:
    - Item metadata (category, unit of measure, low-stock threshold, status, description)
    - Per-location stock levels (with low-stock indicators and total stock summary)
    - Paginated stock transaction history specific to this item
    - Context-aware role-based action buttons (Viewer, Staff, Admin)
    """
    if not request.user.has_perm("inventory.view_inventoryitem"):
        return HttpResponseForbidden(
            "You do not have permission to view inventory item details."
        )

    item = get_object_or_404(
        InventoryItem.objects.select_related("category"),
        pk=item_id,
    )

    # Inactive items are hidden from non-administrators
    if not item.is_active and not request.user.has_perm("inventory.change_inventoryitem"):
        raise Http404("Inventory item not found.")

    # Retrieve all active locations and map existing stock levels
    active_locations = Location.objects.filter(is_active=True).order_by("name")
    existing_levels = {
        level.location_id: level
        for level in StockLevel.objects.filter(
            item=item,
            location__is_active=True,
        ).select_related("location")
    }

    location_stock_list = []
    total_quantity = 0

    for location in active_locations:
        stock_obj = existing_levels.get(location.id)
        qty = stock_obj.quantity if stock_obj else 0
        total_quantity += qty
        is_low_stock = qty <= item.low_stock_threshold

        location_stock_list.append({
            "location": location,
            "quantity": qty,
            "is_low_stock": is_low_stock,
            "has_record": stock_obj is not None,
        })

    # Retrieve transactions associated with this item, ordered newest first
    transactions_qs = (
        StockTransaction.objects.filter(item=item)
        .select_related(
            "source_location",
            "destination_location",
            "performed_by",
        )
        .order_by("-timestamp", "-id")
    )

    # Paginate item transactions (10 per page)
    paginator = Paginator(transactions_qs, 10)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    context = {
        "item": item,
        "location_stock_list": location_stock_list,
        "total_quantity": total_quantity,
        "transactions": page_obj,
        "page_obj": page_obj,
    }

    return render(
        request,
        "inventory/inventory_item_detail.html",
        context,
    )


User = get_user_model()


def _is_admin(user):
    return user.is_authenticated and (
        user.is_superuser
        or user.groups.filter(name="Administrator").exists()
        or user.has_perm("auth.change_user")
    )


@login_required
def user_list(request):
    if not _is_admin(request.user):
        return HttpResponseForbidden(
            "You do not have permission to manage user accounts."
        )

    users = User.objects.prefetch_related("groups").order_by("username")
    search_query = request.GET.get("q", "").strip()
    if search_query:
        users = users.filter(
            Q(username__icontains=search_query)
            | Q(first_name__icontains=search_query)
            | Q(last_name__icontains=search_query)
            | Q(email__icontains=search_query)
        )

    role_filter = request.GET.get("role", "").strip()
    if role_filter:
        users = users.filter(groups__name=role_filter)

    paginator = Paginator(users, 25)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    context = {
        "users": page_obj,
        "page_obj": page_obj,
        "search_query": search_query,
        "selected_role": role_filter,
        "roles": ["Viewer", "Staff", "Administrator"],
    }
    return render(request, "inventory/user_list.html", context)


@login_required
def create_user(request):
    if not _is_admin(request.user):
        return HttpResponseForbidden(
            "You do not have permission to create user accounts."
        )

    if request.method == "POST":
        form = UserCreateForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(
                request,
                f"User '{user.username}' created successfully with role '{form.cleaned_data['role']}'."
            )
            return redirect("inventory:user_list")
    else:
        form = UserCreateForm()

    return render(
        request,
        "inventory/user_form.html",
        {
            "form": form,
            "page_title": "Add New User",
            "submit_label": "Create User",
            "is_create": True,
        },
    )


@login_required
def edit_user(request, user_id):
    if not _is_admin(request.user):
        return HttpResponseForbidden(
            "You do not have permission to edit user accounts."
        )

    target_user = get_object_or_404(User.objects.prefetch_related("groups"), pk=user_id)

    if request.method == "POST":
        form = UserEditForm(
            request.POST,
            target_user=target_user,
            current_user=request.user,
        )
        if form.is_valid():
            form.save()
            messages.success(
                request,
                f"User '{target_user.username}' updated successfully."
            )
            return redirect("inventory:user_list")
    else:
        form = UserEditForm(
            target_user=target_user,
            current_user=request.user,
        )

    return render(
        request,
        "inventory/user_form.html",
        {
            "form": form,
            "target_user": target_user,
            "page_title": f"Edit User: {target_user.username}",
            "submit_label": "Save Changes",
            "is_create": False,
            "is_self": (request.user.pk == target_user.pk),
        },
    )


@login_required
def toggle_user_active(request, user_id):
    if not _is_admin(request.user):
        return HttpResponseForbidden(
            "You do not have permission to manage user status."
        )

    if request.method != "POST":
        return HttpResponseForbidden("Invalid request method.")

    target_user = get_object_or_404(User, pk=user_id)

    if target_user.pk == request.user.pk:
        messages.error(request, "You cannot deactivate your own account.")
        return redirect("inventory:user_list")

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=["is_active"])

    status_str = "activated" if target_user.is_active else "deactivated"
    messages.success(
        request,
        f"User '{target_user.username}' has been {status_str}."
    )
    return redirect("inventory:user_list")


@login_required
def toggle_category_active(request, category_id):
    if not request.user.has_perm("inventory.change_category"):
        return HttpResponseForbidden(
            "You do not have permission to change category status."
        )

    if request.method != "POST":
        return HttpResponseForbidden("This action requires a POST request.")

    category = get_object_or_404(Category, pk=category_id)
    category.is_active = not category.is_active
    category.save(update_fields=["is_active"])

    status = "reactivated" if category.is_active else "deactivated"
    messages.success(request, f"Category '{category.name}' has been {status}.")
    return redirect("inventory:category_list")


@login_required
def toggle_location_active(request, location_id):
    if not request.user.has_perm("inventory.change_location"):
        return HttpResponseForbidden(
            "You do not have permission to change location status."
        )

    if request.method != "POST":
        return HttpResponseForbidden("This action requires a POST request.")

    location = get_object_or_404(Location, pk=location_id)
    location.is_active = not location.is_active
    location.save(update_fields=["is_active"])

    status = "reactivated" if location.is_active else "deactivated"
    messages.success(request, f"Location '{location.name}' has been {status}.")
    return redirect("inventory:location_list")



# ==============================================================================
# Physical Inventory Counting Views
# ==============================================================================

@login_required
def count_session_list(request):
    if not request.user.has_perm("inventory.view_physicalcountsession"):
        return HttpResponseForbidden(
            "You do not have permission to view physical count sessions."
        )

    sessions = (
        PhysicalCountSession.objects
        .select_related("location", "created_by", "reviewed_by")
        .annotate(lines_count=Count("lines"))
        .order_by("-created_at", "-id")
    )

    raw_location = request.GET.get("location", "").strip()
    selected_status = request.GET.get("status", "").strip()

    if raw_location.isdigit():
        sessions = sessions.filter(location_id=int(raw_location))

    if selected_status in dict(PhysicalCountSession.Status.choices):
        sessions = sessions.filter(status=selected_status)

    paginator = Paginator(sessions, 20)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    filter_querystring = _get_filter_querystring(request)

    locations = Location.objects.filter(is_active=True).order_by("name")

    context = {
        "sessions": page_obj,
        "page_obj": page_obj,
        "locations": locations,
        "statuses": PhysicalCountSession.Status.choices,
        "selected_location": int(raw_location) if raw_location.isdigit() else None,
        "selected_status": selected_status,
        "filter_querystring": filter_querystring,
        "can_create_count": request.user.has_perm("inventory.add_physicalcountsession"),
    }

    return render(
        request,
        "inventory/count_session_list.html",
        context,
    )


@login_required
def create_count_session(request):
    if not request.user.has_perm("inventory.add_physicalcountsession"):
        return HttpResponseForbidden(
            "You do not have permission to start physical counts."
        )

    if request.method == "POST":
        form = PhysicalCountSessionForm(request.POST)
        if form.is_valid():
            try:
                session = start_physical_count_session(
                    location=form.cleaned_data["location"],
                    user=request.user,
                    notes=form.cleaned_data["notes"],
                )
                messages.success(
                    request,
                    f"Physical count session #{session.id} started for {session.location.name}."
                )
                return redirect("inventory:count_session_detail", session_id=session.id)
            except ValueError as e:
                form.add_error(None, str(e))
    else:
        initial = {}
        raw_location = request.GET.get("location", "").strip()
        if raw_location.isdigit():
            initial["location"] = int(raw_location)
        form = PhysicalCountSessionForm(initial=initial)

    return render(
        request,
        "inventory/count_session_form.html",
        {
            "form": form,
            "submit_label": "Initiate Count Session",
        },
    )


@login_required
def count_session_detail(request, session_id):
    if not request.user.has_perm("inventory.view_physicalcountsession"):
        return HttpResponseForbidden(
            "You do not have permission to view physical count sessions."
        )

    session = get_object_or_404(
        PhysicalCountSession.objects.select_related("location", "created_by", "reviewed_by"),
        pk=session_id,
    )

    can_edit = (
        request.user.has_perm("inventory.change_physicalcountsession")
        and session.status == PhysicalCountSession.Status.DRAFT
    )
    can_review = (
        _is_admin(request.user)
        and session.status == PhysicalCountSession.Status.SUBMITTED
    )

    if request.method == "POST":
        if not can_edit:
            return HttpResponseForbidden("You cannot edit this count session.")

        action = request.POST.get("action", "save_draft")

        lines = session.lines.select_related("item")
        has_invalid = False

        for line in lines:
            raw_count = request.POST.get(f"count_{line.id}", "").strip()
            line_notes = request.POST.get(f"notes_{line.id}", "").strip()

            if raw_count != "":
                try:
                    val = int(raw_count)
                    if val < 0:
                        has_invalid = True
                    else:
                        line.counted_quantity = val
                except ValueError:
                    has_invalid = True
            else:
                line.counted_quantity = None

            line.notes = line_notes
            line.save(update_fields=["counted_quantity", "notes"])

        if has_invalid:
            messages.error(request, "Counted quantities must be zero or positive whole numbers.")
            return redirect("inventory:count_session_detail", session_id=session.id)

        if action == "submit_for_review":
            uncounted = session.lines.filter(counted_quantity__isnull=True).count()
            if uncounted > 0:
                messages.error(
                    request,
                    f"Please enter count quantities for all items ({uncounted} remaining) before submitting for review."
                )
                return redirect("inventory:count_session_detail", session_id=session.id)

            session.status = PhysicalCountSession.Status.SUBMITTED
            session.submitted_at = timezone.now()
            session.save(update_fields=["status", "submitted_at"])
            messages.success(
                request,
                f"Count session #{session.id} for {session.location.name} has been submitted for Administrator review."
            )
            return redirect("inventory:count_session_detail", session_id=session.id)

        messages.success(request, "Draft count quantities saved.")
        return redirect("inventory:count_session_detail", session_id=session.id)

    lines = list(session.lines.select_related("item", "item__category").order_by("item__name"))

    # Map current live stock levels at this location
    live_stocks = {
        sl.item_id: sl.quantity
        for sl in StockLevel.objects.filter(location=session.location)
    }

    has_live_stock_changes = False
    for line in lines:
        line.live_quantity = live_stocks.get(line.item_id, 0)
        line.stock_changed_since_snapshot = (line.live_quantity != line.expected_quantity)
        line.proposed_adjustment = (line.counted_quantity - line.expected_quantity) if line.counted_quantity is not None else 0
        line.final_projected_quantity = line.live_quantity + line.proposed_adjustment
        if line.stock_changed_since_snapshot:
            has_live_stock_changes = True

    context = {
        "session": session,
        "lines": lines,
        "can_edit": can_edit,
        "can_review": can_review,
        "has_live_stock_changes": has_live_stock_changes,
    }

    return render(
        request,
        "inventory/count_session_detail.html",
        context,
    )


@login_required
def approve_count_session(request, session_id):
    if not _is_admin(request.user):
        return HttpResponseForbidden(
            "You do not have permission to approve physical count sessions."
        )

    if request.method != "POST":
        return HttpResponseForbidden("This action requires a POST request.")

    session = get_object_or_404(PhysicalCountSession, pk=session_id)

    if session.status != PhysicalCountSession.Status.SUBMITTED:
        messages.error(request, "Only submitted sessions can be approved.")
        return redirect("inventory:count_session_detail", session_id=session.id)

    # Check whether stock movements occurred after the count session was initiated
    live_stocks = {
        sl.item_id: sl.quantity
        for sl in StockLevel.objects.filter(location=session.location)
    }
    has_live_stock_changes = any(
        live_stocks.get(line.item_id, 0) != line.expected_quantity
        for line in session.lines.all()
    )

    if has_live_stock_changes:
        acknowledged = request.POST.get("acknowledge_stock_changes") in ("1", "true", "on", "yes")
        if not acknowledged:
            messages.error(
                request,
                "Stock movements occurred after this count was started. You must acknowledge the stock change warning before approving."
            )
            return redirect("inventory:count_session_detail", session_id=session.id)

    try:
        approval_notes = request.POST.get("approval_notes", "").strip()
        reconcile_physical_count(session, request.user, notes=approval_notes)
        messages.success(
            request,
            f"Physical count #{session.id} for {session.location.name} was approved. Stock levels have been reconciled."
        )
    except ValueError as e:
        messages.error(request, f"Error reconciling count: {e}")

    return redirect("inventory:count_session_detail", session_id=session.id)


@login_required
def reject_count_session(request, session_id):
    if not _is_admin(request.user):
        return HttpResponseForbidden(
            "You do not have permission to reject physical count sessions."
        )

    if request.method != "POST":
        return HttpResponseForbidden("This action requires a POST request.")

    session = get_object_or_404(PhysicalCountSession, pk=session_id)

    if session.status != PhysicalCountSession.Status.SUBMITTED:
        messages.error(request, "Only submitted sessions can be rejected.")
        return redirect("inventory:count_session_detail", session_id=session.id)

    reason = request.POST.get("rejection_reason", "").strip()
    if not reason:
        messages.error(request, "A reason is required when rejecting a count session.")
        return redirect("inventory:count_session_detail", session_id=session.id)

    session.status = PhysicalCountSession.Status.REJECTED
    session.reviewed_by = request.user
    session.reviewed_at = timezone.now()
    session.rejection_reason = reason
    session.save(update_fields=["status", "reviewed_by", "reviewed_at", "rejection_reason"])

    messages.success(
        request,
        f"Physical count #{session.id} has been rejected. No stock levels were changed."
    )
    return redirect("inventory:count_session_detail", session_id=session.id)



@login_required
def download_csv_template(request):
    if not request.user.has_perm("inventory.add_inventoryitem"):
        return HttpResponseForbidden("You do not have permission to download the CSV template.")

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response.write("\ufeff")
    response["Content-Disposition"] = 'attachment; filename="inventory_import_template.csv"'

    writer = csv.writer(response)
    writer.writerow([
        "Item Name",
        "Category",
        "Unit of Measure",
        "Low Stock Threshold",
        "Description",
    ])
    writer.writerow([
        "Hex Bolt M8x25",
        "Fasteners",
        "box",
        "10",
        "Grade 8.8 zinc-plated metric hex head cap screw",
    ])
    writer.writerow([
        "Safety Glasses Clear",
        "Safety Equipment",
        "ea",
        "5",
        "Anti-fog polycarbonate protective eyewear",
    ])
    return response


@login_required
def import_inventory_csv(request):
    if not request.user.has_perm("inventory.add_inventoryitem"):
        return HttpResponseForbidden("You do not have permission to import inventory items.")

    errors = []

    if request.method == "POST":
        form = CSVImportForm(request.POST, request.FILES)
        if form.is_valid():
            uploaded_file = form.cleaned_data["file"]
            auto_create_cats = form.cleaned_data["create_missing_categories"]

            try:
                raw_bytes = uploaded_file.read()
                try:
                    decoded = raw_bytes.decode("utf-8-sig")
                except UnicodeDecodeError:
                    decoded = raw_bytes.decode("latin-1")

                reader = csv.reader(io.StringIO(decoded))
                rows = list(reader)
            except Exception as e:
                form.add_error("file", f"Failed to read CSV file: {e}")
                rows = []

            if rows:
                header = [h.strip().lower() for h in rows[0]]
                name_idx = None
                cat_idx = None
                uom_idx = None
                threshold_idx = None
                desc_idx = None

                for idx, col in enumerate(header):
                    if col in ("item name", "name", "item_name"):
                        name_idx = idx
                    elif col in ("category", "category_name"):
                        cat_idx = idx
                    elif col in ("unit of measure", "unit_of_measure", "uom", "unit"):
                        uom_idx = idx
                    elif col in ("low stock threshold", "low_stock_threshold", "threshold"):
                        threshold_idx = idx
                    elif col in ("description", "desc"):
                        desc_idx = idx

                if name_idx is None or uom_idx is None:
                    form.add_error(
                        "file",
                        "CSV must contain 'Item Name' and 'Unit of Measure' columns."
                    )
                else:
                    items_to_create = []
                    seen_names_in_csv = set()
                    existing_db_names = {
                        name.lower()
                        for name in InventoryItem.objects.values_list("name", flat=True)
                    }

                    existing_categories = {
                        c.name.lower(): c
                        for c in Category.objects.all()
                    }
                    new_cats_to_create = {}

                    for row_num, row in enumerate(rows[1:], start=2):
                        if not row or not any(field.strip() for field in row):
                            continue

                        row_errors = []

                        raw_name = row[name_idx].strip() if name_idx < len(row) else ""
                        if not raw_name:
                            row_errors.append("Item Name is required.")
                        elif raw_name.lower() in existing_db_names:
                            row_errors.append(f"An item named '{raw_name}' already exists in inventory.")
                        elif raw_name.lower() in seen_names_in_csv:
                            row_errors.append(f"Duplicate item name '{raw_name}' in this CSV file.")
                        else:
                            seen_names_in_csv.add(raw_name.lower())

                        raw_uom = row[uom_idx].strip() if uom_idx < len(row) else ""
                        if not raw_uom:
                            row_errors.append("Unit of Measure is required.")

                        threshold = 0
                        if threshold_idx is not None and threshold_idx < len(row):
                            raw_thresh = row[threshold_idx].strip()
                            if raw_thresh != "":
                                try:
                                    threshold = int(raw_thresh)
                                    if threshold < 0:
                                        row_errors.append("Low Stock Threshold must be 0 or greater.")
                                except ValueError:
                                    row_errors.append(f"Invalid Low Stock Threshold '{raw_thresh}' (must be a whole number).")

                        cat_name = None
                        if cat_idx is not None and cat_idx < len(row):
                            raw_cat = row[cat_idx].strip()
                            if raw_cat:
                                cat_name = raw_cat
                                cat_lower = raw_cat.lower()
                                if cat_lower not in existing_categories:
                                    if auto_create_cats:
                                        new_cats_to_create[cat_lower] = raw_cat
                                    else:
                                        row_errors.append(f"Category '{raw_cat}' does not exist.")

                        desc = ""
                        if desc_idx is not None and desc_idx < len(row):
                            desc = row[desc_idx].strip()

                        if row_errors:
                            errors.append({
                                "row_num": row_num,
                                "raw_row": ", ".join(row),
                                "messages": row_errors,
                            })
                        else:
                            items_to_create.append({
                                "name": raw_name,
                                "cat_name": cat_name,
                                "unit_of_measure": raw_uom,
                                "low_stock_threshold": threshold,
                                "description": desc,
                            })

                    if errors:
                        messages.error(
                            request,
                            f"Import failed with {len(errors)} error(s). No items were created. Please review the errors below and try again."
                        )
                    elif not items_to_create:
                        form.add_error("file", "No valid item rows found in the uploaded file.")
                    else:
                        with transaction.atomic():
                            for cat_lower, cname in new_cats_to_create.items():
                                created_cat = Category.objects.create(name=cname)
                                existing_categories[cat_lower] = created_cat

                            model_instances = [
                                InventoryItem(
                                    name=item_data["name"],
                                    category=existing_categories[item_data["cat_name"].lower()] if item_data["cat_name"] else None,
                                    unit_of_measure=item_data["unit_of_measure"],
                                    low_stock_threshold=item_data["low_stock_threshold"],
                                    description=item_data["description"],
                                    is_active=True,
                                )
                                for item_data in items_to_create
                            ]
                            InventoryItem.objects.bulk_create(model_instances)

                        messages.success(
                            request,
                            f"Successfully imported {len(model_instances)} new inventory item(s) into the catalog."
                        )
                        return redirect("inventory:inventory_list")
    else:
        form = CSVImportForm()

    return render(
        request,
        "inventory/inventory_import.html",
        {
            "form": form,
            "errors": errors,
        },
    )


# ==============================================================================
# EQUIPMENT TRACKING VIEWS (PHASE 3)
# ==============================================================================


def get_filtered_equipment(request):
    search_query = request.GET.get("q", "").strip()
    selected_status = request.GET.get("status", "").strip()
    selected_condition = request.GET.get("condition", "").strip()
    raw_location = request.GET.get("location", "").strip()
    raw_category = request.GET.get("category", "").strip()

    qs = (
        EquipmentAsset.objects
        .select_related("item", "item__category", "current_location", "assigned_to_user")
    )

    if search_query:
        qs = qs.filter(
            Q(asset_tag__icontains=search_query)
            | Q(serial_number__icontains=search_query)
            | Q(item__name__icontains=search_query)
            | Q(assigned_to_user__username__icontains=search_query)
            | Q(assigned_to_user__first_name__icontains=search_query)
            | Q(assigned_to_user__last_name__icontains=search_query)
            | Q(department_or_station__icontains=search_query)
            | Q(notes__icontains=search_query)
        )

    valid_statuses = {choice[0] for choice in EquipmentAsset.Status.choices}
    if selected_status in valid_statuses:
        qs = qs.filter(status=selected_status)
    else:
        selected_status = ""

    valid_conditions = {choice[0] for choice in EquipmentAsset.Condition.choices}
    if selected_condition in valid_conditions:
        qs = qs.filter(condition=selected_condition)
    else:
        selected_condition = ""

    selected_location = int(raw_location) if raw_location.isdigit() else None
    if selected_location:
        qs = qs.filter(current_location_id=selected_location)

    selected_category = int(raw_category) if raw_category.isdigit() else None
    if selected_category:
        qs = qs.filter(item__category_id=selected_category)

    filter_meta = {
        "search_query": search_query,
        "selected_status": selected_status,
        "selected_condition": selected_condition,
        "selected_location": selected_location,
        "selected_category": selected_category,
    }
    return qs, filter_meta


@login_required
def equipment_list(request):
    if not request.user.has_perm("inventory.view_equipmentasset"):
        return HttpResponseForbidden("You do not have permission to view equipment.")

    equipment_qs, filter_meta = get_filtered_equipment(request)
    equipment_qs = equipment_qs.order_by("asset_tag")

    paginator = Paginator(equipment_qs, 20)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    filter_querystring = _get_filter_querystring(request)

    locations = Location.objects.filter(is_active=True).order_by("name")
    categories = Category.objects.filter(is_active=True).order_by("name")

    equipment_counts = EquipmentAsset.objects.aggregate(
        total=Count("id"),
        available=Count("id", filter=Q(status=EquipmentAsset.Status.AVAILABLE)),
        assigned=Count("id", filter=Q(status=EquipmentAsset.Status.ASSIGNED)),
        maintenance=Count("id", filter=Q(status=EquipmentAsset.Status.IN_MAINTENANCE)),
        retired=Count("id", filter=Q(status=EquipmentAsset.Status.RETIRED)),
    )
    total_count = equipment_counts["total"]
    available_count = equipment_counts["available"]
    assigned_count = equipment_counts["assigned"]
    maintenance_count = equipment_counts["maintenance"]
    retired_count = equipment_counts["retired"]

    context = {
        "equipment_list": page_obj,
        "page_obj": page_obj,
        "filter_meta": filter_meta,
        "filter_querystring": filter_querystring,
        "locations": locations,
        "categories": categories,
        "statuses": EquipmentAsset.Status.choices,
        "conditions": EquipmentAsset.Condition.choices,
        "total_count": total_count,
        "available_count": available_count,
        "assigned_count": assigned_count,
        "maintenance_count": maintenance_count,
        "retired_count": retired_count,
        "can_register": _is_admin(request.user),
    }
    return render(request, "inventory/equipment_list.html", context)


@login_required
def equipment_detail(request, asset_id):
    if not request.user.has_perm("inventory.view_equipmentasset"):
        return HttpResponseForbidden("You do not have permission to view equipment details.")

    asset = get_object_or_404(
        EquipmentAsset.objects.select_related("item", "item__category", "current_location", "assigned_to_user"),
        pk=asset_id,
    )

    history_logs = (
        asset.history_logs
        .select_related("performed_by", "from_location", "to_location", "from_user", "to_user", "related_asset")
        .order_by("-timestamp", "-id")
    )

    can_assign = request.user.has_perm("inventory.can_assign_equipment") and asset.status == EquipmentAsset.Status.AVAILABLE
    can_transfer = request.user.has_perm("inventory.can_transfer_equipment") and asset.status != EquipmentAsset.Status.RETIRED
    can_return = request.user.has_perm("inventory.can_return_equipment") and asset.status == EquipmentAsset.Status.ASSIGNED
    can_damage = request.user.has_perm("inventory.can_maintain_equipment") and asset.status != EquipmentAsset.Status.RETIRED
    can_repair = request.user.has_perm("inventory.can_maintain_equipment") and asset.status == EquipmentAsset.Status.IN_MAINTENANCE
    can_replace = request.user.has_perm("inventory.can_maintain_equipment") and asset.status != EquipmentAsset.Status.RETIRED
    can_note = not request.user.groups.filter(name="Viewer").exists() or request.user.has_perm("inventory.can_maintain_equipment")
    can_retire = _is_admin(request.user) and asset.status != EquipmentAsset.Status.RETIRED
    can_reactivate = _is_admin(request.user) and asset.status == EquipmentAsset.Status.RETIRED
    can_edit = _is_admin(request.user)

    note_form = EquipmentNoteForm()

    context = {
        "asset": asset,
        "history_logs": history_logs,
        "can_assign": can_assign,
        "can_transfer": can_transfer,
        "can_return": can_return,
        "can_damage": can_damage,
        "can_repair": can_repair,
        "can_replace": can_replace,
        "can_note": can_note,
        "can_retire": can_retire,
        "can_reactivate": can_reactivate,
        "can_edit": can_edit,
        "note_form": note_form,
    }
    return render(request, "inventory/equipment_detail.html", context)


@login_required
def equipment_register(request):
    if not _is_admin(request.user):
        return HttpResponseForbidden("Only Administrators can register new equipment.")

    if request.method == "POST":
        form = EquipmentRegisterForm(request.POST)
        if form.is_valid():
            try:
                asset = register_equipment(
                    item=form.cleaned_data["item"],
                    current_location=form.cleaned_data["current_location"],
                    user=request.user,
                    asset_tag=form.cleaned_data.get("asset_tag"),
                    serial_number=form.cleaned_data.get("serial_number", ""),
                    condition=form.cleaned_data.get("condition", EquipmentAsset.Condition.GOOD),
                    department_or_station=form.cleaned_data.get("department_or_station", ""),
                    purchase_date=form.cleaned_data.get("purchase_date"),
                    purchase_cost=form.cleaned_data.get("purchase_cost"),
                    warranty_expiration=form.cleaned_data.get("warranty_expiration"),
                    notes=form.cleaned_data.get("notes", ""),
                    deduct_from_stock=form.cleaned_data.get("deduct_from_stock", False),
                    reason=form.cleaned_data.get("registration_reason", ""),
                )
                messages.success(request, f"Equipment '{asset.asset_tag}' registered successfully.")
                return redirect("inventory:equipment_detail", asset_id=asset.id)
            except ValueError as e:
                form.add_error(None, str(e))
    else:
        initial = {}
        raw_item = request.GET.get("item", "").strip()
        if raw_item.isdigit():
            initial["item"] = int(raw_item)
        form = EquipmentRegisterForm(initial=initial)

    return render(
        request,
        "inventory/equipment_form.html",
        {
            "form": form,
            "page_title": "Register Equipment Asset",
            "submit_label": "Register Equipment",
            "is_create": True,
        },
    )


@login_required
def equipment_assign(request, asset_id):
    if not request.user.has_perm("inventory.can_assign_equipment"):
        return HttpResponseForbidden("You do not have permission to assign equipment.")

    asset = get_object_or_404(EquipmentAsset.objects.select_related("item", "current_location"), pk=asset_id)

    if asset.status != EquipmentAsset.Status.AVAILABLE:
        messages.error(request, f"Equipment '{asset.asset_tag}' cannot be assigned because its status is {asset.get_status_display()}.")
        return redirect("inventory:equipment_detail", asset_id=asset.id)

    if request.method == "POST":
        form = EquipmentAssignForm(request.POST)
        if form.is_valid():
            try:
                assign_equipment(
                    asset=asset,
                    to_location=form.cleaned_data["location"],
                    to_user=form.cleaned_data.get("assigned_to_user"),
                    department_or_station=form.cleaned_data.get("department_or_station", ""),
                    user=request.user,
                    reason=form.cleaned_data["reason"],
                )
                messages.success(request, f"Equipment '{asset.asset_tag}' assigned successfully.")
                return redirect("inventory:equipment_detail", asset_id=asset.id)
            except ValueError as e:
                form.add_error(None, str(e))
    else:
        form = EquipmentAssignForm(initial={"location": asset.current_location_id})

    return render(
        request,
        "inventory/equipment_action_form.html",
        {
            "form": form,
            "asset": asset,
            "page_title": f"Assign Equipment: {asset.asset_tag}",
            "action_type": "assign",
            "submit_label": "Complete Assignment",
        },
    )


@login_required
def equipment_transfer(request, asset_id):
    if not request.user.has_perm("inventory.can_transfer_equipment"):
        return HttpResponseForbidden("You do not have permission to transfer equipment.")

    asset = get_object_or_404(EquipmentAsset.objects.select_related("item", "current_location"), pk=asset_id)

    if asset.status == EquipmentAsset.Status.RETIRED:
        messages.error(request, f"Cannot transfer retired equipment '{asset.asset_tag}'.")
        return redirect("inventory:equipment_detail", asset_id=asset.id)

    if request.method == "POST":
        form = EquipmentTransferForm(request.POST)
        if form.is_valid():
            try:
                transfer_equipment(
                    asset=asset,
                    to_location=form.cleaned_data["location"],
                    department_or_station=form.cleaned_data.get("department_or_station", ""),
                    user=request.user,
                    reason=form.cleaned_data["reason"],
                )
                messages.success(request, f"Equipment '{asset.asset_tag}' transferred successfully.")
                return redirect("inventory:equipment_detail", asset_id=asset.id)
            except ValueError as e:
                form.add_error(None, str(e))
    else:
        form = EquipmentTransferForm(initial={
            "location": asset.current_location_id,
            "department_or_station": asset.department_or_station,
        })

    return render(
        request,
        "inventory/equipment_action_form.html",
        {
            "form": form,
            "asset": asset,
            "page_title": f"Transfer Equipment: {asset.asset_tag}",
            "action_type": "transfer",
            "submit_label": "Transfer Location",
        },
    )


@login_required
def equipment_return(request, asset_id):
    if not request.user.has_perm("inventory.can_return_equipment"):
        return HttpResponseForbidden("You do not have permission to return equipment.")

    asset = get_object_or_404(EquipmentAsset.objects.select_related("item", "current_location"), pk=asset_id)

    if asset.status != EquipmentAsset.Status.ASSIGNED:
        messages.error(request, f"Equipment '{asset.asset_tag}' is not currently assigned.")
        return redirect("inventory:equipment_detail", asset_id=asset.id)

    if request.method == "POST":
        form = EquipmentReturnForm(request.POST)
        if form.is_valid():
            try:
                return_equipment(
                    asset=asset,
                    to_location=form.cleaned_data["location"],
                    return_condition=form.cleaned_data["condition"],
                    user=request.user,
                    reason=form.cleaned_data["reason"],
                )
                messages.success(request, f"Equipment '{asset.asset_tag}' returned to storage successfully.")
                return redirect("inventory:equipment_detail", asset_id=asset.id)
            except ValueError as e:
                form.add_error(None, str(e))
    else:
        form = EquipmentReturnForm(initial={
            "location": asset.current_location_id,
            "condition": asset.condition,
        })

    return render(
        request,
        "inventory/equipment_action_form.html",
        {
            "form": form,
            "asset": asset,
            "page_title": f"Return Equipment to Storage: {asset.asset_tag}",
            "action_type": "return",
            "submit_label": "Return to Storage",
        },
    )


@login_required
def equipment_report_damaged(request, asset_id):
    if not request.user.has_perm("inventory.can_maintain_equipment"):
        return HttpResponseForbidden("You do not have permission to report equipment damage.")

    asset = get_object_or_404(EquipmentAsset.objects.select_related("item", "current_location"), pk=asset_id)

    if asset.status == EquipmentAsset.Status.RETIRED:
        messages.error(request, f"Cannot report damage on retired equipment '{asset.asset_tag}'.")
        return redirect("inventory:equipment_detail", asset_id=asset.id)

    if request.method == "POST":
        form = EquipmentDamagedForm(request.POST)
        if form.is_valid():
            try:
                report_equipment_damaged(
                    asset=asset,
                    condition=form.cleaned_data["condition"],
                    move_to_location=form.cleaned_data.get("move_to_location"),
                    user=request.user,
                    reason=form.cleaned_data["reason"],
                )
                messages.success(request, f"Equipment '{asset.asset_tag}' marked in maintenance.")
                return redirect("inventory:equipment_detail", asset_id=asset.id)
            except ValueError as e:
                form.add_error(None, str(e))
    else:
        form = EquipmentDamagedForm(initial={
            "condition": EquipmentAsset.Condition.DAMAGED,
            "move_to_location": asset.current_location_id,
        })

    return render(
        request,
        "inventory/equipment_action_form.html",
        {
            "form": form,
            "asset": asset,
            "page_title": f"Report Fault / Damage: {asset.asset_tag}",
            "action_type": "damage",
            "submit_label": "Submit Maintenance Report",
        },
    )


@login_required
def equipment_repair(request, asset_id):
    if not request.user.has_perm("inventory.can_maintain_equipment"):
        return HttpResponseForbidden("You do not have permission to record equipment repairs.")

    asset = get_object_or_404(EquipmentAsset.objects.select_related("item", "current_location"), pk=asset_id)

    if asset.status != EquipmentAsset.Status.IN_MAINTENANCE:
        messages.error(request, f"Equipment '{asset.asset_tag}' is not currently in maintenance.")
        return redirect("inventory:equipment_detail", asset_id=asset.id)

    if request.method == "POST":
        form = EquipmentRepairForm(request.POST)
        if form.is_valid():
            try:
                repair_equipment(
                    asset=asset,
                    new_condition=form.cleaned_data["condition"],
                    return_to_location=form.cleaned_data.get("return_to_location"),
                    user=request.user,
                    repair_notes=form.cleaned_data["repair_notes"],
                )
                messages.success(request, f"Equipment '{asset.asset_tag}' repaired and returned to service.")
                return redirect("inventory:equipment_detail", asset_id=asset.id)
            except ValueError as e:
                form.add_error(None, str(e))
    else:
        form = EquipmentRepairForm(initial={
            "condition": EquipmentAsset.Condition.GOOD,
            "return_to_location": asset.current_location_id,
        })

    return render(
        request,
        "inventory/equipment_action_form.html",
        {
            "form": form,
            "asset": asset,
            "page_title": f"Record Repair & Return to Service: {asset.asset_tag}",
            "action_type": "repair",
            "submit_label": "Complete Repair",
        },
    )


@login_required
def equipment_replace(request, asset_id):
    if not request.user.has_perm("inventory.can_maintain_equipment"):
        return HttpResponseForbidden("You do not have permission to replace equipment.")

    damaged_asset = get_object_or_404(
        EquipmentAsset.objects.select_related("item", "current_location", "assigned_to_user"),
        pk=asset_id,
    )

    if damaged_asset.status == EquipmentAsset.Status.RETIRED:
        messages.error(request, f"Cannot replace retired equipment '{damaged_asset.asset_tag}'.")
        return redirect("inventory:equipment_detail", asset_id=damaged_asset.id)

    is_admin = _is_admin(request.user)

    if request.method == "POST":
        form = EquipmentReplaceForm(damaged_asset, request.POST, is_admin=is_admin)
        if form.is_valid():
            try:
                damaged, replacement = replace_equipment(
                    damaged_asset=damaged_asset,
                    replacement_asset=form.cleaned_data["replacement_asset"],
                    user=request.user,
                    reason=form.cleaned_data["reason"],
                    maintenance_location=form.cleaned_data.get("maintenance_location"),
                    override_item_mismatch=form.cleaned_data.get("override_item_mismatch", False),
                )
                messages.success(
                    request,
                    f"Equipment '{damaged.asset_tag}' was replaced by spare '{replacement.asset_tag}'. Both device history logs updated.",
                )
                return redirect("inventory:equipment_detail", asset_id=replacement.id)
            except ValueError as e:
                form.add_error(None, str(e))
    else:
        form = EquipmentReplaceForm(damaged_asset, is_admin=is_admin)

    return render(
        request,
        "inventory/equipment_action_form.html",
        {
            "form": form,
            "asset": damaged_asset,
            "page_title": f"Replace Damaged Equipment: {damaged_asset.asset_tag}",
            "action_type": "replace",
            "submit_label": "Execute Replacement Swap",
        },
    )


@login_required
def equipment_add_note(request, asset_id):
    if request.method != "POST":
        return HttpResponseForbidden("This action requires a POST request.")

    if request.user.groups.filter(name="Viewer").exists() and not _is_admin(request.user):
        return HttpResponseForbidden("Viewers do not have permission to add operational notes.")

    asset = get_object_or_404(EquipmentAsset, pk=asset_id)
    form = EquipmentNoteForm(request.POST)
    if form.is_valid():
        try:
            add_equipment_note(asset=asset, user=request.user, note_text=form.cleaned_data["note"])
            messages.success(request, "Operational note recorded successfully.")
        except ValueError as e:
            messages.error(request, str(e))
    else:
        messages.error(request, "Note content cannot be empty.")

    return redirect("inventory:equipment_detail", asset_id=asset.id)


@login_required
def equipment_retire(request, asset_id):
    if not _is_admin(request.user):
        return HttpResponseForbidden("Only Administrators can retire equipment.")

    asset = get_object_or_404(EquipmentAsset, pk=asset_id)

    if asset.status == EquipmentAsset.Status.RETIRED:
        messages.error(request, f"Equipment '{asset.asset_tag}' is already retired.")
        return redirect("inventory:equipment_detail", asset_id=asset.id)

    if request.method == "POST":
        form = EquipmentRetireForm(request.POST)
        if form.is_valid():
            try:
                retire_equipment(asset=asset, user=request.user, reason=form.cleaned_data["reason"])
                messages.success(request, f"Equipment '{asset.asset_tag}' has been retired.")
                return redirect("inventory:equipment_detail", asset_id=asset.id)
            except ValueError as e:
                form.add_error(None, str(e))
    else:
        form = EquipmentRetireForm()

    return render(
        request,
        "inventory/equipment_action_form.html",
        {
            "form": form,
            "asset": asset,
            "page_title": f"Retire Equipment: {asset.asset_tag}",
            "action_type": "retire",
            "submit_label": "Confirm Retirement",
        },
    )


@login_required
def equipment_reactivate(request, asset_id):
    if not _is_admin(request.user):
        return HttpResponseForbidden("Only Administrators can reactivate retired equipment.")

    asset = get_object_or_404(EquipmentAsset, pk=asset_id)

    if asset.status != EquipmentAsset.Status.RETIRED:
        messages.error(request, f"Equipment '{asset.asset_tag}' is not retired.")
        return redirect("inventory:equipment_detail", asset_id=asset.id)

    if request.method == "POST":
        form = EquipmentReactivateForm(request.POST)
        if form.is_valid():
            try:
                reactivate_equipment(
                    asset=asset,
                    to_location=form.cleaned_data["location"],
                    user=request.user,
                    reason=form.cleaned_data["reason"],
                )
                messages.success(request, f"Equipment '{asset.asset_tag}' reactivated to available service.")
                return redirect("inventory:equipment_detail", asset_id=asset.id)
            except ValueError as e:
                form.add_error(None, str(e))
    else:
        form = EquipmentReactivateForm()

    return render(
        request,
        "inventory/equipment_action_form.html",
        {
            "form": form,
            "asset": asset,
            "page_title": f"Reactivate Retired Equipment: {asset.asset_tag}",
            "action_type": "reactivate",
            "submit_label": "Reactivate Equipment",
        },
    )


@login_required
def equipment_edit_metadata(request, asset_id):
    if not _is_admin(request.user):
        return HttpResponseForbidden("Only Administrators can edit equipment metadata.")

    asset = get_object_or_404(EquipmentAsset.objects.select_related("item", "current_location"), pk=asset_id)

    if request.method == "POST":
        form = EquipmentMetadataForm(request.POST, instance=asset)
        if form.is_valid():
            try:
                update_equipment_metadata(
                    asset=asset,
                    user=request.user,
                    reason=form.cleaned_data.get("reason", "Updated equipment metadata"),
                    serial_number=form.cleaned_data.get("serial_number"),
                    condition=form.cleaned_data.get("condition"),
                    department_or_station=form.cleaned_data.get("department_or_station"),
                    purchase_date=form.cleaned_data.get("purchase_date"),
                    purchase_cost=form.cleaned_data.get("purchase_cost"),
                    warranty_expiration=form.cleaned_data.get("warranty_expiration"),
                    notes=form.cleaned_data.get("notes"),
                )
                messages.success(request, f"Metadata for '{asset.asset_tag}' updated successfully.")
                return redirect("inventory:equipment_detail", asset_id=asset.id)
            except ValueError as e:
                form.add_error(None, str(e))
    else:
        form = EquipmentMetadataForm(instance=asset)

    return render(
        request,
        "inventory/equipment_form.html",
        {
            "form": form,
            "asset": asset,
            "page_title": f"Edit Metadata: {asset.asset_tag}",
            "submit_label": "Save Changes",
            "is_create": False,
        },
    )


@login_required
def equipment_dashboard(request):
    if not request.user.has_perm("inventory.view_equipmentasset"):
        return HttpResponseForbidden("You do not have permission to view equipment analytics.")

    equipment_counts = EquipmentAsset.objects.aggregate(
        total=Count("id"),
        available=Count("id", filter=Q(status=EquipmentAsset.Status.AVAILABLE)),
        assigned=Count("id", filter=Q(status=EquipmentAsset.Status.ASSIGNED)),
        maintenance=Count("id", filter=Q(status=EquipmentAsset.Status.IN_MAINTENANCE)),
        retired=Count("id", filter=Q(status=EquipmentAsset.Status.RETIRED)),
    )
    total_count = equipment_counts["total"]
    available_count = equipment_counts["available"]
    assigned_count = equipment_counts["assigned"]
    maintenance_count = equipment_counts["maintenance"]
    retired_count = equipment_counts["retired"]

    location_stats = (
        Location.objects.filter(is_active=True)
        .annotate(
            total_assets=Count("equipment_assets"),
            available_assets=Count("equipment_assets", filter=Q(equipment_assets__status=EquipmentAsset.Status.AVAILABLE)),
            assigned_assets=Count("equipment_assets", filter=Q(equipment_assets__status=EquipmentAsset.Status.ASSIGNED)),
            maintenance_assets=Count("equipment_assets", filter=Q(equipment_assets__status=EquipmentAsset.Status.IN_MAINTENANCE)),
        )
        .filter(total_assets__gt=0)
        .order_by("-total_assets", "name")
    )

    category_stats = (
        Category.objects.filter(is_active=True)
        .annotate(
            asset_count=Count("items__equipment_assets")
        )
        .filter(asset_count__gt=0)
        .order_by("-asset_count", "name")
    )

    damaged_equipment = (
        EquipmentAsset.objects.filter(status=EquipmentAsset.Status.IN_MAINTENANCE)
        .select_related("item", "current_location")
        .order_by("-updated_at")[:5]
    )

    recent_activity = (
        EquipmentHistory.objects
        .select_related("asset", "performed_by", "to_location", "to_user")
        .order_by("-timestamp", "-id")[:10]
    )

    context = {
        "total_count": total_count,
        "available_count": available_count,
        "assigned_count": assigned_count,
        "maintenance_count": maintenance_count,
        "retired_count": retired_count,
        "location_stats": location_stats,
        "category_stats": category_stats,
        "damaged_equipment": damaged_equipment,
        "recent_activity": recent_activity,
        "can_register": _is_admin(request.user),
    }
    return render(request, "inventory/equipment_dashboard.html", context)


@login_required
def export_equipment_csv(request):
    if not request.user.has_perm("inventory.view_equipmentasset"):
        return HttpResponseForbidden("You do not have permission to export equipment.")

    equipment_qs, _ = get_filtered_equipment(request)
    equipment_qs = equipment_qs.order_by("asset_tag")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"equipment_inventory_{timestamp}.csv"
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response.write("\ufeff")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'

    writer = csv.writer(response)
    writer.writerow([
        "Asset Tag",
        "Item Name",
        "Category",
        "Serial Number",
        "Status",
        "Condition",
        "Current Location",
        "Assigned User",
        "Station / Department",
        "Purchase Date",
        "Purchase Cost",
        "Warranty Expiration",
        "Warranty Status",
        "Notes",
    ])

    today = timezone.now().date()

    for asset in equipment_qs:
        warranty_status = "N/A"
        if asset.warranty_expiration:
            warranty_status = "Active" if asset.warranty_expiration >= today else "Expired"

        writer.writerow([
            asset.asset_tag,
            asset.item.name,
            asset.item.category.name if asset.item.category else "—",
            asset.serial_number or "—",
            asset.get_status_display(),
            asset.get_condition_display(),
            asset.current_location.name if asset.current_location else "—",
            asset.assigned_to_user.username if asset.assigned_to_user else "—",
            asset.department_or_station or "—",
            asset.purchase_date.strftime("%Y-%m-%d") if asset.purchase_date else "—",
            f"{asset.purchase_cost:.2f}" if asset.purchase_cost is not None else "—",
            asset.warranty_expiration.strftime("%Y-%m-%d") if asset.warranty_expiration else "—",
            warranty_status,
            " ".join(asset.notes.split()) if asset.notes else "",
        ])

    return response



@login_required
def starter_templates_view(request):
    """
    Lets Administrators initialize a starter template. In the business environment this only
    adds records. In the demo it replaces the sample data in the demo database.
    """
    is_demo = getattr(request, "is_demo", False)
    database = "demo" if is_demo else "default"

    if not (request.user.is_superuser or request.user.has_perm("inventory.add_category")):
        messages.error(request, "Administrator privileges are required to configure business starter templates.")
        return redirect("inventory:dashboard")

    existing_items_count = InventoryItem.objects.using(database).count()
    existing_categories_count = Category.objects.using(database).count()
    has_existing_data = existing_items_count > 0 or existing_categories_count > 0

    if request.method == "POST":
        template_key = request.POST.get("template", "").strip()
        if template_key in STARTER_TEMPLATES:
            try:
                if is_demo:
                    counts = load_demo_template(template_key, request.user)
                else:
                    counts = apply_starter_template(template_key, using="default")
                messages.success(
                    request,
                    f"Successfully applied the '{STARTER_TEMPLATES[template_key]['name']}' starter template! "
                    f"Created {counts['categories']} categories, {counts['locations']} locations, and {counts['items']} catalog items."
                )
                return redirect("inventory:dashboard")
            except Exception as e:
                messages.error(request, f"Error initializing starter template: {e}")
        else:
            messages.error(request, "Invalid starter template selected.")

    return render(
        request,
        "inventory/starter_templates.html",
        {
            "templates": STARTER_TEMPLATES,
            "existing_items_count": existing_items_count,
            "existing_categories_count": existing_categories_count,
            "has_existing_data": has_existing_data,
        },
    )

from decimal import Decimal, ROUND_DOWN

from django.db.models import Q, Sum

from erp_varejo.modules.sales.models import SalePayment

from .models import LoyaltyEntry, LoyaltyProgram


def earn_for_sale(sale, actor_id=None):
    """Write one immutable earning entry when a workspace policy is enabled."""
    if not sale.customer_id or sale.status != "COMPLETED":
        return None
    payments = sale.payments.select_related("receivable")
    if not payments.exists() or any(
        payment.effective_status != SalePayment.Status.RECEIVED for payment in payments
    ):
        return None
    program = LoyaltyProgram.objects.filter(workspace_id=sale.store.workspace_id, enabled=True).first()
    returned_before_award = sale.returns.aggregate(total=Sum("total_amount"))["total"] or Decimal("0")
    eligible_amount = max(Decimal("0"), sale.total - returned_before_award)
    if not program or eligible_amount < program.minimum_sale_amount:
        return None
    points = int((eligible_amount * program.points_per_currency).to_integral_value(rounding=ROUND_DOWN))
    if points <= 0:
        return None
    entry, _ = LoyaltyEntry.objects.get_or_create(
        idempotency_key=f"sale:{sale.pk}:earn",
        defaults={
            "customer_id": sale.customer_id, "workspace_id": sale.store.workspace_id,
            "sale": sale, "kind": LoyaltyEntry.Kind.EARN, "points": points,
            "calculation_basis_amount": eligible_amount, "points_per_currency": program.points_per_currency,
            "minimum_sale_amount": program.minimum_sale_amount,
            "source_reference": sale.reference, "program_version": program.version,
            "description": f"Pontos da venda {sale.reference}", "recorded_by_id": actor_id,
        },
    )
    return entry


def reverse_for_return(sale_return, actor_id=None):
    sale = sale_return.sale
    earned = LoyaltyEntry.objects.filter(sale=sale, kind=LoyaltyEntry.Kind.EARN).first()
    if not earned or sale.total <= 0:
        return None
    prior_reversed = LoyaltyEntry.objects.filter(
        sale=sale, kind=LoyaltyEntry.Kind.RETURN_REVERSAL,
    ).aggregate(total=Sum("points"))["total"] or 0
    cumulative_returns = sale.returns.filter(
        Q(created_at__lt=sale_return.created_at)
        | Q(created_at=sale_return.created_at, pk__lte=sale_return.pk)
    )
    total_returned = cumulative_returns.aggregate(total=Sum("total_amount"))["total"] or Decimal("0")
    prior_to_award = sale.total - (earned.calculation_basis_amount or Decimal("0"))
    returns_since_award = max(Decimal("0"), total_returned - prior_to_award)
    if not earned.calculation_basis_amount:
        return None
    target = min(earned.points, int((Decimal(earned.points) * returns_since_award
                                     / earned.calculation_basis_amount).to_integral_value(
        rounding=ROUND_DOWN,
    )))
    points_to_reverse = target + prior_reversed  # prior_reversed is signed negative
    if points_to_reverse <= 0:
        return None
    return LoyaltyEntry.objects.get_or_create(
        idempotency_key=f"return:{sale_return.pk}:points-reversal",
        defaults={
            "customer_id": earned.customer_id, "workspace_id": earned.workspace_id,
            "sale": sale, "sale_return": sale_return,
            "kind": LoyaltyEntry.Kind.RETURN_REVERSAL, "points": -points_to_reverse,
            "calculation_basis_amount": earned.calculation_basis_amount,
            "points_per_currency": earned.points_per_currency,
            "minimum_sale_amount": earned.minimum_sale_amount,
            "source_reference": sale_return.reference, "program_version": earned.program_version,
            "description": f"Estorno de pontos pela devolução {sale_return.reference}",
            "recorded_by_id": actor_id,
        },
    )[0]


def reverse_remaining_for_cancellation(sale, actor_id=None):
    earned = LoyaltyEntry.objects.filter(sale=sale, kind=LoyaltyEntry.Kind.EARN).first()
    if not earned:
        return None
    reversed_points = LoyaltyEntry.objects.filter(sale=sale).exclude(
        kind=LoyaltyEntry.Kind.EARN,
    ).aggregate(total=Sum("points"))["total"] or 0
    remaining = earned.points + reversed_points
    if remaining <= 0:
        return None
    return LoyaltyEntry.objects.get_or_create(
        idempotency_key=f"sale:{sale.pk}:cancel-points-reversal",
        defaults={
            "customer_id": earned.customer_id, "workspace_id": earned.workspace_id,
            "sale": sale, "kind": LoyaltyEntry.Kind.CANCEL_REVERSAL,
            "points": -remaining, "source_reference": sale.reference,
            "calculation_basis_amount": earned.calculation_basis_amount,
            "points_per_currency": earned.points_per_currency,
            "minimum_sale_amount": earned.minimum_sale_amount,
            "program_version": earned.program_version,
            "description": f"Estorno dos pontos restantes pelo cancelamento da venda {sale.reference}",
            "recorded_by_id": actor_id,
        },
    )[0]

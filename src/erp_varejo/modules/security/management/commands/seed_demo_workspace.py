from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from erp_varejo.modules.catalog.models import Product, ProductBrand, ProductCategory
from erp_varejo.modules.customers.loyalty import earn_for_sale, reverse_for_return
from erp_varejo.modules.customers.models import Customer, LoyaltyProgram
from erp_varejo.modules.fiscal.application import prepare_nfce
from erp_varejo.modules.fiscal.models import FiscalDocument
from erp_varejo.modules.inventory.models import StockBalance, StockMovement, Store
from erp_varejo.modules.workspaces.models import Workspace
from erp_varejo.modules.purchasing.adapters import DjangoPurchasingAdapter
from erp_varejo.modules.purchasing.application import create_purchase_order, receive_purchase_order
from erp_varejo.modules.purchasing.models import PurchaseOrder
from erp_varejo.modules.sales.adapters import DjangoSalesAdapter
from erp_varejo.modules.sales.application import checkout, return_sale
from erp_varejo.modules.sales.models import Sale, SaleReturn
from erp_varejo.modules.security.models import UserStoreAccess
from erp_varejo.modules.suppliers.models import Supplier


class Command(BaseCommand):
    help = "Cria o workspace DEMO e concede acesso isolado ao usuário informado."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True, help="Usuário que fará QA no workspace DEMO.")

    @transaction.atomic
    def handle(self, *args, **options):
        username = options["username"]
        User = get_user_model()
        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist as exc:
            raise CommandError(f"Usuário '{username}' não existe. Crie-o antes de preparar o demo.") from exc

        group = Group.objects.filter(name="DEMO_QA").first()
        if not group or not group.permissions.exists():
            raise CommandError("Execute 'manage.py seed_rbac' antes de preparar o workspace de demonstração.")

        workspace, _ = Workspace.objects.get_or_create(
            code="demo",
            defaults={"name": "Workspace de Demonstração", "active": True, "is_demo": True},
        )
        if not workspace.is_demo:
            raise CommandError("O workspace demo existe, mas não está marcado como demonstração.")
        workspace.name = "Workspace de Demonstração"
        workspace.active = True
        workspace.save(update_fields=("name", "active"))
        store, _ = Store.objects.get_or_create(
            code="DEMO",
            defaults={"name": "Loja de Demonstração", "active": True,
                      "is_demo": True, "workspace": workspace},
        )
        if not store.is_demo or store.workspace_id != workspace.pk:
            raise CommandError("A loja de código DEMO existe, mas não está marcada como demonstração.")
        store.name = "Loja de Demonstração"
        store.active = True
        store.save(update_fields=("name", "active"))

        UserStoreAccess.objects.update_or_create(
            user=user, store=store, defaults={"active": True, "granted_by": None},
        )
        user.groups.add(group)

        grocery, _ = ProductCategory.objects.get_or_create(workspace=workspace, name="Mercearia", parent=None)
        cleaning, _ = ProductCategory.objects.get_or_create(workspace=workspace, name="Limpeza", parent=None)
        coffee_category, _ = ProductCategory.objects.get_or_create(
            workspace=workspace, name="Café", parent=grocery,
        )
        rice_category, _ = ProductCategory.objects.get_or_create(
            workspace=workspace, name="Arroz e grãos", parent=grocery,
        )
        soap_category, _ = ProductCategory.objects.get_or_create(
            workspace=workspace, name="Sabão", parent=cleaning,
        )
        qa_brand, _ = ProductBrand.objects.get_or_create(workspace=workspace, name="Marca QA")
        products = [
            {"sku": "DEMO-CAFE-001", "name": "Café QA 500 g", "cost_price": "14.50", "sale_price": "22.90", "category": coffee_category},
            {"sku": "DEMO-ARROZ-001", "name": "Arroz QA 5 kg", "cost_price": "21.00", "sale_price": "32.50", "category": rice_category},
            {"sku": "DEMO-SABAO-001", "name": "Sabão QA 1 un.", "cost_price": "4.00", "sale_price": "7.90", "category": soap_category},
        ]
        for row in products:
            defaults = {**row, "brand": qa_brand, "unit": "UN", "minimum_stock": 5,
                        "maximum_stock": 100, "active": True}
            product, _ = Product.objects.get_or_create(
                workspace=workspace, sku=row["sku"],
                defaults=defaults,
            )
            if product.category_id is None:
                product.category = row["category"]
                product.brand = qa_brand
                product.save(update_fields=("category", "brand", "updated_at"))
            _, balance_created = StockBalance.objects.get_or_create(
                store=store, product=product, defaults={"quantity": 50},
            )
            if balance_created:
                StockMovement.objects.create(
                    store=store, product=product, kind=StockMovement.Kind.ADJUSTMENT,
                    quantity_delta=50, reference=f"DEMO-OPENING-{product.sku}",
                    reason="Saldo inicial do cenário de demonstração.",
                )

        customer, _ = Customer.objects.get_or_create(
            workspace=workspace,
            email="cliente.qa@example.invalid",
            defaults={"name": "Cliente de Demonstração", "phone": "(00) 00000-0000"},
        )
        if customer.workspace_id != workspace.pk:
            raise CommandError("O e-mail reservado ao cliente demo já está associado a um cadastro real.")
        # An explicit sample rule exists only in the isolated demo workspace.
        LoyaltyProgram.objects.update_or_create(
            workspace=workspace,
            defaults={"enabled": True, "points_per_currency": "1.0000", "minimum_sale_amount": "0.00"},
        )
        supplier, _ = Supplier.objects.get_or_create(
            workspace=workspace, document="DEMO-QA-001",
            defaults={"name": "Fornecedor de Demonstração", "email": "fornecedor.qa@example.invalid"},
        )
        for product in Product.objects.filter(workspace=workspace, sku__in=[row["sku"] for row in products]):
            product.suppliers.add(supplier)

        products_by_sku = {product.sku: product for product in Product.objects.filter(
            sku__in=[row["sku"] for row in products], workspace=workspace,
        )}
        customer_id = customer.pk
        actor_id = None
        today = timezone.localdate()

        # Existing sales are preserved. Missing baseline sales are created
        # through the same application service used by the API.
        partial_ref = "DEMO-PARTIAL-RETURN-001"
        if not Sale.objects.filter(reference=partial_ref).exists():
            checkout(
                port=DjangoSalesAdapter(), reference=partial_ref, store_id=store.pk,
                customer_id=customer_id,
                items=[
                    {"product_id": products_by_sku["DEMO-CAFE-001"].pk, "quantity": "2.000"},
                    {"product_id": products_by_sku["DEMO-SABAO-001"].pk, "quantity": "1.000"},
                ], payments=[{"method": "CASH", "amount": "53.70"}], actor_id=actor_id,
            )
        partial_sale = Sale.objects.get(reference=partial_ref)
        if not SaleReturn.objects.filter(sale=partial_sale).exists():
            coffee_line = partial_sale.items.get(product=products_by_sku["DEMO-CAFE-001"])
            return_sale(
                port=DjangoSalesAdapter(), sale_id=partial_sale.pk,
                reason="Cenário inicial QA: devolução parcial de um item.",
                items=[{"sale_item_id": coffee_line.pk, "quantity": "1.000"}], actor_id=actor_id,
            )

        split_ref = "DEMO-SPLIT-PAYMENT-001"
        if not Sale.objects.filter(reference=split_ref).exists():
            checkout(
                port=DjangoSalesAdapter(), reference=split_ref, store_id=store.pk,
                customer_id=customer_id,
                items=[
                    {"product_id": products_by_sku["DEMO-CAFE-001"].pk, "quantity": "1.000"},
                    {"product_id": products_by_sku["DEMO-SABAO-001"].pk, "quantity": "1.000"},
                ], payments=[
                    {"method": "CASH", "amount": "10.00"},
                    {"method": "PIX", "amount": "20.80"},
                ], actor_id=actor_id,
            )
        split_sale = Sale.objects.get(reference=split_ref)
        if not FiscalDocument.objects.filter(sale=split_sale).exists():
            prepare_nfce(sale_id=split_sale.pk, actor_id=actor_id)

        receivable_ref = "DEMO-ON-ACCOUNT-001"
        if not Sale.objects.filter(reference=receivable_ref).exists():
            checkout(
                port=DjangoSalesAdapter(), reference=receivable_ref, store_id=store.pk,
                customer_id=customer_id,
                items=[{"product_id": products_by_sku["DEMO-ARROZ-001"].pk, "quantity": "1.000"}],
                payments=[{"method": "ON_ACCOUNT", "amount": "32.50",
                           "due_date": today + timedelta(days=30)}], actor_id=actor_id,
            )

        purchasing_adapter = DjangoPurchasingAdapter()
        pending_purchase_ref = "DEMO-PURCHASE-OPEN-001"
        if not PurchaseOrder.objects.filter(reference=pending_purchase_ref).exists():
            create_purchase_order(
                port=purchasing_adapter, reference=pending_purchase_ref,
                supplier_id=supplier.pk, store_id=store.pk, due_date=today + timedelta(days=14),
                items=[{"product_id": products_by_sku["DEMO-ARROZ-001"].pk,
                        "quantity": "10.000", "unit_cost": "21.00"}], actor_id=actor_id,
            )

        received_purchase_ref = "DEMO-PURCHASE-RECEIVED-001"
        received_purchase = PurchaseOrder.objects.filter(reference=received_purchase_ref).first()
        if not received_purchase:
            purchase_id = create_purchase_order(
                port=purchasing_adapter, reference=received_purchase_ref,
                supplier_id=supplier.pk, store_id=store.pk, due_date=today + timedelta(days=30),
                items=[{"product_id": products_by_sku["DEMO-CAFE-001"].pk,
                        "quantity": "20.000", "unit_cost": "14.50"}], actor_id=actor_id,
            )
            receive_purchase_order(port=purchasing_adapter, order_id=purchase_id, actor_id=actor_id)
        elif received_purchase.status == PurchaseOrder.Status.OPEN:
            receive_purchase_order(port=purchasing_adapter, order_id=received_purchase.pk, actor_id=actor_id)

        # Backfill only this seeded demo workspace so QA can inspect existing
        # sample sales as well as new checkouts in the operational interface.
        for sale in Sale.objects.filter(store=store, customer=customer, status=Sale.Status.COMPLETED).select_related("store"):
            earn_for_sale(sale, actor_id=actor_id)
            for returned in sale.returns.order_by("created_at", "pk"):
                reverse_for_return(returned, actor_id=actor_id)

        self.stdout.write(self.style.SUCCESS(
            f"Workspace DEMO pronto para {username}; cenários de venda, devolução, fiscal, compras e fidelidade foram preparados."
        ))

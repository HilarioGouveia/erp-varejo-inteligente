from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError


APP_LABELS = ("auth", "catalog", "customers", "suppliers", "inventory", "sales", "purchasing", "finance", "security", "fiscal", "workspaces")
ROLES = {
    "RETAIL_ADMIN": "Administrador do ERP",
    "STORE_MANAGER": "Gerente de loja",
    "SALES_OPERATOR": "Operador de vendas",
    "INVENTORY_OPERATOR": "Operador de estoque",
    "PURCHASING": "Compras",
    "FINANCE": "Financeiro",
    "AUDITOR": "Auditoria somente leitura",
    "DEMO_QA": "QA no workspace isolado de demonstração",
    "FISCAL_ADMIN": "Responsável por cadastros fiscais e configuração de homologação",
}
ROLE_PERMISSIONS = {
    "STORE_MANAGER": (
        "catalog.view_product", "catalog.add_product", "catalog.change_product",
        "customers.view_customer", "customers.add_customer", "customers.change_customer",
        "inventory.add_store", "inventory.change_store", "inventory.add_stocktransfer",
        "inventory.view_stocktransfer", "inventory.dispatch_stocktransfer", "inventory.receive_stocktransfer",
        "inventory.cancel_stocktransfer",
        "sales.view_salesorder", "sales.add_salesorder", "sales.reserve_salesorder",
        "sales.prepare_salesorder", "sales.fulfill_salesorder", "sales.complete_salesorder",
        "sales.cancel_salesorder", "sales.record_salesorderpayment", "sales.view_cashsession",
        "sales.manage_cashregister",
        "suppliers.view_supplier", "inventory.view_store", "inventory.view_stockbalance",
        "inventory.view_stockmovement", "inventory.adjust_stockbalance", "sales.view_sale",
        "inventory.view_inventorycount", "inventory.add_inventorycount",
        "inventory.complete_inventorycount", "inventory.cancel_inventorycount",
        "sales.checkout_sale", "sales.cancel_sale", "sales.return_sale", "purchasing.view_purchaseorder",
        "purchasing.add_purchaseorder", "purchasing.change_purchaseorder", "purchasing.receive_purchaseorder",
        "finance.view_receivable", "finance.view_payable", "finance.view_financialtransaction",
        "finance.add_receivable", "finance.add_payable",
        "finance.create_financialtransaction", "finance.view_chartofaccount", "finance.manage_chartofaccount",
        "finance.view_costcenter", "finance.manage_costcenter",
        "finance.view_mercadopagoattempt", "finance.reconcile_mercadopagoattempt",
        "finance.cancel_mercadopagoattempt",
        "fiscal.view_fiscaldocument", "fiscal.prepare_fiscaldocument",
    ),
    "SALES_OPERATOR": (
        "catalog.view_product", "customers.view_customer", "customers.add_customer", "customers.change_customer",
        "inventory.view_store", "inventory.view_stockbalance", "sales.view_sale", "sales.view_cashsession", "sales.checkout_sale",
        "sales.return_sale", "sales.open_cashsession", "sales.close_cashsession",
        "sales.view_salesorder", "sales.complete_salesorder",
        "sales.record_salesorderpayment", "fiscal.view_fiscaldocument", "fiscal.prepare_fiscaldocument",
    ),
    "INVENTORY_OPERATOR": (
        "catalog.view_product", "inventory.view_store", "inventory.view_stockbalance",
        "inventory.view_stockmovement", "inventory.adjust_stockbalance", "purchasing.view_purchaseorder",
        "finance.view_chartofaccount", "finance.view_costcenter",
        "inventory.view_inventorycount", "inventory.add_inventorycount",
        "inventory.complete_inventorycount", "inventory.cancel_inventorycount",
        "purchasing.receive_purchaseorder", "inventory.add_stocktransfer", "inventory.view_stocktransfer",
        "inventory.dispatch_stocktransfer", "inventory.receive_stocktransfer", "inventory.cancel_stocktransfer",
        "sales.view_salesorder", "sales.reserve_salesorder", "sales.prepare_salesorder",
        "sales.fulfill_salesorder",
    ),
    "PURCHASING": (
        "catalog.view_product", "suppliers.view_supplier", "suppliers.add_supplier", "suppliers.change_supplier",
        "inventory.view_store", "purchasing.view_purchaseorder", "purchasing.add_purchaseorder",
        "purchasing.change_purchaseorder", "purchasing.receive_purchaseorder",
        "finance.view_chartofaccount", "finance.view_costcenter",
    ),
    "FINANCE": (
        "sales.view_sale", "customers.view_customer", "suppliers.view_supplier", "finance.view_receivable", "finance.add_receivable",
        "finance.settle_receivable",
        "finance.view_payable", "finance.add_payable", "finance.settle_payable", "finance.view_financialtransaction",
        "finance.create_financialtransaction", "sales.confirm_salerefund",
        "finance.view_chartofaccount", "finance.manage_chartofaccount",
        "finance.view_costcenter", "finance.manage_costcenter",
        "finance.create_payment_checkout",
        "finance.view_mercadopagoattempt", "finance.reconcile_mercadopagoattempt",
        "finance.cancel_mercadopagoattempt",
        "sales.view_salerefund", "sales.process_gatewayrefund",
    ),
    "DEMO_QA": (
        "catalog.view_product", "catalog.add_product", "catalog.change_product",
        "customers.view_customer", "customers.add_customer",
        "customers.change_customer", "suppliers.view_supplier", "suppliers.add_supplier",
        "suppliers.change_supplier",
        "inventory.view_store", "inventory.view_stockbalance", "inventory.view_stockmovement",
        "inventory.adjust_stockbalance", "inventory.add_stocktransfer", "inventory.view_stocktransfer",
        "inventory.view_inventorycount", "inventory.add_inventorycount",
        "inventory.complete_inventorycount", "inventory.cancel_inventorycount",
        "inventory.dispatch_stocktransfer", "inventory.receive_stocktransfer", "inventory.cancel_stocktransfer",
        "sales.view_sale", "sales.checkout_sale",
        "sales.cancel_sale", "sales.return_sale", "sales.open_cashsession",
        "sales.close_cashsession", "sales.view_salerefund", "sales.manage_cashregister",
        "sales.view_salesorder", "sales.add_salesorder", "sales.reserve_salesorder",
        "sales.prepare_salesorder", "sales.fulfill_salesorder", "sales.complete_salesorder",
        "sales.cancel_salesorder", "sales.record_salesorderpayment", "sales.view_cashsession",
        "purchasing.view_purchaseorder", "purchasing.add_purchaseorder",
        "purchasing.change_purchaseorder", "purchasing.receive_purchaseorder",
        "finance.view_receivable", "finance.view_payable", "finance.view_financialtransaction",
        "finance.add_receivable", "finance.add_payable",
        "finance.create_financialtransaction", "finance.view_chartofaccount", "finance.manage_chartofaccount",
        "finance.view_costcenter", "finance.manage_costcenter",
        "fiscal.view_fiscaldocument",
        "finance.settle_receivable", "finance.settle_payable", "fiscal.prepare_fiscaldocument",
    ),
    "FISCAL_ADMIN": (
        "fiscal.view_fiscalissuerprofile", "fiscal.add_fiscalissuerprofile", "fiscal.change_fiscalissuerprofile",
        "fiscal.view_fiscalnfceconfig", "fiscal.add_fiscalnfceconfig", "fiscal.change_fiscalnfceconfig",
        "fiscal.view_productfiscaldata", "fiscal.add_productfiscaldata", "fiscal.change_productfiscaldata",
        "fiscal.view_fiscaltaxrule", "fiscal.add_fiscaltaxrule", "fiscal.change_fiscaltaxrule",
        "fiscal.view_fiscalpaymentmapping", "fiscal.add_fiscalpaymentmapping", "fiscal.change_fiscalpaymentmapping",
        "fiscal.view_fiscaldocument", "fiscal.prepare_fiscaldocument",
    ),
}


class Command(BaseCommand):
    help = "Create or refresh the standard ERP RBAC groups and permissions."

    def handle(self, *args, **options):
        all_permissions = list(Permission.objects.filter(content_type__app_label__in=APP_LABELS))
        permissions_by_name = {f"{p.content_type.app_label}.{p.codename}": p for p in all_permissions}
        for role, description in ROLES.items():
            group, created = Group.objects.get_or_create(name=role)
            if role == "RETAIL_ADMIN":
                # User administration is exposed through a restricted UserAdmin;
                # role definitions themselves remain managed by the seed command.
                selected = [p for p in all_permissions
                            if p.content_type.app_label != "auth" or p.content_type.model == "user"]
            elif role == "AUDITOR":
                selected = [p for p in all_permissions if p.codename.startswith("view_")]
            else:
                missing = [name for name in ROLE_PERMISSIONS[role] if name not in permissions_by_name]
                if missing:
                    raise CommandError(f"Permissões ausentes após migrate: {', '.join(missing)}")
                selected = [permissions_by_name[name] for name in ROLE_PERMISSIONS[role]]
            group.permissions.set(selected)
            action = "criado" if created else "atualizado"
            self.stdout.write(f"{role}: grupo {action} ({description})")

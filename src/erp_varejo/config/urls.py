from django.contrib import admin
from django.contrib.auth.decorators import login_required
from django.views.generic import TemplateView
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from erp_varejo.modules.catalog.api import ProductBrandViewSet, ProductCategoryViewSet, ProductViewSet
from erp_varejo.modules.customers.api import CustomerViewSet
from erp_varejo.modules.finance.api import (
    FinancialTransactionViewSet,
    ChartOfAccountViewSet,
    CostCenterViewSet,
    ManagementDREViewSet,
    MercadoPagoAttemptViewSet,
    PayableViewSet,
    ReceivableViewSet,
    mercadopago_webhook,
)
from erp_varejo.modules.fiscal.api import (
    FiscalDocumentViewSet, FiscalIssuerProfileViewSet, FiscalNfceConfigViewSet,
    FiscalPaymentMappingViewSet, FiscalTaxRuleViewSet, ProductFiscalDataViewSet,
)
from erp_varejo.modules.inventory.api import (InventoryAdjustmentViewSet, StockBalanceViewSet,
                                              InventoryCountViewSet, StockMovementViewSet,
                                              StockTransferViewSet, StoreViewSet)
from erp_varejo.modules.purchasing.api import PurchaseOrderViewSet
from erp_varejo.modules.sales.api import CashRegisterViewSet, SaleViewSet, SalesOrderViewSet
from erp_varejo.modules.suppliers.api import SupplierViewSet
from erp_varejo.modules.workspaces.api import WorkspaceOptionViewSet
from erp_varejo.modules.security.views import PointOfSaleView

router = DefaultRouter()
router.register("products", ProductViewSet)
router.register("product-categories", ProductCategoryViewSet)
router.register("product-brands", ProductBrandViewSet)
router.register("customers", CustomerViewSet)
router.register("suppliers", SupplierViewSet)
router.register("stores", StoreViewSet)
router.register("workspaces", WorkspaceOptionViewSet)
router.register("inventory/balances", StockBalanceViewSet, basename="stock-balance")
router.register("inventory/movements", StockMovementViewSet, basename="stock-movement")
router.register("inventory/transfers", StockTransferViewSet, basename="stock-transfer")
router.register("inventory/adjustments", InventoryAdjustmentViewSet, basename="inventory-adjustment")
router.register("inventory/counts", InventoryCountViewSet, basename="inventory-count")
router.register("sales", SaleViewSet, basename="sale")
router.register("cash-registers", CashRegisterViewSet, basename="cash-register")
router.register("orders", SalesOrderViewSet, basename="sales-order")
router.register("purchases", PurchaseOrderViewSet, basename="purchase")
router.register("finance/receivables", ReceivableViewSet, basename="receivable")
router.register("finance/payables", PayableViewSet, basename="payable")
router.register("finance/cash-flow", FinancialTransactionViewSet, basename="financial-transaction")
router.register("finance/accounts", ChartOfAccountViewSet, basename="chart-of-account")
router.register("finance/cost-centers", CostCenterViewSet, basename="cost-center")
router.register("finance/dre", ManagementDREViewSet, basename="management-dre")
router.register("finance/mercadopago-attempts", MercadoPagoAttemptViewSet, basename="mercadopago-attempt")
router.register("fiscal/documents", FiscalDocumentViewSet, basename="fiscal-document")
router.register("fiscal/issuers", FiscalIssuerProfileViewSet, basename="fiscal-issuer")
router.register("fiscal/nfce-configs", FiscalNfceConfigViewSet, basename="fiscal-nfce-config")
router.register("fiscal/product-data", ProductFiscalDataViewSet, basename="fiscal-product-data")
router.register("fiscal/tax-rules", FiscalTaxRuleViewSet, basename="fiscal-tax-rule")
router.register("fiscal/payment-mappings", FiscalPaymentMappingViewSet, basename="fiscal-payment-mapping")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("pdv/", login_required(
        PointOfSaleView.as_view(),
        login_url="/api-auth/login/",
    ), name="point-of-sale"),
    path("operacao/", login_required(
        TemplateView.as_view(template_name="operacao/workspace.html"),
        login_url="/api-auth/login/",
    ), name="operational-workspace"),
    path("qa/", login_required(
        TemplateView.as_view(template_name="qa/console.html"),
        login_url="/api-auth/login/",
    ), name="qa-console"),
    path("api/v1/", include(router.urls)),
    path("webhooks/mercadopago/", mercadopago_webhook, name="mercadopago-webhook"),
]
urlpatterns += [path("api-auth/", include("rest_framework.urls"))]

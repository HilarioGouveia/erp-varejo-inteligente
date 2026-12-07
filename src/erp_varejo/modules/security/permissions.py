from rest_framework.permissions import DjangoModelPermissions


class RBACModelPermissions(DjangoModelPermissions):
    """Django permissions for CRUD, with explicit permissions for business actions."""

    perms_map = {
        "GET": ["%(app_label)s.view_%(model_name)s"],
        "OPTIONS": ["%(app_label)s.view_%(model_name)s"],
        "HEAD": ["%(app_label)s.view_%(model_name)s"],
        "POST": ["%(app_label)s.add_%(model_name)s"],
        "PUT": ["%(app_label)s.change_%(model_name)s"],
        "PATCH": ["%(app_label)s.change_%(model_name)s"],
        "DELETE": ["%(app_label)s.delete_%(model_name)s"],
    }

    action_permissions = {
        "history": {"GET": "sales.view_sale"},
        "segments": {"GET": "sales.view_sale"},
        "loyalty": {"GET": "customers.view_customer"},
        "addresses": {"GET": "customers.view_customer", "POST": "customers.change_customer"},
        "address_detail": {"PATCH": "customers.change_customer", "DELETE": "customers.change_customer"},
        "consents": {"GET": "customers.view_customer", "POST": "customers.change_customer"},
        "privacy_requests": {"GET": "customers.view_customer", "POST": "customers.change_customer"},
        "anonymize": {"POST": "customers.anonymize_customer"},
        "checkout": {"POST": "sales.checkout_sale"},
        "cancel": {"POST": "sales.cancel_sale"},
        "returns": {"GET": "sales.view_sale", "POST": "sales.return_sale"},
        "receive": {"POST": "purchasing.receive_purchaseorder"},
        "mark_paid": {
            "receivable": "finance.settle_receivable",
            "payable": "finance.settle_payable",
        },
        "mercadopago_checkout": {"POST": "finance.create_payment_checkout"},
        "mercadopago_reconcile": {"POST": "finance.reconcile_mercadopagoattempt"},
        "reconcile": {"POST": "finance.reconcile_mercadopagoattempt"},
        "mercadopago_cancel": {"POST": "finance.cancel_mercadopagoattempt"},
        "process_refund": {"POST": "sales.process_gatewayrefund"},
        "reconcile_refund": {"POST": "sales.process_gatewayrefund"},
        "prepare": {"POST": "fiscal.prepare_fiscaldocument"},
        "create": {"inventory-adjustment": "inventory.adjust_stockbalance"},
        "dispatch": {"POST": "inventory.dispatch_stocktransfer"},
        "receive": {"POST": "inventory.receive_stocktransfer"},
    }

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True

        action = getattr(view, "action", None)
        method = request.method.upper()
        required_permission = getattr(view, "get_required_permission", None)
        if required_permission:
            codename = required_permission(request)
            if codename:
                return user.has_perm(codename)
        custom_map = getattr(view, "permission_map", {})
        mapped = custom_map.get(action)
        if isinstance(mapped, dict):
            codename = mapped.get(method)
        else:
            codename = mapped

        if codename is None:
            action_map = self.action_permissions.get(action, {})
            if action == "mark_paid":
                queryset = getattr(view, "queryset", None)
                model_name = queryset.model._meta.model_name if queryset is not None else ""
                codename = action_map.get(model_name)
            else:
                codename = action_map.get(method) if action_map else None

        if codename:
            return user.has_perm(codename)

        queryset = getattr(view, "queryset", None)
        if queryset is None:
            try:
                queryset = view.get_queryset()
            except (AttributeError, AssertionError):
                return True
        model = queryset.model
        required = [perm % {
            "app_label": model._meta.app_label,
            "model_name": model._meta.model_name,
        } for perm in self.perms_map.get(method, [])]
        return user.has_perms(required)

    def has_object_permission(self, request, view, obj):
        # Viewsets enforce object scope in get_queryset/get_object; action
        # permissions are already checked by has_permission above.
        return bool(request.user and request.user.is_authenticated)

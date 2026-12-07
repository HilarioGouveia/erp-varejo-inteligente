from django.core.exceptions import PermissionDenied
from django.views.generic import TemplateView


class PointOfSaleView(TemplateView):
    template_name = "operacao/workspace.html"

    def dispatch(self, request, *args, **kwargs):
        allowed_permissions = (
            "sales.checkout_sale",
            "sales.view_cashsession",
            "sales.open_cashsession",
            "sales.close_cashsession",
            "sales.manage_cashregister",
        )
        if not request.user.is_authenticated or not any(
            request.user.has_perm(permission) for permission in allowed_permissions
        ):
            raise PermissionDenied("Seu perfil não tem acesso à operação do PDV.")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["pdv_standalone"] = True
        return context

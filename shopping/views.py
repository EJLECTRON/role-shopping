from uuid import UUID

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django.views.generic import FormView

from .forms import ItemForm, ListForm, LoginForm, ShareForm, SignupForm
from .models import Item, ShoppingList


class AccountView:
    template_name = "account.html"

    def post(self, request, *args, **kwargs):
        # A local safety net. Multi-worker deployments need shared rate limits.
        key = f"auth:{request.META.get('REMOTE_ADDR')}"
        try:
            attempts = cache.incr(key)
        except ValueError:  # First attempt or expired window.
            cache.add(key, 1, timeout=60)
            attempts = 1
        if attempts > 12:
            return HttpResponse("Too many attempts. Try again in a minute.", status=429)
        return super().post(request, *args, **kwargs)


class SignIn(AccountView, LoginView):
    authentication_form = LoginForm
    redirect_authenticated_user = True


@method_decorator(never_cache, name="dispatch")
class SignUp(AccountView, FormView):
    form_class = SignupForm
    extra_context = {"signup": True}

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        login(self.request, form.save())
        return redirect("home")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def home(request):
    if request.method == "POST":
        form = ListForm(request.POST)
        if form.is_valid():
            shopping_list = form.save(commit=False)
            shopping_list.owner = request.user
            shopping_list.save()
            return redirect("detail", pk=shopping_list.pk)
        messages.error(request, "Enter a list name of up to 80 characters.")
        return redirect("home")

    lists = ShoppingList.accessible(request.user).select_related("owner").annotate(
        remaining=Count("items", filter=Q(items__bought=False))
    ).order_by("name")
    return render(request, "home.html", {"lists": lists})


def wants_json(request):
    return request.headers.get("Accept") == "application/json"


def list_error(request, shopping_list, message):
    if wants_json(request):
        return JsonResponse({"error": message}, status=400)
    messages.error(request, message)
    return redirect("detail", pk=shopping_list.pk)


def change_items(request, shopping_list):
    action = request.POST.get("action")
    if action == "add":
        item = Item(shopping_list=shopping_list)
    elif action in ("buy", "restore", "remove", "edit", "move"):
        try:
            item_id = UUID(request.POST.get("item", ""))
        except ValueError:
            raise Http404
        item = get_object_or_404(shopping_list.items, pk=item_id)
    else:
        return HttpResponseBadRequest()

    if action in ("add", "edit"):
        form = ItemForm(request.POST, instance=item)
        if not form.is_valid():
            return list_error(request, shopping_list, "Enter an item of up to 120 characters.")
        form.save()
        if wants_json(request):
            html = render_to_string("item.html", {"item": item, "list": shopping_list}, request)
            return JsonResponse({"html": html})
    elif action == "move":
        username = request.POST.get("assignee")
        if username is None:
            return HttpResponseBadRequest()
        item.assignee = (
            get_object_or_404(shopping_list.participants(), username=username)
            if username else None
        )
        item.save(update_fields=["assignee"])
        if not wants_json(request):
            return redirect(reverse("detail", args=[shopping_list.pk]) + f"#item-{item.pk}")
    elif action == "remove":
        item.delete()
    else:
        item.bought = action == "buy"
        item.save(update_fields=["bought"])
    if wants_json(request):
        return JsonResponse({})
    return redirect("detail", pk=shopping_list.pk)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def detail(request, pk):
    if request.method == "POST":
        with transaction.atomic():
            shopping_list = get_object_or_404(ShoppingList.accessible(request.user), pk=pk)
            return change_items(request, shopping_list)

    shopping_list = get_object_or_404(ShoppingList.accessible(request.user), pk=pk)
    people = list(shopping_list.participants())
    groups = {None: {"person": None, "items": []}}
    for person in people:
        groups[person.pk] = {"person": person, "items": []}
    items = list(shopping_list.items.all())
    for item in items:
        groups.get(item.assignee_id, groups[None])["items"].append(item)
    return render(request, "detail.html", {
        "list": shopping_list, "is_master": shopping_list.owner_id == request.user.pk,
        "groups": groups.values(), "total": len(items), "bought": sum(item.bought for item in items),
        "members": [person for person in people if person.pk != shopping_list.owner_id],
    })


@login_required
@require_POST
@transaction.atomic
def manage(request, pk):
    action = request.POST.get("action")
    if action in ("share", "revoke"):
        shopping_list = get_object_or_404(ShoppingList, pk=pk, owner=request.user)
    else:
        shopping_list = get_object_or_404(ShoppingList.accessible(request.user), pk=pk)

    if action == "delete":
        shopping_list.delete()
        return redirect("home")
    if action == "rename":
        form = ListForm(request.POST, instance=shopping_list)
        if not form.is_valid():
            return list_error(request, shopping_list, "Enter a list name of up to 80 characters.")
        form.save()
        if wants_json(request):
            return JsonResponse({"name": shopping_list.name})
    elif action == "revoke":
        membership = get_object_or_404(
            shopping_list.memberships, user__username=request.POST.get("username")
        )
        shopping_list.items.filter(assignee=membership.user_id).update(assignee=None)
        membership.delete()
        if wants_json(request):
            return JsonResponse({})
    elif action == "share":
        form = ShareForm(request.POST)
        if not form.is_valid():
            return list_error(request, shopping_list, next(iter(form.errors.values()))[0])
        person = form.cleaned_data["username"]
        if person == request.user:
            return list_error(request, shopping_list, "You are already the list master.")
        shopping_list.memberships.get_or_create(user=person)
        if wants_json(request):
            return JsonResponse({
                "username": person.username,
                "member": render_to_string("member.html", {"member": person, "list": shopping_list}, request),
                "basket": render_to_string("basket.html", {"group": {"person": person, "items": []}}, request),
            })
    else:
        return HttpResponseBadRequest()
    url = reverse("detail", args=[pk])
    return redirect(url + "?sharing=1" if action in ("share", "revoke") else url)

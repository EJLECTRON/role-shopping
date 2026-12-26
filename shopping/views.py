from uuid import UUID

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from django.views.generic import FormView

from .forms import ItemForm, ListForm, LoginForm, ShareForm, SignupForm, SublistForm
from .models import Item, ShoppingList, Sublist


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
        total=Count("items"), bought=Count("items", filter=Q(items__bought=True))
    ).order_by("name")
    return render(request, "home.html", {"lists": lists})


def wants_json(request):
    return request.headers.get("Accept") == "application/json"


def list_error(request, shopping_list, message):
    if wants_json(request):
        return JsonResponse({"error": message}, status=400)
    messages.error(request, message)
    return redirect("detail", pk=shopping_list.pk)


def list_object(objects, value):
    try:
        pk = UUID(value or "")
    except ValueError:
        raise Http404
    return get_object_or_404(objects, pk=pk)


def shopper(shopping_list, username):
    if not username:
        return None
    return get_object_or_404(shopping_list.participants(), username=username)


def empty_basket(person):
    return {"person": person, "items": [], "sublists": [], "count": 0, "bought": 0}


def next_position(items):
    return items.aggregate(last=Max("position", default=-1))["last"] + 1


def append_loose_items(shopping_list, rows, assignee=None):
    start = next_position(shopping_list.items.filter(assignee=assignee, sublist=None))
    rows = list(rows)
    for index, row in enumerate(rows, start):
        row.position = index
        row.assignee = assignee
        row.sublist = None
    Item.objects.bulk_update(rows, ["position", "assignee", "sublist"])


def place_item(item, before):
    # The anchor must be another item in this exact destination.
    siblings = item.shopping_list.items.filter(
        assignee=item.assignee, sublist=item.sublist
    ).exclude(pk=item.pk)
    if not before:
        item.position = next_position(siblings)
        return
    anchor = list_object(siblings, before)
    rows = list(siblings)
    item.position = rows.index(anchor)
    rows.insert(item.position, item)
    changed = []
    for index, row in enumerate(rows):
        if row.position != index:
            row.position = index
            changed.append(row)
    Item.objects.bulk_update(changed, ["position"])


def change_sublist(request, shopping_list):
    data = request.POST
    action = data["action"]
    if data.get("sublist") or data.get("parent"):
        return HttpResponseBadRequest("A sublist cannot contain other sublists.")
    if action == "create-sublist":
        sublist = Sublist(
            shopping_list=shopping_list,
            assignee=shopper(shopping_list, data.get("assignee")),
        )
    else:
        sublist = list_object(shopping_list.sublists, data.get("source"))

    result = {}
    if action in ("create-sublist", "rename-sublist"):
        form = SublistForm(data, instance=sublist)
        if not form.is_valid():
            return list_error(request, shopping_list, "Enter a sublist name of up to 80 characters.")
        form.save()
        result["name"] = sublist.name
        if wants_json(request) and action == "create-sublist":
            result["html"] = render_to_string(
                "sublist.html", {"sublist": sublist, "list": shopping_list, "contents": [], "bought": 0}, request
            )
    elif action == "move-sublist":
        if "assignee" not in data:
            return HttpResponseBadRequest()
        sublist.assignee = shopper(shopping_list, data["assignee"])
        sublist.save(update_fields=["assignee"])
    elif action == "ungroup":
        append_loose_items(shopping_list, shopping_list.items.filter(sublist=sublist), sublist.assignee)
        sublist.delete()
    else:
        return HttpResponseBadRequest()
    return JsonResponse(result) if wants_json(request) else redirect("detail", pk=shopping_list.pk)


def change_items(request, shopping_list):
    action = request.POST.get("action")
    if action == "add":
        item = Item(shopping_list=shopping_list)
        if request.POST.get("sublist"):
            item.sublist = list_object(shopping_list.sublists, request.POST["sublist"])
        item.position = next_position(shopping_list.items.filter(sublist=item.sublist, assignee=None))
    elif action in ("buy", "restore", "remove", "edit", "move"):
        item = list_object(shopping_list.items, request.POST.get("item"))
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
        # Choose exactly one destination. An empty assignee means Unassigned.
        if ("assignee" in request.POST) == ("sublist" in request.POST):
            return HttpResponseBadRequest()
        if "sublist" in request.POST:
            item.sublist = list_object(shopping_list.sublists, request.POST["sublist"])
            item.assignee = None
        else:
            item.sublist = None
            item.assignee = shopper(shopping_list, request.POST["assignee"])
        place_item(item, request.POST.get("before"))
        item.save(update_fields=["assignee", "sublist", "position"])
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
            if request.POST.get("action") in ("create-sublist", "rename-sublist", "move-sublist", "ungroup"):
                return change_sublist(request, shopping_list)
            return change_items(request, shopping_list)

    shopping_list = get_object_or_404(ShoppingList.accessible(request.user), pk=pk)
    people = list(shopping_list.participants())
    groups = {None: empty_basket(None)}
    groups.update({person.pk: empty_basket(person) for person in people})
    sublists = {}
    for sublist in shopping_list.sublists.all():
        group = groups.get(sublist.assignee_id, groups[None])
        section = {"sublist": sublist, "contents": [], "bought": 0}
        group["sublists"].append(section)
        sublists[sublist.pk] = (group, section)
    items = list(shopping_list.items.all())
    for item in items:
        if item.sublist_id in sublists:
            group, section = sublists[item.sublist_id]
            section["contents"].append(item)
            section["bought"] += item.bought
        else:
            group = groups.get(item.assignee_id, groups[None])
            group["items"].append(item)
        group["count"] += 1
        group["bought"] += item.bought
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
        append_loose_items(shopping_list, shopping_list.items.filter(assignee=membership.user_id))
        shopping_list.sublists.filter(assignee=membership.user_id).update(assignee=None)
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
                "basket": render_to_string(
                    "basket.html", {"group": empty_basket(person), "list": shopping_list}, request
                ),
            })
    else:
        return HttpResponseBadRequest()
    url = reverse("detail", args=[pk])
    return redirect(url + "?sharing=1" if action in ("share", "revoke") else url)

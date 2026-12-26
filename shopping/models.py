import uuid

from django.contrib.auth.models import User
from django.db import models
from django.db.models import Q


class ShoppingList(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    name = models.CharField(max_length=80)

    @classmethod
    def accessible(cls, user):
        shared = Membership.objects.filter(user=user).values("shopping_list")
        return cls.objects.filter(Q(owner=user) | Q(pk__in=shared))

    def participants(self):
        return User.objects.filter(
            Q(pk=self.owner_id) | Q(pk__in=self.memberships.values("user"))
        ).order_by("username")


class Membership(models.Model):
    shopping_list = models.ForeignKey(
        ShoppingList, related_name="memberships", on_delete=models.CASCADE
    )
    user = models.ForeignKey(User, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["shopping_list", "user"], name="unique_list_member")
        ]


class Sublist(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    shopping_list = models.ForeignKey(
        ShoppingList, related_name="sublists", on_delete=models.CASCADE
    )
    name = models.CharField(max_length=80)
    assignee = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created"]


class Item(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    shopping_list = models.ForeignKey(
        ShoppingList, related_name="items", on_delete=models.CASCADE
    )
    name = models.CharField(max_length=120)
    sublist = models.ForeignKey(
        Sublist, related_name="items", null=True, blank=True, on_delete=models.SET_NULL
    )
    assignee = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    bought = models.BooleanField(default=False)
    position = models.PositiveIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "created", "pk"]
        # A grouped item inherits its shopper from the sublist.
        constraints = [
            models.CheckConstraint(
                condition=Q(sublist=None) | Q(assignee=None), name="one_item_destination"
            )
        ]

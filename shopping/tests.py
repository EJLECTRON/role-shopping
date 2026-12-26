from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse

from .models import Membership, ShoppingList


class Accounts(TestCase):
    def setUp(self):
        cache.clear()

    def test_password_authentication_and_logout(self):
        password = "test-shopping-47!tree"
        response = self.client.post("/signup/", {
            "username": "Alex", "password1": password, "password2": password,
        })
        self.assertRedirects(response, "/")
        user = User.objects.get(username="alex")
        self.assertTrue(user.check_password(password))
        self.assertRedirects(self.client.post("/logout/"), "/login/")
        self.assertRedirects(self.client.get("/"), "/login/?next=/")
        self.client.post("/login/", {"username": "alex", "password": "wrong"})
        self.assertNotIn("_auth_user_id", self.client.session)
        response = self.client.post("/login/", {"username": "ALEX", "password": password})
        self.assertRedirects(response, "/")

    def test_throttle(self):
        for i in range(12):
            self.client.post("/login/")
        self.assertEqual(self.client.post("/login/").status_code, 429)


class ListAccess(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("sam")
        cls.other = User.objects.create_user("jo")
        cls.ls = ShoppingList.objects.create(name="Secret", owner=cls.owner)
        cls.item = cls.ls.items.create(name="Grapes")
        cls.detail = reverse("detail", args=[cls.ls.pk])
        cls.manage = reverse("manage", args=[cls.ls.pk])

    def share(self):
        self.client.force_login(self.owner)
        self.client.post(self.manage, {"action": "share", "username": "Jo"})
        self.client.force_login(self.other)

    def test_private_by_default(self):
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get("/"), "Secret")
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.assertEqual(self.client.post(self.detail, {"action": "add", "name": "Tea"}).status_code, 404)
        self.assertEqual(self.ls.items.count(), 1)

    def test_background_saves_validate_and_scope_changes(self):
        self.client.force_login(self.other)
        headers = {"Accept": "application/json"}
        change = {"action": "buy", "item": self.item.pk}
        self.assertEqual(self.client.post(self.detail, change, headers=headers).status_code, 404)
        self.share()
        response = self.client.post(self.detail, change, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.item.refresh_from_db()
        self.assertTrue(self.item.bought)
        response = self.client.post(self.manage, {"action": "revoke", "username": "jo"}, headers=headers)
        self.assertEqual(response.status_code, 404)
        response = self.client.post(self.detail, {"action": "add", "name": "  "}, headers=headers)
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())
        response = self.client.post(self.detail, {"action": "add", "name": "<b>Tea</b>"}, headers=headers)
        self.assertIn("&lt;b&gt;Tea&lt;/b&gt;", response.json()["html"])

    def test_member_can_manage_list(self):
        self.share()
        self.assertContains(self.client.get("/"), "Secret")
        self.assertNotContains(self.client.get(self.detail), "Share list")
        self.client.post(self.manage, {"action": "rename", "name": "Party"})
        self.assertContains(self.client.get("/"), "Party")
        self.client.post(self.manage, {"action": "delete"})
        self.assertFalse(ShoppingList.objects.filter(pk=self.ls.pk).exists())

    def test_member_can_manage_items(self):
        self.share()
        self.client.post(self.detail, {"action": "add", "name": "Tea"})
        self.assertContains(self.client.get(self.detail), "Tea")
        for action in ["buy", "buy", "restore"]:
            self.client.post(self.detail, {"action": action, "item": self.item.pk})
            self.item.refresh_from_db()
            self.assertEqual(self.item.bought, action == "buy")
        self.client.post(self.detail, {"action": "edit", "item": self.item.pk, "name": "Pears"})
        self.assertContains(self.client.get(self.detail), "Pears")
        self.client.post(self.detail, {"action": "remove", "item": self.item.pk})
        self.assertFalse(self.ls.items.filter(pk=self.item.pk).exists())

    def test_move_between_people_and_unassign(self):
        self.share()
        self.item.bought = True
        self.item.save()
        for person in (self.other, self.owner, None):
            response = self.client.post(self.detail, {
                "action": "move", "item": self.item.pk,
                "assignee": person.username if person else "",
            })
            self.assertEqual(response.status_code, 302)
            self.item.refresh_from_db()
            self.assertEqual(self.item.assignee, person)
            self.assertTrue(self.item.bought)

    def test_move_restricted_to_current_participants(self):
        self.share()
        outsider = User.objects.create_user("kim")
        data = {"action": "move", "item": self.item.pk, "assignee": outsider.username}
        self.assertEqual(self.client.post(self.detail, data).status_code, 404)
        data["assignee"] = self.other.username
        self.client.post(self.detail, data)
        self.item.refresh_from_db()
        self.assertEqual(self.item.assignee, self.other)
        master = Client()
        master.force_login(self.owner)
        master.post(self.manage, {"action": "revoke", "username": self.other.username})
        self.item.refresh_from_db()
        self.assertIsNone(self.item.assignee)
        self.assertEqual(master.post(self.detail, data).status_code, 404)
        data["assignee"] = self.owner.username
        self.assertEqual(self.client.post(self.detail, data).status_code, 404)

    def test_only_master_manages_access(self):
        self.share()
        User.objects.create_user("kim")
        for action, username in [("share", "kim"), ("revoke", "jo")]:
            response = self.client.post(self.manage, {"action": action, "username": username})
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.ls.memberships.get().user, self.other)
        owner = Client()
        owner.force_login(self.owner)
        owner.post(self.manage, {"action": "share", "username": "jo"})
        self.assertEqual(self.ls.memberships.count(), 1)
        owner.post(self.manage, {"action": "revoke", "username": "jo"})
        for action in ["delete", "rename"]:
            self.assertEqual(self.client.post(self.manage, {"action": action}).status_code, 404)
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.assertEqual(self.client.post(self.detail, {"action": "buy", "item": self.item.pk}).status_code, 404)

    def test_item_must_belong_to_selected_list(self):
        self.share()
        private = ShoppingList.objects.create(owner=self.owner, name="Other")
        item = private.items.create(name="Cake")
        for action in ("remove", "edit", "move"):
            response = self.client.post(self.detail, {
                "action": action, "item": item.pk, "name": "Pie", "assignee": "sam",
            })
            self.assertEqual(response.status_code, 404)
        self.assertTrue(private.items.exists())

    def test_invalid_share(self):
        self.client.force_login(self.owner)
        for username in ["sam", "nobody"]:
            self.client.post(self.manage, {"action": "share", "username": username})
        self.assertFalse(Membership.objects.exists())

    def test_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(self.manage, {"action": "delete"}).status_code, 403)

    def test_list_lifecycle(self):
        self.client.force_login(self.other)
        self.client.post("/", {"name": "Holiday"})
        created = ShoppingList.objects.get(owner=self.other)
        manage = reverse("manage", args=[created.pk])
        self.client.post(manage, {"action": "rename", "name": "Party"})
        self.assertContains(self.client.get("/"), "Party")
        self.client.post(manage, {"action": "delete"})
        self.assertFalse(ShoppingList.objects.filter(pk=created.pk).exists())

    def test_move_group_and_ungroup(self):
        self.share()
        self.client.post(self.detail, {"action": "create-sublist", "name": "Fruits"})
        fruits = self.ls.sublists.get()
        self.client.post(self.detail, {"action": "add", "sublist": fruits.pk, "name": "Plums"})
        self.client.post(self.detail, {"action": "buy", "item": self.item.pk})
        self.client.post(self.detail, {"action": "move", "item": self.item.pk, "sublist": fruits.pk})
        self.client.post(self.detail, {"action": "move-sublist", "source": fruits.pk, "assignee": "sam"})
        fruits.refresh_from_db()
        self.assertEqual(fruits.assignee, self.owner)
        self.assertEqual(fruits.items.count(), 2)
        self.client.post(self.detail, {"action": "ungroup", "source": fruits.pk})
        self.assertFalse(self.ls.sublists.exists())
        self.assertEqual(self.ls.items.filter(assignee=self.owner, sublist=None).count(), 2)
        self.item.refresh_from_db()
        self.assertTrue(self.item.bought)

    def test_sublists_are_flat_and_scoped(self):
        self.share()
        fruits = self.ls.sublists.create(name="Fruits")
        private = ShoppingList.objects.create(owner=self.owner, name="Other")
        foreign = private.sublists.create(name="Private")
        for data in [
            {"action": "create-sublist", "name": "More", "sublist": fruits.pk},
            {"action": "move-sublist", "source": fruits.pk, "sublist": fruits.pk},
            {"action": "move", "item": self.item.pk, "assignee": "sam", "sublist": fruits.pk},
        ]:
            self.assertEqual(self.client.post(self.detail, data).status_code, 400)
        for data in [
            {"action": "add", "name": "Tea", "sublist": foreign.pk},
            {"action": "move", "item": self.item.pk, "sublist": foreign.pk},
            {"action": "move-sublist", "source": fruits.pk, "assignee": "stranger"},
            {"action": "ungroup", "source": foreign.pk},
            {"action": "rename-sublist", "source": foreign.pk, "name": "Test"},
        ]:
            self.assertEqual(self.client.post(self.detail, data).status_code, 404)
        self.assertEqual(self.ls.sublists.count(), 1)
        self.assertEqual(private.sublists.get().name, "Private")

    def test_revocation_preserves_grouped_items(self):
        self.share()
        fruits = self.ls.sublists.create(name="Fruits", assignee=self.other)
        self.item.sublist = fruits
        self.item.save()
        self.client.force_login(self.owner)
        self.client.post(self.manage, {"action": "revoke", "username": "jo"})
        fruits.refresh_from_db()
        self.assertIsNone(fruits.assignee)
        self.assertEqual(fruits.items.get(), self.item)

    def test_move_before_is_shared_and_scoped_to_destination(self):
        self.share()
        other = self.ls.items.create(name="Milk", position=1)
        data = {"action": "move", "item": other.pk, "assignee": "", "before": self.item.pk}
        self.client.post(self.detail, data)
        self.client.post(self.detail, {"action": "buy", "item": other.pk})
        self.client.force_login(self.owner)
        self.assertEqual(list(self.ls.items.all()), [other, self.item])
        data["assignee"] = self.owner.username
        self.assertEqual(self.client.post(self.detail, data).status_code, 404)
        other.refresh_from_db()
        self.assertIsNone(other.assignee)
        foreign = ShoppingList.objects.create(owner=self.owner, name="Elsewhere")
        data.update(assignee="", before=foreign.items.create(name="Tea").pk)
        self.assertEqual(self.client.post(self.detail, data).status_code, 404)

from datetime import timedelta

from django.contrib.auth.models import AnonymousUser, Permission, User
from django.http import Http404
from django.test import TestCase
from django.utils import timezone

from .access import owned_action, owned_alert, owned_plant, owned_shot
from .models import Action, Alert, Observation, Plant
from .operations import catalogs_for


class OwnedResourceTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner", password="Owner1234")
        self.other = User.objects.create_user("other", password="Other1234")
        self.staff = User.objects.create_user(
            "staff", is_staff=True, password="Staff1234"
        )
        self.admin = User.objects.create_superuser("admin", password="Admin1234")
        self.plant = Plant.objects.create(
            owner=self.owner, name="薄荷", due=timezone.localdate()
        )
        start = timezone.now()
        self.first = Observation.objects.create(plant=self.plant, taken=start)
        self.second = Observation.objects.create(
            plant=self.plant, taken=start + timedelta(minutes=1)
        )
        self.alert = Alert.objects.create(
            plant=self.plant, start=self.first, last=self.second
        )
        self.action = Action.objects.create(
            plant=self.plant, shot=self.second, note="浇水"
        )
        self.resources = (
            (owned_plant, self.plant),
            (owned_shot, self.first),
            (owned_alert, self.alert),
            (owned_action, self.action),
        )

    def test_owner_reads_each_resource(self):
        for helper, resource in self.resources:
            self.assertEqual(helper(self.owner, resource.pk), resource)

    def test_other_missing_and_anonymous_get_404(self):
        for helper, resource in self.resources:
            with self.assertRaises(Http404):
                helper(self.other, resource.pk)
            with self.assertRaises(Http404):
                helper(self.owner, resource.pk + 100000)
            with self.assertRaises(Http404):
                helper(AnonymousUser(), resource.pk)

    def test_staff_and_superuser_do_not_bypass_owner_filter(self):
        for user in (self.staff, self.admin):
            for helper, resource in self.resources:
                with self.assertRaises(Http404):
                    helper(user, resource.pk)

    def test_staff_cross_account_access_needs_explicit_permission(self):
        self.assertNotIn("shots", catalogs_for(self.staff))
        self.staff.user_permissions.add(
            Permission.objects.get(codename="view_observation")
        )
        self.staff = User.objects.get(pk=self.staff.pk)
        self.assertIn("shots", catalogs_for(self.staff))
        with self.assertRaises(Http404):
            owned_shot(self.staff, self.first.pk)

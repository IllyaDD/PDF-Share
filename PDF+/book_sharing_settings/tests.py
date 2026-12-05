import atexit
import json
import re
import shutil
import tempfile
from datetime import timedelta
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from annotations.models import Annotation, Layer
from annotations.validators import PayloadError, parse_group_name
from book_library.models import Book, Folder
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.models import Group as AuthGroup
from django.core import mail
from django.db import OperationalError
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from sharing.models import Group, GroupAccess, GroupMembership, ShareLink
from users.models import User

from .consent import CONSENT_ALL, CONSENT_COOKIE, CONSENT_MAX_AGE, CONSENT_NECESSARY
from .dashboard import dashboard_callback, environment_callback
from .testing import FILESYSTEM_STORAGES

TEST_MEDIA_ROOT = tempfile.mkdtemp(prefix="pdfplus-test-media-")
# Не tearDownModule: за --parallel на Linux (fork) теку ділять усі воркери, і той, що
# закінчив свій клас, видаляв її з-під інших. За fork atexit спрацьовує лише в батьківському процесі.
atexit.register(shutil.rmtree, TEST_MEDIA_ROOT, ignore_errors=True)


class AdminRegistrationTests(TestCase):
    def test_admin_site_is_unfold(self):
        from unfold.sites import UnfoldAdminSite

        self.assertIsInstance(admin.site, UnfoldAdminSite)

    def test_business_models_registered(self):
        for model in (User, Folder, Book, Group, ShareLink):
            with self.subTest(model=model.__name__):
                self.assertTrue(admin.site.is_registered(model))

    def test_technical_models_hidden_from_menu(self):
        for model in (Layer, Annotation, GroupMembership, GroupAccess, AuthGroup):
            with self.subTest(model=model.__name__):
                self.assertFalse(admin.site.is_registered(model))

    def test_admin_url_comes_from_settings(self):
        self.assertEqual(reverse("admin:index"), f"/{settings.ADMIN_URL}/")


class AdminPagesTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="root", email="root@example.com", password="parol-parol-42"
        )
        self.client.force_login(self.admin)

    def test_index_renders(self):
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)

    def test_changelists_render(self):
        for name in (
            "users_user",
            "book_library_folder",
            "book_library_book",
            "sharing_group",
            "sharing_sharelink",
        ):
            with self.subTest(changelist=name):
                response = self.client.get(reverse(f"admin:{name}_changelist"))
                self.assertEqual(response.status_code, 200)

    def test_add_forms_render(self):
        for name in ("users_user", "book_library_folder", "book_library_book", "sharing_group"):
            with self.subTest(add=name):
                response = self.client.get(reverse(f"admin:{name}_add"))
                self.assertEqual(response.status_code, 200)

    def test_anonymous_redirected_to_admin_login(self):
        self.client.logout()
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("admin:login"), response["Location"])


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT, STORAGES=FILESYSTEM_STORAGES)
class DashboardTests(TestCase):

    def setUp(self):
        from book_library.tests import make_pdf

        self.teacher = User.objects.create_user(
            username="t", email="t@example.com", password="parol-parol-42"
        )
        self.student = User.objects.create_user(
            username="s", email="s@example.com", password="parol-parol-42"
        )
        self.folder = Folder.objects.create(owner=self.teacher, name="Тека")
        self.book = Book.objects.create(owner=self.teacher, title="Книга", file=make_pdf(), page_count=1)
        layer = Layer.objects.create(book=self.book, owner=self.student)
        Annotation.objects.create(layer=layer, page_number=1, coords=[])
        group = Group.objects.create(owner=self.teacher, name="Клас")
        GroupMembership.objects.create(group=group, user=self.student)
        ShareLink.objects.create(book=self.book, token="live", created_by=self.teacher)
        ShareLink.objects.create(
            book=self.book,
            token="dead",
            created_by=self.teacher,
            expires_at=timezone.now() - timedelta(days=1),
        )

    def _context(self):
        request = RequestFactory().get("/")
        return dashboard_callback(request, {})

    def test_stats_count_business_objects(self):
        stats = {str(item["title"]): item["value"] for item in self._context()["stats"]}
        self.assertEqual(stats["Користувачі"], 2)
        self.assertEqual(stats["Організатори груп"], 1)
        self.assertEqual(stats["Учасники груп"], 1)
        self.assertEqual(stats["Книги"], 1)
        self.assertEqual(stats["Теки"], 1)
        self.assertEqual(stats["Нотатки"], 1)
        self.assertEqual(stats["Групи"], 1)
        self.assertEqual(stats["Активні посилання"], 1)

    def test_labels_follow_active_language(self):
        with translation.override("en"):
            context = self._context()
            titles = [str(item["title"]) for item in context["stats"]]
        self.assertIn("Group owners", titles)
        self.assertIn("Active share links", titles)
        labels = [d["label"] for d in json.loads(context["activity_chart"])["datasets"]]
        self.assertEqual(labels, ["Users", "Books", "Notes"])

    def test_chart_covers_last_30_days_ending_today(self):
        chart = json.loads(self._context()["activity_chart"])
        self.assertEqual(len(chart["labels"]), 30)
        self.assertEqual(chart["labels"][-1], timezone.localdate().strftime("%d.%m"))
        for dataset in chart["datasets"]:
            self.assertEqual(len(dataset["data"]), 30)

    def test_chart_counts_todays_records_and_ignores_old_ones(self):
        Book.objects.filter(pk=self.book.pk).update(uploaded_at=timezone.now() - timedelta(days=45))

        chart = json.loads(self._context()["activity_chart"])
        by_label = {d["label"]: d["data"] for d in chart["datasets"]}
        self.assertEqual(by_label["Користувачі"][-1], 2)
        self.assertEqual(by_label["Нотатки"][-1], 1)
        self.assertEqual(sum(by_label["Книги"]), 0)

    def test_index_renders_stats_and_chart(self):
        root = User.objects.create_superuser(
            username="root", email="root@example.com", password="parol-parol-42"
        )
        self.client.force_login(root)
        response = self.client.get(reverse("admin:index"))
        self.assertContains(response, "Організатори груп")
        self.assertContains(response, "Активні посилання")
        self.assertContains(response, "Активність за останні 30 днів")
        self.assertContains(response, 'data-type="line"')
        self.assertNotContains(response, "Group owners")
        self.assertNotContains(response, "Activity")
        # Бренд адмінки той самий, що й на сайті.
        self.assertContains(response, "PDF+")
        self.assertNotContains(response, "PDF Share")

    def test_sidebar_is_ukrainian(self):
        root = User.objects.create_superuser(
            username="root", email="root@example.com", password="parol-parol-42"
        )
        self.client.force_login(root)
        response = self.client.get(reverse("admin:index"))
        for label in ("Огляд", "Панель керування", "Бібліотека", "Спільний доступ"):
            with self.subTest(label=label):
                self.assertContains(response, label)

    def test_environment_badge_is_translated(self):
        request = RequestFactory().get("/")
        with self.settings(DEBUG=False):
            self.assertEqual(str(environment_callback(request)[0]), "Робочий сервер")
        with self.settings(DEBUG=True):
            self.assertEqual(str(environment_callback(request)[0]), "Розробка")


class AdminLoginRedirectTests(TestCase):

    def setUp(self):
        User.objects.create_superuser(
            username="root", email="root@example.com", password="parol-parol-42"
        )

    def test_login_without_next_lands_on_admin_index(self):
        response = self.client.post(
            reverse("admin:login"), {"username": "root", "password": "parol-parol-42"}
        )
        self.assertRedirects(response, reverse("admin:index"))

    def test_login_keeps_explicit_next(self):
        target = reverse("admin:users_user_changelist")
        response = self.client.post(
            f"{reverse('admin:login')}?next={target}",
            {"username": "root", "password": "parol-parol-42"},
        )
        self.assertRedirects(response, target)


class DashboardLegendTests(TestCase):
    def test_legend_matches_chart_datasets(self):
        request = RequestFactory().get("/")
        context = dashboard_callback(request, {})
        chart = json.loads(context["activity_chart"])

        legend = context["activity_legend"]
        self.assertEqual([item["label"] for item in legend], [d["label"] for d in chart["datasets"]])
        self.assertEqual([item["color"] for item in legend], [d["borderColor"] for d in chart["datasets"]])
        self.assertEqual(len({item["color"] for item in legend}), 3)


class LanguageSwitchTests(TestCase):
    """Перемикач мови: cookie від set_language, LocaleMiddleware і каталог locale/en."""

    def use_english(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"

    def test_default_language_is_ukrainian(self):
        response = self.client.get(reverse("book_library:home"))
        self.assertContains(response, '<html lang="uk"')
        self.assertContains(response, "Увійти")

    def test_set_language_switches_to_english_and_returns_to_next(self):
        target = reverse("accounts:login")
        response = self.client.post(reverse("set_language"), {"language": "en", "next": target})

        self.assertRedirects(response, target, fetch_redirect_response=False)
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "en")

        page = self.client.get(target)
        self.assertContains(page, '<html lang="en"')
        self.assertContains(page, "Forgot your password?")
        self.assertNotContains(page, "Забули пароль?")

    def test_set_language_ignores_foreign_next(self):
        response = self.client.post(
            reverse("set_language"), {"language": "en", "next": "https://evil.example/"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("evil.example", response["Location"])

    def test_browser_language_is_used_without_cookie(self):
        response = self.client.get(reverse("book_library:home"), HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9")
        self.assertContains(response, '<html lang="en"')

    def test_unsupported_browser_language_falls_back_to_ukrainian(self):
        response = self.client.get(reverse("book_library:home"), HTTP_ACCEPT_LANGUAGE="de")
        self.assertContains(response, '<html lang="uk"')

    def test_flash_message_is_translated(self):
        user = User.objects.create_user(username="reader", email="r@example.com", password="parol-parol-42")
        self.client.force_login(user)
        self.use_english()

        response = self.client.post(reverse("accounts:logout"), follow=True)
        self.assertContains(response, "You have logged out.")

    def test_password_reset_email_follows_language(self):
        User.objects.create_user(username="reader", email="r@example.com", password="parol-parol-42")
        self.use_english()

        self.client.post(reverse("accounts:password_reset"), {"email": "r@example.com"})

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Password reset — PDF+")
        self.assertIn("Hello, reader!", mail.outbox[0].body)

    def test_javascript_catalog_serves_reader_strings(self):
        self.use_english()
        response = self.client.get(reverse("javascript-catalog"))
        self.assertContains(response, "All highlights are hidden by the filter.")

    def test_payload_error_is_translated(self):
        with translation.override("en"), self.assertRaisesMessage(
            PayloadError, "name: the topic name cannot be empty"
        ):
            parse_group_name("   ")


class ThemeToggleTests(TestCase):
    """Перемикач теми: сама тема ставиться в браузері, сервер лише віддає кнопку й скрипт."""

    def test_toggle_and_script_on_every_page(self):
        response = self.client.get(reverse("book_library:home"))
        self.assertContains(response, "data-theme-toggle")
        self.assertContains(response, "js/theme.js")

    def test_theme_script_loads_before_stylesheets(self):
        # Скрипт після CSS дав би спалах світлої теми перед перемиканням на темну.
        html = self.client.get(reverse("book_library:home")).content.decode()
        self.assertLess(html.index("js/theme.js"), html.index("bootstrap.min.css"))

    def test_toggle_label_is_translated(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"
        response = self.client.get(reverse("book_library:home"))
        self.assertContains(response, 'aria-label="Dark theme"')


class CookieConsentTests(TestCase):
    """Банер згоди на кукі: вибір лежить у кукі cookie_consent, ставить його сервер."""

    def test_banner_shown_until_choice_made(self):
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertIn("data-cookie-banner", html)
        self.assertIn("js/cookie-consent.js", html)
        self.assertNotRegex(html, r"data-cookie-banner[^>]*hidden")

    def test_banner_hidden_after_choice(self):
        self.client.cookies[CONSENT_COOKIE] = CONSENT_NECESSARY
        html = self.client.get(reverse("accounts:login")).content.decode()
        # Лишається в розмітці, щоб «Налаштування кукі» відкрили його знову.
        self.assertRegex(html, r"data-cookie-banner[^>]*hidden")

    def test_forged_cookie_value_shows_banner_again(self):
        self.client.cookies[CONSENT_COOKIE] = "<script>"
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertNotRegex(html, r"data-cookie-banner[^>]*hidden")

    def test_accept_all_sets_cookie_and_returns_to_next(self):
        target = reverse("accounts:login")
        response = self.client.post(reverse("cookie_consent"), {"consent": CONSENT_ALL, "next": target})

        self.assertRedirects(response, target, fetch_redirect_response=False)
        cookie = response.cookies[CONSENT_COOKIE]
        self.assertEqual(cookie.value, CONSENT_ALL)
        self.assertEqual(cookie["max-age"], CONSENT_MAX_AGE)
        self.assertEqual(cookie["samesite"], "Lax")
        # JS читає вибір у браузері, тож без HttpOnly.
        self.assertFalse(cookie["httponly"])

    def test_only_necessary_via_fetch_returns_204(self):
        response = self.client.post(
            reverse("cookie_consent"), {"consent": CONSENT_NECESSARY}, HTTP_X_REQUESTED_WITH="fetch"
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.cookies[CONSENT_COOKIE].value, CONSENT_NECESSARY)

    def test_unknown_choice_rejected(self):
        response = self.client.post(reverse("cookie_consent"), {"consent": "everything"})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(CONSENT_COOKIE, response.cookies)

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(reverse("cookie_consent")).status_code, 405)

    def test_foreign_next_ignored(self):
        response = self.client.post(
            reverse("cookie_consent"), {"consent": CONSENT_ALL, "next": "https://evil.example/"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("evil.example", response["Location"])

    def test_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse("cookie_consent"), {"consent": CONSENT_ALL})
        self.assertEqual(response.status_code, 403)

    def test_settings_link_in_user_menu(self):
        user = User.objects.create_user(username="kuki", email="k@example.com", password="parol-parol-42")
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse("book_library:home")), "data-cookie-settings")

    def test_banner_is_translated(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"
        response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, "Accept all")
        self.assertContains(response, "Only necessary")


class HealthCheckTests(TestCase):
    """/health/ для healthcheck-у Docker: живий процес + доступна БД."""

    def test_ok_when_database_reachable(self):
        response = self.client.get("/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.assertIn("no-store", response["Cache-Control"])

    @override_settings(ALLOWED_HOSTS=["pdfplus.example.com"])
    def test_ignores_allowed_hosts(self):
        # Healthcheck у контейнері ходить на localhost, а не на домен сайту.
        response = self.client.get("/health/", HTTP_HOST="localhost:8000")
        self.assertEqual(response.status_code, 200)

    @override_settings(ALLOWED_HOSTS=["pdfplus.example.com"])
    def test_other_paths_still_check_host(self):
        response = self.client.get("/", HTTP_HOST="localhost:8000")
        self.assertEqual(response.status_code, 400)

    def test_unavailable_when_database_down(self):
        with mock.patch(
            "book_sharing_settings.health._ping_database",
            side_effect=OperationalError("connection refused: secret-host"),
        ), self.assertLogs("book_sharing_settings.health", "WARNING"):
            response = self.client.get("/health/")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})
        self.assertNotContains(response, "secret-host", status_code=503)


class _InlineCodeFinder(HTMLParser):
    """Збирає вбудований JS: <script> без src (крім даних json_script) і атрибути on*=.

    Парсер, а не регулярка: назви тегів і атрибутів він сам зводить до нижнього регістру
    й розбирає будь-які лапки, тож <SCRIPT> чи type='application/json' не проскочать.
    """

    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and "src" not in attrs and attrs.get("type") != "application/json":
            self.found.append(self.get_starttag_text())
        self.found.extend(f"{tag}[{name}]" for name in attrs if name.startswith("on"))


def inline_code(html):
    finder = _InlineCodeFinder()
    finder.feed(html)
    finder.close()
    return finder.found


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT, STORAGES=FILESYSTEM_STORAGES)
class StaticAssetsTests(TestCase):
    """CSS і JS живуть у static/, а не в шаблонах; кожне посилання на статику веде на файл."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="statyka", email="statyka@example.com", password="parol-parol-42"
        )
        self.client.force_login(self.user)

    def test_static_references_in_templates_exist(self):
        from django.contrib.staticfiles import finders

        names = set()
        for template_dir in Path(settings.BASE_DIR).glob("**/templates"):
            if ".venv" in template_dir.parts:
                continue
            for path in template_dir.rglob("*.html"):
                names.update(re.findall(r"\{% static '([^']+)' %\}", path.read_text(encoding="utf-8")))
        self.assertIn("css/tokens.css", names)
        for name in sorted(names):
            with self.subTest(name=name):
                self.assertIsNotNone(finders.find(name), f"{name} не знайдено")

    def test_pages_have_no_inline_scripts(self):
        # Дозволено лише <script src> і дані з json_script.
        from book_library.tests import make_pdf

        book = Book.objects.create(owner=self.user, title="Статика", file=make_pdf())
        urls = [
            reverse("book_library:book_reader", args=[book.pk]),
            reverse("book_library:book_detail", args=[book.pk]),
            reverse("book_library:home"),
            reverse("book_library:library"),
            reverse("book_library:book_upload"),
            reverse("sharing:link_list"),
            reverse("sharing:link_create"),
        ]
        for url in urls:
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                self.assertEqual(inline_code(html), [])

    def test_upload_page_loads_catalog_before_script(self):
        html = self.client.get(reverse("book_library:book_upload")).content.decode()
        self.assertLess(html.index(reverse("javascript-catalog")), html.index("js/upload.js"))

    def test_upload_strings_are_in_js_catalog(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"
        response = self.client.get(reverse("javascript-catalog"))
        self.assertContains(response, "The server rejected the upload. Please try again.")

    def test_auth_css_only_on_auth_pages(self):
        self.client.logout()
        self.assertContains(self.client.get(reverse("accounts:login")), "css/auth.css")
        self.assertNotContains(self.client.get(reverse("book_library:home")), "css/auth.css")


# Тестові маршрути для сторінок помилок: справжні в'юхи 403/400/500 штучно не викличеш.
def _raise_permission_denied(request):
    from django.core.exceptions import PermissionDenied

    raise PermissionDenied


def _raise_bad_request(request):
    from django.core.exceptions import SuspiciousOperation

    raise SuspiciousOperation("тест")


def _raise_server_error(request):
    raise RuntimeError("тест")


def _error_urlpatterns():
    from django.urls import include, path

    return [
        path("test-errors/403/", _raise_permission_denied),
        path("test-errors/400/", _raise_bad_request),
        path("test-errors/500/", _raise_server_error),
        path("", include("book_sharing_settings.urls")),
    ]


urlpatterns = _error_urlpatterns()


@override_settings(ROOT_URLCONF=__name__)
class ErrorPagesTests(TestCase):
    """Власні сторінки помилок замість стандартних «Not Found» / «Server Error» Django."""

    def assert_error_page(self, response, status, heading):
        self.assertEqual(response.status_code, status)
        self.assertContains(response, heading, status_code=status)
        self.assertContains(response, 'class="error-code"', status_code=status)
        self.assertContains(response, reverse("book_library:home"), status_code=status)
        # Банер кукі й перемикач мови сторінкам помилок не потрібні (500 рендериться без контексту).
        self.assertNotContains(response, "data-cookie-banner", status_code=status)

    def test_404(self):
        response = self.client.get("/nemaie-takoi-storinky/")
        self.assertTemplateUsed(response, "404.html")
        self.assert_error_page(response, 404, "Сторінку не знайдено")

    def test_404_for_logged_in_user(self):
        user = User.objects.create_user(username="reader", password="parol-parol-42")
        self.client.force_login(user)
        self.assert_error_page(self.client.get("/nemaie-takoi-storinky/"), 404, "Сторінку не знайдено")

    def test_403_offers_login_to_anonymous(self):
        with self.assertLogs("django.request", "WARNING"):
            response = self.client.get("/test-errors/403/")
        self.assert_error_page(response, 403, "Доступ заборонено")
        self.assertContains(response, reverse("accounts:login") + "?next=/test-errors/403/", status_code=403)

    def test_403_for_logged_in_user_has_no_login_button(self):
        user = User.objects.create_user(username="reader", password="parol-parol-42")
        self.client.force_login(user)
        with self.assertLogs("django.request", "WARNING"):
            response = self.client.get("/test-errors/403/")
        self.assert_error_page(response, 403, "Доступ заборонено")
        self.assertNotContains(response, reverse("accounts:login"), status_code=403)

    def test_400(self):
        with self.assertLogs("django.security", "ERROR"):
            response = self.client.get("/test-errors/400/")
        self.assert_error_page(response, 400, "Некоректний запит")

    def test_500_renders_without_context(self):
        self.client.raise_request_exception = False
        with self.assertLogs("django.request", "ERROR"):
            response = self.client.get("/test-errors/500/")
        self.assert_error_page(response, 500, "Щось пішло не так")
        self.assertContains(response, 'lang="uk"', status_code=500)

    def test_csrf_failure(self):
        client = Client(enforce_csrf_checks=True)
        with self.assertLogs("django.security.csrf", "WARNING"):
            response = client.post(reverse("accounts:login"), {"username": "x", "password": "y"})
        self.assert_error_page(response, 403, "Сторінка застаріла")

    def test_error_page_follows_language(self):
        with translation.override("en"):
            response = self.client.get("/nemaie-takoi-storinky/", HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(response, "Page not found", status_code=404)

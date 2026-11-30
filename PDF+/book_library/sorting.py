"""Сортування списків книг (?sort=) — бібліотека, теки, пошук, «Нещодавні», обране, «Поділилися».

Сортуємо в Python, а не order_by(): база може бути з локаллю C, де «Є», «І», «Ї» йдуть
перед «А», а великі літери — перед малими. Списки й так уже матеріалізовані (пошук,
таблиця теки), а книг на сторінці — десятки.
"""

from django.utils.translation import gettext_lazy

from .models import ReadingProgress

# Значення ?sort= і підпис у селекті. Порожнє — власний порядок сторінки
# (нові зверху, у пошуку — за назвою, в обраному — за датою додавання).
BOOK_SORTS = [
    ("", gettext_lazy("За замовчуванням")),
    ("title", gettext_lazy("Назва: А–Я")),
    ("-title", gettext_lazy("Назва: Я–А")),
    ("-read", gettext_lazy("Нещодавно прочитані")),
    ("read", gettext_lazy("Давно прочитані")),
    ("-pages", gettext_lazy("Більше сторінок")),
    ("pages", gettext_lazy("Менше сторінок")),
]

_UKRAINIAN = "абвгґдеєжзиіїйклмнопрстуфхцчшщьюя"
_RANK = {letter: index for index, letter in enumerate(_UKRAINIAN)}
# Апостроф у «м'ята» не впливає на порядок, інакше слово стрибало б перед «мама».
_IGNORED = {"'", "’", "ʼ"}


# Вибір запам'ятовується в сесії й діє на всіх списках, доки його не змінять.
SESSION_KEY = "book_sort"


def requested_sort(request):
    """Порядок для списку: явний ?sort= (і запам'ятати) або збережений у сесії.

    «За замовчуванням» (порожній ?sort=) забуває вибір. Невідоме значення ігнорується —
    діє збережене.
    """
    sorts = dict(BOOK_SORTS)
    value = request.GET.get("sort")
    if value in sorts:
        if value:
            request.session[SESSION_KEY] = value
        else:
            request.session.pop(SESSION_KEY, None)
        return value
    stored = request.session.get(SESSION_KEY, "")
    return stored if stored in sorts else ""


def title_key(title):
    """Ключ за українським алфавітом: спершу цифри й знаки, далі латиниця, далі кирилиця."""
    key = []
    for char in title.casefold():
        if char in _IGNORED:
            continue
        if char in _RANK:
            key.append((3, _RANK[char]))
        elif "а" <= char <= "я" or char in "ёыэъ":
            # Кирилиця поза українською абеткою — після неї, щоб не змішувалась із латиницею.
            key.append((3, len(_RANK) + ord(char)))
        elif char.isalpha():
            key.append((2, ord(char)))
        else:
            key.append((1, ord(char)))
    return key


def sort_books(books, sort, user):
    """Повертає список книг у порядку sort; "" — без змін.

    Книги з однаковим ключем (кількість сторінок) стоять за назвою. За «прочитаністю»
    непрочитані завжди в кінці, в обох напрямках.
    """
    books = list(books)
    if not sort:
        return books

    field = sort.lstrip("-")
    descending = sort.startswith("-")
    books.sort(key=lambda book: title_key(book.title))

    if field == "title":
        if descending:
            books.reverse()
    elif field == "pages":
        # sort() стабільний і з reverse=True, тож рівні за сторінками лишаються за назвою.
        books.sort(key=lambda book: book.page_count, reverse=descending)
    elif field == "read":
        read_at = dict(
            ReadingProgress.objects.filter(
                user=user, book_id__in=[book.pk for book in books]
            ).values_list("book_id", "read_at")
        )
        read = [book for book in books if book.pk in read_at]
        unread = [book for book in books if book.pk not in read_at]
        read.sort(key=lambda book: read_at[book.pk], reverse=descending)
        books = read + unread
    return books

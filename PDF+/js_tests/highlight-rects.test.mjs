// Запуск: node --test "PDF+/js_tests/*.test.mjs" (з кореня репозиторію). Залежностей нема — лише node:test.
import assert from "node:assert/strict";
import { test } from "node:test";

import { fitRects, mergeLineRects } from "../static/js/highlight-rects.js";

// Слово рядка: x — лівий край, w — ширина; рядок висотою 12 з верхом на y.
function word(x, w, y = 100, h = 12) {
  return { left: x, top: y, right: x + w, bottom: y + h };
}

// Рядок зі слів через пробіл у 4 px, як у текстовому шарі PDF.js.
function line(y, words = 10, from = 50) {
  const rects = [];
  let x = from;
  for (let i = 0; i < words; i += 1) {
    rects.push(word(x, 30, y));
    x += 34;
  }
  return rects;
}

test("слова одного рядка зливаються в один прямокутник", () => {
  const merged = mergeLineRects(line(100));
  assert.deepEqual(merged, [{ left: 50, top: 100, right: 386, bottom: 112 }]);
});

test("пів сторінки слів вкладається в ліміт сервера (200)", () => {
  const rects = [];
  for (let row = 0; row < 30; row += 1) {
    rects.push(...line(100 + row * 16, 12));
  }
  assert.equal(rects.length, 360);
  assert.equal(mergeLineRects(rects).length, 30);
});

test("сусідні рядки не зливаються між собою", () => {
  const merged = mergeLineRects([...line(100, 3), ...line(116, 3)]);
  assert.equal(merged.length, 2);
  assert.deepEqual(merged.map((r) => r.top), [100, 116]);
});

test("колонки з широким проміжком лишаються окремими", () => {
  const merged = mergeLineRects([...line(100, 3, 50), ...line(100, 3, 400)]);
  assert.equal(merged.length, 2);
  assert.deepEqual(merged.map((r) => r.left), [50, 400]);
});

test("перекриті span і верхній індекс поглинаються рядком", () => {
  const merged = mergeLineRects([
    word(50, 40),
    word(80, 40), // перекриває попередній
    word(122, 6, 97, 7), // верхній індекс: вищий і менший
    word(130, 30),
  ]);
  assert.deepEqual(merged, [{ left: 50, top: 97, right: 160, bottom: 112 }]);
});

test("порядок прямокутників на вході не важливий", () => {
  const rects = [...line(116, 4), ...line(100, 4)];
  const shuffled = [rects[5], rects[0], rects[7], rects[2], rects[1], rects[6], rects[3], rects[4]];
  assert.deepEqual(mergeLineRects(shuffled), mergeLineRects(rects));
});

test("DOMRect-подібні об'єкти не змінюються", () => {
  const input = line(100, 2);
  const copy = structuredClone(input);
  mergeLineRects(input);
  assert.deepEqual(input, copy);
});

test("порожній вхід — порожній результат", () => {
  assert.deepEqual(mergeLineRects([]), []);
});

// Таблиця: у рядку 8 клітинок, між ними по 40 px — ширше за проміжок між словами.
function tableRow(y) {
  return Array.from({ length: 8 }, (_, i) => word(50 + i * 70, 30, y));
}

test("fitRects лишає рядки з проміжками, поки вкладається в ліміт", () => {
  const rects = [tableRow(100), tableRow(116)].flat();
  assert.equal(fitRects(rects, 200).length, 16);
});

test("fitRects зливає кожен рядок цілком, якщо інакше ліміт перевищено", () => {
  const rects = Array.from({ length: 40 }, (_, row) => tableRow(100 + row * 16)).flat();
  assert.equal(mergeLineRects(rects).length, 320);
  const fitted = fitRects(rects, 200);
  assert.equal(fitted.length, 40);
  assert.deepEqual(fitted[0], { left: 50, top: 100, right: 570, bottom: 112 });
});

test("високий span не склеює сусідні рядки ланцюжком", () => {
  const rects = [
    word(50, 30, 100), // рядок 1
    word(84, 30, 104, 14), // трохи нижчий і вищий span у тому самому рядку
    word(50, 30, 112), // рядок 2: перекриття з першим прямокутником рядка 1 — нуль
  ];
  assert.equal(mergeLineRects(rects).length, 2);
});

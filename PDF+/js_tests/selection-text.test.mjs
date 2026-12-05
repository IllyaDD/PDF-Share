import assert from "node:assert/strict";
import { test } from "node:test";

import { cleanSelectedText, previewText, wordEnd, wordStart } from "../static/js/selection-text.js";

const LINE = "Попередній історичний період заклав підвалини";

test("початок посеред слова зсувається на початок слова", () => {
  const offset = LINE.indexOf("ичний"); // «істор|ичний»
  assert.equal(wordStart(LINE, offset), LINE.indexOf("історичний"));
});

test("кінець посеред слова зсувається на кінець слова", () => {
  const offset = LINE.indexOf("лини"); // «підва|лини»
  assert.equal(wordEnd(LINE, offset), LINE.length);
});

test("межа між словами не зсувається", () => {
  const start = LINE.indexOf("період");
  assert.equal(wordStart(LINE, start), start);
  const end = LINE.indexOf(" заклав");
  assert.equal(wordEnd(LINE, end), end);
});

test("краї рядка не зсуваються", () => {
  assert.equal(wordStart(LINE, 0), 0);
  assert.equal(wordEnd(LINE, LINE.length), LINE.length);
});

test("апостроф — частина слова", () => {
  const text = "вони з'явилися тут";
  assert.equal(wordStart(text, text.indexOf("явилися")), text.indexOf("з'явилися"));
  assert.equal(wordEnd(text, text.indexOf("'")), text.indexOf(" тут"));
});

test("одинарні лапки не приклеюються до слова", () => {
  const text = "так 'слово' тут";
  assert.equal(wordStart(text, text.indexOf("лово")), text.indexOf("слово"));
  assert.equal(wordEnd(text, text.indexOf("во'")), text.indexOf("' тут"));
});

test("розділові знаки не входять у слово", () => {
  const text = "держави, які";
  assert.equal(wordEnd(text, text.indexOf("ви,")), text.indexOf(","));
});

test("перенос слова на межі рядка склеюється", () => {
  assert.equal(cleanSelectedText("держави Північ-\nної та Південної"), "держави Північної та Південної");
  assert.equal(cleanSelectedText("будів-\n ниць"), "будівниць");
});

test("м'який перенос прибирається", () => {
  assert.equal(cleanSelectedText("будів­\nниць і за­водів"), "будівниць і заводів");
});

test("дефіс перед великою літерою чи цифрою лишається", () => {
  assert.equal(cleanSelectedText("Австро-\nУгорщина"), "Австро-Угорщина");
  assert.equal(cleanSelectedText("1914-\n1918"), "1914-1918");
});

test("кінець рядка без переносу стає пробілом", () => {
  assert.equal(cleanSelectedText("перший рядок\nдругий  рядок\r\nтретій"), "перший рядок другий рядок третій");
});

test("дефіс із пробілом посеред рядка не чіпається", () => {
  assert.equal(cleanSelectedText("дво- й тристоронні"), "дво- й тристоронні");
});

test("пробіли по краях обрізаються", () => {
  assert.equal(cleanSelectedText("  \nтекст\n "), "текст");
});

test("коротка цитата не обрізається", () => {
  assert.equal(previewText("Світові війни", 220), "Світові війни");
});

test("довга цитата обрізається по межі слова з «…»", () => {
  const text = "програмами індустріального будівництва, які часто завдавали";
  const preview = previewText(text, text.indexOf("будівництва") + 8); // ліміт посеред слова
  assert.equal(preview, "програмами індустріального…");
});

test("розділовий знак перед обрізкою прибирається", () => {
  const text = "будівництва, які часто";
  assert.equal(previewText(text, text.indexOf("часто") + 2), "будівництва, які…");
  assert.equal(previewText(text, text.indexOf("які") + 1), "будівництва…");
});

test("слово без пробілів довше за ліміт ріжеться посередині", () => {
  assert.equal(previewText("а".repeat(10), 4), "аааа…");
});

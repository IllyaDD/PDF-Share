// Межі слів і текст виділення для нотатки — чисті функції, без DOM.

// Символ слова: літера, цифра, діакритика. Апостроф (з'явився, м’який) — лише між
// літерами, інакше одинарна лапка ('слово') приклеїлася б до слова.
const WORD_CHAR = /[\p{L}\p{N}\p{M}]/u;
const APOSTROPHE = /['’ʼ]/u;
const LETTER = /\p{L}/u;

function isWordChar(text, index) {
  const char = text[index];
  if (char === undefined) {
    return false;
  }
  if (APOSTROPHE.test(char)) {
    return LETTER.test(text[index - 1] ?? "") && LETTER.test(text[index + 1] ?? "");
  }
  return WORD_CHAR.test(char);
}

// Межа посеред слова: зліва й справа від offset — символи слова.
function insideWord(text, offset) {
  return isWordChar(text, offset - 1) && isWordChar(text, offset);
}

// Початок виділення посеред слова зсувається на початок цього слова; інакше лишається.
export function wordStart(text, offset) {
  if (!insideWord(text, offset)) {
    return offset;
  }
  let index = offset;
  while (index > 0 && isWordChar(text, index - 1)) {
    index -= 1;
  }
  return index;
}

// Кінець виділення посеред слова зсувається на кінець цього слова; інакше лишається.
export function wordEnd(text, offset) {
  if (!insideWord(text, offset)) {
    return offset;
  }
  let index = offset;
  while (index < text.length && isWordChar(text, index)) {
    index += 1;
  }
  return index;
}

// Текст виділення для нотатки. Текстовий шар PDF.js ставить <br> на кінці кожного рядка,
// тож у selection.toString() межа рядка — це \n. Перенос слова (дефіс перед \n між малими
// літерами) склеюється: «Північ-\nної» → «Північної». Складне слово, розірване саме на своєму
// дефісі («суспільно-\nполітичних»), так втратить дефіс — у підручниках це рідше, ніж перенос,
// а відрізнити їх за самим текстом не можна. Дефіс перед великою літерою чи цифрою лишається.
// Решта кінців рядків стає пробілами.
export function cleanSelectedText(text) {
  return text
    .replace(/\r\n?/g, "\n")
    .replace(/­[^\S\n]*\n\s*/g, "")
    .replace(/­/g, "")
    .replace(/(\p{Ll})[-‐][^\S\n]*\n\s*(?=\p{Ll})/gu, "$1")
    // Інший дефіс у кінці рядка (Австро-\nУгорщина, 1914-\n1918) лишається, але без пробілу.
    .replace(/(\S[-‐])[^\S\n]*\n\s*/gu, "$1")
    .replace(/\s*\n\s*/g, " ")
    .replace(/[^\S\n]{2,}/g, " ")
    .trim();
}

// Цитата для картки нотатки: не довша за limit, обрізана по межі слова й з «…», щоб у панелі
// не стояв обрубок («будівництв»). Слово без пробілів довше за limit ріжеться посередині.
export function previewText(text, limit) {
  if (text.length <= limit) {
    return text;
  }
  const cut = text.slice(0, limit);
  const space = cut.search(/\s\S*$/u);
  const head = space > 0 ? cut.slice(0, space) : cut;
  return `${head.replace(/[\s,;:–—-]+$/u, "")}…`;
}

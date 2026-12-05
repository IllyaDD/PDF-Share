// Злиття прямокутників виділення по рядках.
//
// range.getClientRects() дає прямокутник на кожен span текстового шару PDF.js, а в багатьох
// PDF span — це одне слово. Пів сторінки — сотні прямокутників, і сервер відхиляє таке
// виділення (MAX_RECTS в annotations/validators.py). Сусідні прямокутники одного рядка
// зливаються в один: виходить приблизно прямокутник на рядок, а перекриття сусідніх span
// більше не дає подвійного затемнення.

// Наскільки (у частках меншої висоти) прямокутники мають перекриватися по вертикалі,
// щоб вважатися одним рядком. Верхній індекс чи інший кегль у рядку це витримують.
const SAME_LINE_OVERLAP = 0.5;

// Найбільший проміжок між сусідами в рядку, у висотах рядка: ширший за пробіл (навіть у
// вирівняному по ширині тексті), але вужчий за проміжок між колонками.
const MAX_GAP = 0.75;

function height(rect) {
  return rect.bottom - rect.top;
}

function union(a, b) {
  return {
    left: Math.min(a.left, b.left),
    top: Math.min(a.top, b.top),
    right: Math.max(a.right, b.right),
    bottom: Math.max(a.bottom, b.bottom),
  };
}

// Смуга рядка — його перший прямокутник і не росте з приєднаними: інакше високий span
// (буквиця, заголовок) розтягнув би її, і сусідні рядки злиплися б ланцюжком.
function sameLine(line, rect) {
  const overlap = Math.min(line.bottom, rect.bottom) - Math.max(line.top, rect.top);
  return overlap >= SAME_LINE_OVERLAP * Math.min(height(line), height(rect));
}

// rects — будь-які об'єкти з left/top/right/bottom (DOMRect). Повертає нові прямокутники
// в тих самих координатах. maxGap — найбільший проміжок у висотах рядка (Infinity — весь
// рядок одним прямокутником).
export function mergeLineRects(rects, { maxGap = MAX_GAP } = {}) {
  const sorted = rects
    .map(({ left, top, right, bottom }) => ({ left, top, right, bottom }))
    .sort((a, b) => a.top - b.top || a.left - b.left);

  const lines = [];
  for (const rect of sorted) {
    const line = lines.find((candidate) => sameLine(candidate, rect));
    if (line) {
      line.rects.push(rect);
    } else {
      lines.push({ top: rect.top, bottom: rect.bottom, rects: [rect] });
    }
  }

  const merged = [];
  for (const line of lines) {
    const [first, ...rest] = line.rects.sort((a, b) => a.left - b.left);
    let current = first;
    for (const rect of rest) {
      const gap = rect.left - current.right;
      if (gap <= maxGap * Math.max(height(current), height(rect))) {
        current = union(current, rect);
      } else {
        merged.push(current);
        current = rect;
      }
    }
    merged.push(current);
  }
  return merged;
}

// Прямокутники для збереження в межах ліміту сервера. Таблиці й листинги дають багато
// клітинок у рядку з широкими проміжками; якщо так не вкладається — кожен рядок одним
// прямокутником (виділення трохи ширше, зате зберігається).
export function fitRects(rects, limit) {
  const merged = mergeLineRects(rects);
  if (!limit || merged.length <= limit) {
    return merged;
  }
  return mergeLineRects(rects, { maxGap: Infinity });
}

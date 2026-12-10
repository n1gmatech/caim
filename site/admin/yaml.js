// Небольшой YAML для админки: читает и пишет то подмножество, которым написаны файлы сайта
// (блочные словари и списки, списки словарей, {flow}-словари, [flow]-списки, | и > тексты, комментарии).
// Чего не понимает — бросает ошибку, и админка предлагает править файл как текст.
(function (root) {
  "use strict";

  function stripComment(s) {
    let q = null;
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (q) {
        if (c === "\\" && q === '"') { i++; continue; }
        if (c === q) q = null;
      } else if (c === '"' || c === "'") {
        if (i === 0 || /[\s:\-[{,]/.test(s[i - 1])) q = c;
      } else if (c === "#" && (i === 0 || /\s/.test(s[i - 1]))) {
        return s.slice(0, i).replace(/\s+$/, "");
      }
    }
    return s.replace(/\s+$/, "");
  }

  // позиция двоеточия-разделителя «ключ: значение» вне кавычек или -1
  function colonAt(s) {
    let q = null, depth = 0;
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (q) { if (c === "\\" && q === '"') { i++; continue; } if (c === q) q = null; continue; }
      if (c === '"' || c === "'") { if (i === 0) q = c; continue; }
      if (c === "{" || c === "[") depth++;
      else if (c === "}" || c === "]") depth--;
      else if (c === ":" && depth === 0 && (i === s.length - 1 || s[i + 1] === " ")) return i;
    }
    return -1;
  }

  function splitTop(s) {
    const out = [];
    let q = null, depth = 0, cur = "";
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (q) { cur += c; if (c === "\\" && q === '"') { cur += s[++i]; continue; } if (c === q) q = null; continue; }
      if (c === '"' || c === "'") { q = c; cur += c; continue; }
      if (c === "{" || c === "[") depth++;
      if (c === "}" || c === "]") depth--;
      if (c === "," && depth === 0) { out.push(cur.trim()); cur = ""; continue; }
      cur += c;
    }
    if (cur.trim()) out.push(cur.trim());
    return out;
  }

  function key(s) {
    s = s.trim();
    if (s[0] === '"') return JSON.parse(s);
    if (s[0] === "'") return s.slice(1, -1).replace(/''/g, "'");
    return s;
  }

  function scalar(s, ln) {
    s = s.trim();
    if (s === "" || s === "~" || s === "null") return null;
    if (s[0] === '"') {
      if (s[s.length - 1] !== '"' || s.length < 2) throw new Error(`строка ${ln}: не закрыта кавычка`);
      try { return JSON.parse(s); } catch { throw new Error(`строка ${ln}: не разобрана строка в кавычках`); }
    }
    if (s[0] === "'") {
      if (s[s.length - 1] !== "'" || s.length < 2) throw new Error(`строка ${ln}: не закрыта кавычка`);
      return s.slice(1, -1).replace(/''/g, "'");
    }
    if (s[0] === "{") {
      if (s[s.length - 1] !== "}") throw new Error(`строка ${ln}: не закрыта скобка {`);
      const o = {};
      for (const part of splitTop(s.slice(1, -1))) {
        const c = colonAt(part);
        if (c < 0) throw new Error(`строка ${ln}: в {…} нужно «ключ: значение»`);
        o[key(part.slice(0, c))] = scalar(part.slice(c + 1), ln);
      }
      return o;
    }
    if (s[0] === "[") {
      if (s[s.length - 1] !== "]") throw new Error(`строка ${ln}: не закрыта скобка [`);
      return splitTop(s.slice(1, -1)).map(x => scalar(x, ln));
    }
    if (s === "true") return true;
    if (s === "false") return false;
    if (/^-?\d+$/.test(s) && s.length < 16) return parseInt(s, 10);
    if (/^-?\d+\.\d+$/.test(s)) return parseFloat(s);
    if (s[0] === "|" || s[0] === ">" || s[0] === "&" || s[0] === "*" || s[0] === "!") throw new Error(`строка ${ln}: такая запись не поддерживается`);
    return s;
  }

  function parse(src) {
    const raw = String(src).replace(/\r\n?/g, "\n").split("\n");
    const L = [];
    raw.forEach((r, n) => {
      if (/^\t| \t/.test(r.match(/^\s*/)[0])) throw new Error(`строка ${n + 1}: табуляция в отступе — в YAML только пробелы`);
      const t = stripComment(r);
      if (!t.trim() || t.trim() === "---") return;
      const ind = t.length - t.trimStart().length;
      L.push({ind, text: t.trim(), ln: n + 1, raw: n});
    });
    let i = 0;

    function block(ind) {
      if (i >= L.length) return null;
      return /^-( |$)/.test(L[i].text) ? seq(ind) : map(ind);
    }

    function blockText(style, parentInd, ln) {
      // строки после «key: |» — до первой строки с отступом не больше родительского
      const start = L[i - 1].raw + 1, lines = [];
      let r = start;
      for (; r < raw.length; r++) {
        const s = raw[r];
        if (s.trim() && s.length - s.trimStart().length <= parentInd) break;
        lines.push(s);
      }
      while (lines.length && !lines[lines.length - 1].trim()) lines.pop();
      const pad = Math.min(...lines.filter(s => s.trim()).map(s => s.length - s.trimStart().length));
      const body = lines.map(s => s.slice(isFinite(pad) ? pad : 0));
      while (i < L.length && L[i].raw < r) i++;
      if (style[0] === "|") return body.join("\n") + (style.includes("-") ? "" : "\n");
      return body.join("\n").replace(/([^\n])\n(?=[^\n])/g, "$1 ").trim() + (style.includes("-") ? "" : "\n");
    }

    function map(ind) {
      const o = {};
      while (i < L.length && L[i].ind === ind && !/^-( |$)/.test(L[i].text)) {
        const {text, ln} = L[i];
        const c = colonAt(text);
        if (c < 0) throw new Error(`строка ${ln}: ожидается «ключ: значение»`);
        const k = key(text.slice(0, c)), rest = text.slice(c + 1).trim();
        i++;
        if (/^[|>][-+]?$/.test(rest)) o[k] = blockText(rest, ind, ln);
        else if (rest === "") {
          if (i < L.length && L[i].ind > ind) o[k] = block(L[i].ind);
          else if (i < L.length && L[i].ind === ind && /^-( |$)/.test(L[i].text)) o[k] = seq(ind);
          else o[k] = null;
        } else o[k] = scalar(rest, ln);
      }
      if (i < L.length && L[i].ind > ind) throw new Error(`строка ${L[i].ln}: лишний отступ`);
      return o;
    }

    function seq(ind) {
      const a = [];
      while (i < L.length && L[i].ind === ind && /^-( |$)/.test(L[i].text)) {
        const cur = L[i];
        const content = cur.text.slice(1).trimStart();
        if (content === "") {
          i++;
          a.push(i < L.length && L[i].ind > ind ? block(L[i].ind) : null);
        } else if (content[0] !== "{" && content[0] !== "[" && content[0] !== '"' && content[0] !== "'" && colonAt(content) >= 0) {
          const col = ind + (cur.text.length - content.length);
          L[i] = {...cur, ind: col, text: content};
          a.push(map(col));
        } else {
          i++;
          a.push(scalar(content, cur.ln));
        }
      }
      return a;
    }

    if (!L.length) return {};
    const v = block(L[0].ind);
    if (i < L.length) throw new Error(`строка ${L[i].ln}: не разобрано`);
    return v;
  }

  // ---------- запись ----------
  const q = v => JSON.stringify(String(v));
  function emitScalar(v) {
    if (v === null || v === undefined) return "null";
    if (typeof v === "boolean" || typeof v === "number") return String(v);
    return q(v);
  }
  function emit(v, ind = 0) {
    const pad = " ".repeat(ind);
    if (Array.isArray(v)) {
      if (!v.length) return " []";
      return "\n" + v.map(x => {
        if (x && typeof x === "object" && !Array.isArray(x)) {
          const body = emitMap(x, ind + 2);
          return pad + "- " + body.slice(ind + 2);
        }
        return pad + "- " + emitScalar(x);
      }).join("\n");
    }
    if (v && typeof v === "object") return "\n" + emitMap(v, ind + 2);
    return " " + emitScalar(v);
  }
  function emitMap(o, ind) {
    const pad = " ".repeat(ind);
    return Object.entries(o).map(([k, v]) => {
      const kk = /^[A-Za-z_][A-Za-z0-9_\-]*$/.test(k) ? k : q(k);
      if (Array.isArray(v)) return pad + kk + ":" + emit(v, ind + 2);
      if (v && typeof v === "object") return pad + kk + ":" + (Object.keys(v).length ? emit(v, ind) : " {}");
      return pad + kk + ": " + emitScalar(v);
    }).join("\n");
  }
  function dump(o) { return emitMap(o, 0) + "\n"; }

  const api = {parse, dump, scalar: emitScalar};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CaimYAML = api;
})(typeof window !== "undefined" ? window : globalThis);

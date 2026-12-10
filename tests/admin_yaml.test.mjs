// YAML админки читает файлы сайта так же, как PyYAML, и записывает профили без потерь.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import {createRequire} from "node:module";
const Y = createRequire(import.meta.url)("../site/admin/yaml.js");

test("файлы сайта разбираются и записываются без потерь", () => {
  for (const f of ["content/companies/sample.yaml", "content/companies/registry.yaml", "content/licenses.yaml", "config/site.yaml"]) {
    const v = Y.parse(fs.readFileSync(new URL("../" + f, import.meta.url), "utf8"));
    assert.deepEqual(Y.parse(Y.dump(v)), v, f);
  }
});

test("блок из письма «Подтвердить карточку»", () => {
  const v = Y.parse('tier: confirmed\nconfirmed: "2026-12-09"\nfounded: 2005\nsocial:\n  - {name: "x.com", url: "https://x.com/a"}\n');
  assert.deepEqual(v, {tier: "confirmed", confirmed: "2026-12-09", founded: 2005, social: [{name: "x.com", url: "https://x.com/a"}]});
});

test("табуляция в отступе — ошибка", () => {
  assert.throws(() => Y.parse("a:\n\tb: 1\n"), /табуляц/);
});

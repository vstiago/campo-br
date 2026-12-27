"""Testes Node v22 diretos para panel-enhancer.js e migração reativa Cat 1 & 2 (WBS 12.3)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _require_node() -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js não disponível no ambiente")
    return node


def test_wbs123_panel_enhancer_hydration_and_share_collection() -> None:
    node = _require_node()
    script = r"""
import assert from "node:assert/strict";
import {
  applyFieldsToForm,
  collectFormShareFields,
  mapLegacyRaioXParamsToFormFields,
} from "./web/js/panel-enhancer.js";
import { humanizeErrorFields } from "./web/js/ui-formatters.js";

// 1) Hidratação completa de #s= legado Raio-X v1/v2 nos controles reais de /raio-x/
const mappedRx = mapLegacyRaioXParamsToFormFields(
  {
    m: "5107925",
    a: "120",
    r: "650000",
    pr: "85",
    f: "42000",
    pf: "pf_contribuinte_individual",
    tp: "pf",
    cfv: "0",
    crv: "0",
    c: "Soja",
    s: "AD3",
  },
  "raio-x",
);
assert.equal(mappedRx.area_total_ha, "120");
assert.equal(mappedRx.receita_bruta_anual_brl, "650000");
assert.equal(mappedRx.percentual_renda_agropecuaria_pct, "85");
assert.equal(mappedRx.folha_salarial_anual_brl, "42000");
assert.equal(mappedRx.perfil_produtor, "pf_produtor");
assert.equal(mappedRx.cultura_principal, "Soja");
assert.equal(mappedRx.solo, "AD3");

// 1b) Hidratação de deeplinks de alertas do Raio-X para outros módulos
assert.deepEqual(
  mapLegacyRaioXParamsToFormFields(
    { pf: "pj_rural", yr: "2027", r: "1200000", f: "80000" },
    "funrural",
  ),
  {
    perfil: "pj_rural",
    ano_referencia: "2027",
    receita_bruta_anual_brl: "1200000",
    folha_salarial_anual_brl: "80000",
  },
);
assert.deepEqual(
  mapLegacyRaioXParamsToFormFields({ tp: "pj", r: "4000000" }, "reforma-rural"),
  { tipo_pessoa: "pj", receita_bruta_anual_brl: "4000000" },
);
assert.deepEqual(mapLegacyRaioXParamsToFormFields({ a: "500" }, "terra-itr"), {
  area_total_ha: "500",
});
assert.deepEqual(mapLegacyRaioXParamsToFormFields({ c: "Milho", s: "AD4" }, "zarc"), {
  cultura: "Milho",
  solo: "AD4",
});
assert.deepEqual(
  mapLegacyRaioXParamsToFormFields(
    { a: "40", r: "300000", pr: "90", cfv: "1", crv: "0" },
    "credito-safra",
  ),
  {
    area_total_ha: "40",
    renda_bruta_anual_brl: "300000",
    pct_renda_agropecuaria: "90",
    possui_caf_ativo: true,
    possui_car_validado: false,
  },
);

// 2) applyFieldsToForm ignora chaves com seletor CSS inválido e aplica campos válidos
const controls = [
  { name: "area_total_ha", type: "text", value: "50", disabled: false },
  { name: "possui_caf_ativo", type: "checkbox", checked: false, disabled: false },
  { name: "campo_oculto", type: "text", value: "ignorar", disabled: true },
].map((c) => ({
  ...c,
  getAttribute(k) {
    return k === "name" ? this.name : null;
  },
}));
const fakeForm = {
  querySelector(sel) {
    if (sel.includes('""') || sel.includes("]]")) {
      throw new SyntaxError("Invalid selector");
    }
    const m = /^\[name="([^"]+)"\]$/.exec(sel);
    return m ? controls.find((c) => c.name === m[1]) || null : null;
  },
  querySelectorAll() {
    return controls;
  },
};

const applied = applyFieldsToForm(fakeForm, {
  area_total_ha: "120",
  possui_caf_ativo: true,
  'hostile"]': "boom",
});
assert.equal(applied, 2);
assert.equal(controls[0].value, "120");
assert.equal(controls[1].checked, true);

const collected = collectFormShareFields(fakeForm);
assert.deepEqual(collected, {
  area_total_ha: "120",
  possui_caf_ativo: "1",
});

// 3) Notas do PF vs PJ Rural ficam livres de nomes crus em snake_case
const note = humanizeErrorFields(
  "Sem dupla contagem com folha_salarial_anual_brl, " +
    "despesas_dedutiveis_anual_brl e aliquota_media_insumos_pct.",
);
assert.ok(!note.includes("folha_salarial_anual_brl"));
assert.ok(!note.includes("despesas_dedutiveis_anual_brl"));
assert.ok(!note.includes("aliquota_media_insumos_pct"));
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"


def test_wbs123_cat1_and_cat2_panels_use_reactive_shell() -> None:
    app_src = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
    for slug in (
        "raio-x",
        "zarc",
        "delta-t-clima",
        "terra-itr",
        "calendario-campo",
        "funrural",
        "reforma-rural",
        "irpf-lcdpr",
        "pf-vs-pj-rural",
        "contratos-agrarios",
    ):
        assert f'slug: "{slug}"' in app_src, f"Painel {slug} não migrado para wrapReactivePanel"
    # Jargões removidos em Cat 1 & 2
    assert "Shard ${muni.uf}" not in app_src
    assert "RFC 5545" not in app_src
    assert "Embrapa / FAO (provisório)" not in app_src

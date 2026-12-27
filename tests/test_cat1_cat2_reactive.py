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

// 1) Hidratação completa de #s= legado Raio-X v1/v2 (a, r, pr, f, pf, tp, cfv, crv, c, s)
const mapped = mapLegacyRaioXParamsToFormFields({
  m: "5107925",
  a: "120",
  r: "650000",
  pr: "85",
  f: "42000",
  pf: "pf_contribuinte_individual",
  tp: "pf",
  cfv: "1",
  crv: "0",
  c: "Soja",
  s: "AD3",
});
assert.equal(mapped.area_total_ha, "120");
assert.equal(mapped.receita_bruta_anual_brl, "650000");
assert.equal(mapped.percentual_receita_agropecuaria, "85");
assert.equal(mapped.folha_salarial_anual_brl, "42000");
assert.equal(mapped.perfil_funrural, "pf_contribuinte_individual");
assert.equal(mapped.tipo_pessoa, "pf");
assert.equal(mapped.possui_caf_ativo, true);
assert.equal(mapped.possui_car_validado, false);
assert.equal(mapped.cultura_principal, "Soja");
assert.equal(mapped.solo_ad, "AD3");

// 2) applyFieldsToForm e collectFormShareFields respeitam campos desabilitados e checkboxes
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
});
assert.equal(applied, 2);
assert.equal(controls[0].value, "120");
assert.equal(controls[1].checked, true);

const collected = collectFormShareFields(fakeForm);
assert.deepEqual(collected, {
  area_total_ha: "120",
  possui_caf_ativo: "1",
});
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

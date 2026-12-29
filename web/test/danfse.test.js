import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { inflateSync } from "node:zlib";

import { DOMParser } from "@xmldom/xmldom";

import { chaveDe, cnpjCpf, data, dataHora, gerarDanfse, moeda } from "../src/danfse.js";
import { lerEvento, resumir, tipo } from "../src/xml.js";

const ler = (nome) => new DOMParser().parseFromString(readFileSync(new URL(`exemplos/${nome}`, import.meta.url), "utf8"), "text/xml");
const LOGO = readFileSync(new URL("../../recursos/logo_nfse.png", import.meta.url));
const MUNICIPIOS = { 4205407: "Florianópolis", 3106200: "Belo Horizonte" };

test("formatação igual à do app desktop", () => {
  assert.equal(cnpjCpf("11444777000161"), "11.444.777/0001-61");
  assert.equal(cnpjCpf("12345678909"), "123.456.789-09");
  assert.equal(cnpjCpf("12ABC34501DE35"), "12.ABC.345/01DE-35");
  assert.equal(moeda("1500.00"), "R$ 1.500,00");
  assert.equal(moeda("1234567.5"), "R$ 1.234.567,50");
  assert.equal(moeda("0"), "R$ 0,00");
  assert.equal(data("2026-09-01"), "01/09/2026");
  assert.equal(dataHora("2026-09-02T07:50:41-03:00"), "02/09/2026 07:50:41");
});

test("lê NFS-e e evento", () => {
  const nfse = ler("exemplo_nfse.xml");
  assert.equal(tipo(nfse), "NFSe");
  const r = resumir(nfse);
  assert.equal(r.numero, "42");
  assert.equal(r.tomador, "CLIENTE EXEMPLO SERVICOS LTDA");
  assert.equal(r.valor, "1500.00");
  assert.equal(chaveDe(nfse), "42054072211222333000181000000000004226100000000017");
  const ev = lerEvento(ler("exemplo_evento_cancelamento.xml"));
  assert.deepEqual([ev.chave, ev.tipo, ev.marca], [r.chave, "101101", "CANCELADA"]);
});

test("gera PDF de uma página, com e sem marca d'água", () => {
  for (const marca of ["", "CANCELADA", "SUBSTITUÍDA"]) {
    const pdf = gerarDanfse(ler("exemplo_nfse.xml"), { logo: LOGO, municipios: MUNICIPIOS, marca });
    const cabeca = Buffer.from(pdf.slice(0, 5)).toString();
    assert.equal(cabeca, "%PDF-");
    const texto = Buffer.from(pdf).toString("latin1");
    assert.equal((texto.match(/\/Type \/Page\b/g) || []).length, 1, "página única (NT 008)");
  }
});

test("recusa XML que não é NFS-e", () => {
  assert.throws(() => gerarDanfse(ler("exemplo_evento_cancelamento.xml")), /não é de uma NFS-e/);
});

/** Textos desenhados no PDF: abre os blocos comprimidos e lê os comandos Tj. */
function textosDe(xmlDoc, opcoes = {}) {
  const pdf = Buffer.from(gerarDanfse(xmlDoc, { logo: LOGO, municipios: MUNICIPIOS, ...opcoes }));
  const vistos = [];
  for (let i = pdf.indexOf("stream\n"); i !== -1; i = pdf.indexOf("stream\n", i + 1)) {
    let conteudo;
    try { conteudo = inflateSync(pdf.subarray(i + 7)).toString("latin1"); } catch { continue; }      // imagem ou "endstream"
    for (const [, texto] of conteudo.matchAll(/\(((?:\\.|[^\\)])*)\) Tj/g)) vistos.push(texto.replace(/\\(.)/g, "$1"));
  }
  return vistos;
}

test("leiaute 1.02: CNPJ com letras e campos que mudaram de lugar", () => {
  const doc = ler("exemplo_nfse_102.xml");
  const r = resumir(doc);
  assert.equal(r.prestadorDoc, "12ABC34501DE35");
  assert.equal(r.chave, "42054072212ABC34501DE3500000000000432612000017K9P8");
  assert.match(r.descricao, /^Consultoria em implantação/);
  const t = textosDe(doc);
  for (const esperado of [r.chave, "12.ABC.345/01DE-35", "AB.12C.D34/0001-84", "NFS-e regular", "XY.ZW9.876/0001-38",
    "000 / 000001", "100301 / 4205407 / Florianópolis / SC", "R$ 200,00", "R$ 184,00", "R$ 1.816,00"]) {
    assert.ok(t.includes(esperado), esperado);
  }
});

test("leiaute 1.02: destinatário igual ao tomador", () => {
  const xml = readFileSync(new URL("exemplos/exemplo_nfse_102.xml", import.meta.url), "utf8")
    .replace(/<indDest>1<\/indDest><dest>.*?<\/dest>/s, "<indDest>0</indDest>");
  const t = textosDe(new DOMParser().parseFromString(xml, "text/xml"));
  assert.ok(t.includes("O DESTINATÁRIO É O PRÓPRIO TOMADOR/ADQUIRENTE DA OPERAÇÃO"));
});

// ------------------------------------------------------------------ NT 008 v1.03 (DANFSe v2.1)
const bruto = readFileSync(new URL("exemplos/exemplo_nfse.xml", import.meta.url), "utf8");
const como = (xml) => new DOMParser().parseFromString(xml, "text/xml");
/** Acrescenta um fragmento antes da tag de fechamento (serve para campos que o XSD ainda não traz). */
const inclui = (xml, fecho, fragmento) => {
  assert.ok(xml.includes(fecho), fecho);
  return xml.replace(fecho, () => fragmento + fecho);
};
/** O texto desenhado logo depois do rótulo. */
const valorDe = (textos, rotulo) => textos[textos.indexOf(rotulo) + 1];
const TOTAL_NF = "Valor Líquido da NFS-e + IBS/CBS";

test("v2.1: cabeçalho, Simples sem os campos novos e totais", () => {
  const t = textosDe(como(bruto));
  assert.ok(t.includes("DANFSe v2.1") && t.includes("SIMPLES NACIONAL"));
  assert.equal(valorDe(t, "Receita Bruta no Simples Nacional"), "-");
  assert.equal(valorDe(t, "Reg. Apur. Tributária pelo SN para IBS/CBS"), "-");
  assert.ok(!t.includes("Alíq. Total do IBS no Simples Nacional"), "linha sem dado nenhum");
  assert.ok(!t.includes("Código da Atividade do Simples Nacional"));
  assert.ok(t.includes("Alíquota no Simples Nacional: 6,00 %"));
  assert.equal(valorDe(t, TOTAL_NF), "R$ 1.500,00", "sem IBSCBS repete o líquido");
});

test("v2.1: campos da NT 009 no bloco Simples Nacional", () => {
  let xml = inclui(bruto, "</regTrib>", "<regApIBSCBSSN>2</regApIBSCBSSN>");
  xml = inclui(xml, "</cServ>", "<cAtvSN>09</cAtvSN>");
  xml = inclui(xml, "<DPS ", "<IBSCBS><valores><vReceitaBrutaSN>1480.00</vReceitaBrutaSN></valores><totCIBS><gTribSN>"
    + "<pIBSSN>0.25</pIBSSN><vIBSSN>3.70</vIBSSN><pCBSSN>1.23</pCBSSN><vCBSSN>18.20</vCBSSN></gTribSN></totCIBS></IBSCBS>");
  const t = textosDe(como(xml));
  assert.match(valorDe(t, "Reg. Apur. Tributária pelo SN para IBS/CBS"), /^CBS apurada pelo SN/);
  assert.match(valorDe(t, "Código da Atividade do Simples Nacional"), /Sujeitos ao Fator/);
  for (const v of ["R$ 1.480,00", "0,25 %", "R$ 3,70", "1,23 %", "R$ 18,20"]) assert.ok(t.includes(v), v);
});

test("v2.1: não optante não tem o bloco Simples Nacional", () => {
  const t = textosDe(como(bruto.replace("<opSimpNac>3</opSimpNac>", "<opSimpNac>1</opSimpNac>")));
  assert.ok(!t.includes("SIMPLES NACIONAL") && !t.includes("Receita Bruta no Simples Nacional"));
  const pendente = textosDe(como(bruto.replace("<opSimpNac>3</opSimpNac>", "<opSimpNac>4</opSimpNac>")));
  assert.ok(pendente.includes("Optante Pendente"));
});

test("v2.1: PIS/COFINS retidos e ajustes da base de cálculo", () => {
  for (const [tipo, retidas, pis] of [["1", "R$ 69,75", "R$ 0,00"], ["3", "R$ 15,00", "R$ 9,75"]]) {
    const xml = bruto.replace("<tpRetPisCofins>0</tpRetPisCofins></piscofins>",
      `<vPis>9.75</vPis><vCofins>45.00</vCofins><tpRetPisCofins>${tipo}</tpRetPisCofins></piscofins><vRetCSLL>15.00</vRetCSLL>`);
    const t = textosDe(como(xml));
    assert.equal(valorDe(t, "Contribuições Sociais - Retidas"), retidas);
    assert.equal(valorDe(t, "PIS - Débito Apuração Própria"), pis);
  }
  let xml = inclui(bruto, "<trib>", "<vAjusteBC><vAjusteBCISSQN>30.00</vAjusteBCISSQN><vAjusteBCIBSCBSComExt>-500.00</vAjusteBCIBSCBSComExt></vAjusteBC>");
  xml = inclui(xml, "<vLiq>", "<vCalcAjusteBCISSQN>12.34</vCalcAjusteBCISSQN><vISSQN>30.00</vISSQN>");
  const t = textosDe(como(xml));
  assert.equal(valorDe(t, "Total de Ajustes (Deduções/Reduções)"), "R$ 42,34");
  assert.equal(valorDe(t, "Ajustes da Base de Cálculo"), "R$ 470,00", "30 (ISSQN) - 500, sem o sinal");
});

test("v2.1: informações complementares de obra e imóvel", () => {
  let xml = inclui(bruto, "<infoCompl>", "<obra><inscImobFisc>IMOB-1</inscImobFisc><end><CEP>88010000</CEP></end></obra>");
  xml = inclui(xml, "</infDPS>", "<IBSCBS><imovel><gUnidImob><cCIB>CIB00001</cCIB></gUnidImob><gUnidImob>"
    + "<inscImobFisc>IMOB-2</inscImobFisc><cCIB>CIB00002</cCIB></gUnidImob></imovel></IBSCBS>");
  const t = textosDe(como(xml)).join(" ");
  for (const v of ["Inf. Obra - CEP: 88.010-000", "Inf. Imóvel - CIB: CIB00001, CIB00002", "Insc. Imob.: IMOB-1, IMOB-2"]) {
    assert.ok(t.includes(v), v);
  }
});

test("v2.1: página cheia não perde campos nem invade o canhoto", () => {
  const pessoa = "<CNPJ>11444777000161</CNPJ><xNome>TERCEIRO EXEMPLO</xNome><end><endNac><cMun>4205407</cMun>"
    + "<CEP>88010000</CEP></endNac><xLgr>RUA DE TESTE</xLgr><nro>7</nro><xBairro>CENTRO</xBairro></end>";
  let xml = inclui(bruto, "</infDPS>", `<dest>${pessoa}</dest><interm>${pessoa}</interm>`);
  xml = inclui(xml, "</regTrib>", "<regApIBSCBSSN>1</regApIBSCBSSN>");
  xml = inclui(xml, "</cServ>", "<cAtvSN>7</cAtvSN>");
  xml = inclui(xml, "<trib>", "<vDescCondIncond><vDescIncond>10.00</vDescIncond></vDescCondIncond>");
  xml = inclui(xml, "<DPS ", "<IBSCBS><totCIBS><gTribSN><pCBSSN>1.23</pCBSSN><vCBSSN>18.20</vCBSSN></gTribSN></totCIBS></IBSCBS>");
  xml = inclui(xml, "</infoCompl>", "<xPed>PED-77</xPed><gItemPed><xItemPed>ITEM-9</xItemPed></gItemPed>");
  xml = xml.replace("<regEspTrib>0</regEspTrib>", "<regEspTrib>6</regEspTrib>")
    .replace(/<xDescServ>.*?<\/xDescServ>/s, `<xDescServ>${"Gestão de projeto de exemplo. ".repeat(60)}</xDescServ>`)
    .replace(/<xInfComp>.*?<\/xInfComp>/s, `<xInfComp>${"Observação contratual de exemplo. ".repeat(60)}</xInfComp>`);
  xml = inclui(xml, "<DPS ", "<xOutInf>AVISO DO MUNICIPIO</xOutInf>");
  for (const canhoto of [true, false]) {
    const t = textosDe(como(xml), { canhoto });
    const tudo = t.join(" ");
    for (const v of ["Núm. Ped.: PED-77", "Item Ped.: ITEM-9", "Inf. A. T. Mun.: AVISO DO MUNICIPIO",
      "Alíquota no Simples Nacional: 6,00 %", "Observação contratual"]) assert.ok(tudo.includes(v), v);
    assert.ok(t.some((s) => s.endsWith("...")), "xInfComp e descrição abreviados");
    const pdf = gerarDanfse(como(xml), { municipios: MUNICIPIOS, canhoto });
    assert.equal((Buffer.from(pdf).toString("latin1").match(/\/Type \/Page\b/g) || []).length, 1);
  }
});

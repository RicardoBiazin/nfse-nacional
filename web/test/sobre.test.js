// Pagina de apresentacao /sobre/ (unica parte indexavel do site).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const ler = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const html = ler("../public/sobre/index.html");

test("/sobre/: SEO basico", () => {
  const titulo = /<title>([^<]+)<\/title>/.exec(html)[1];
  assert.ok(titulo.length <= 60, `title com ${titulo.length} caracteres`);
  assert.match(titulo, /NFS-e Nacional/);
  const desc = /<meta name="description" content="([^"]+)">/.exec(html)[1];
  assert.ok(desc.length >= 140 && desc.length <= 160, `description com ${desc.length} caracteres`);
  assert.match(html, /<html lang="pt-BR">/);
  assert.match(html, /<link rel="canonical" href="https:\/\/nfse\.biazin\.com\.br\/sobre\/">/);
  assert.match(html, /<meta property="og:title"/);
  assert.equal((html.match(/<h1[ >]/g) ?? []).length, 1);
  assert.doesNotMatch(html, /noindex/);
  assert.match(html, /<a class="botao primario" href="\/">Abrir o DANFSe no navegador<\/a>/);
});

test("/sobre/: JSON-LD valido (WebApplication + FAQPage) e igual ao FAQ visivel", () => {
  const blocos = [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)];
  assert.equal(blocos.length, 1);
  const tipos = JSON.parse(blocos[0][1])["@graph"];
  const faq = tipos.find((t) => t["@type"] === "FAQPage");
  assert.ok(tipos.some((t) => t["@type"] === "WebApplication"));
  const visiveis = [...html.matchAll(/<summary>([^<]+)<\/summary>/g)].map((m) => m[1]);
  assert.deepEqual(faq.mainEntity.map((q) => q.name), visiveis);
});

test("/sobre/: respeita a CSP (sem script executavel nem estilo embutido)", () => {
  assert.doesNotMatch(html, /<script(?! type="application\/ld\+json"| defer src="https:\/\/static\.cloudflareinsights\.com\/beacon\.min\.js")/);
  assert.doesNotMatch(html, /<style|style="/);
  assert.doesNotMatch(html, / on\w+="/);
  for (const m of html.matchAll(/(?:href|src)="(\/[^"]*)"/g)) {
    assert.ok(m[1] === "/" || m[1].startsWith("/sobre/"), `recurso fora de /sobre/ passa pelo portao: ${m[1]}`);
  }
});

test("robots.txt e sitemap.xml", () => {
  const robots = ler("../public/robots.txt");
  assert.match(robots, /^Allow: \/sobre\/$/m);
  assert.match(robots, /^Disallow: \/$/m);
  assert.match(robots, /^Sitemap: https:\/\/nfse\.biazin\.com\.br\/sitemap\.xml$/m);
  const locs = [...ler("../public/sitemap.xml").matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1]);
  assert.deepEqual(locs, ["https://nfse.biazin.com.br/sobre/"]);
});

// Cloudflare Web Analytics (sem cookie): unico script externo permitido, e a CSP do netlify.toml o libera.
const BEACON = /<script defer src="https:\/\/static\.cloudflareinsights\.com\/beacon\.min\.js" data-cf-beacon='\{"token": "[0-9a-f]{32}"\}'><\/script>/g;

test("beacon do Cloudflare Web Analytics em todas as paginas publicas, e nenhum outro script externo", () => {
  const paginas = { "index.html": ler("../index.html"), "public/sobre/index.html": html };
  const tokens = new Set();
  for (const [nome, pagina] of Object.entries(paginas)) {
    const beacons = pagina.match(BEACON) ?? [];
    assert.equal(beacons.length, 1, `${nome}: esperado 1 beacon`);
    tokens.add(/"token": "([0-9a-f]{32})"/.exec(beacons[0])[1]);
    const externos = [...pagina.matchAll(/<script[^>]*\ssrc="(https?:)?\/\/([^"\/]+)/g)].map((m) => m[2]);
    assert.deepEqual(externos, ["static.cloudflareinsights.com"], `${nome}: script externo inesperado`);
  }
  assert.equal(tokens.size, 1, "as paginas usam tokens diferentes");
});

test("CSP do netlify.toml libera o beacon e nada alem dele", () => {
  const toml = ler("../netlify.toml");
  const csp = /Content-Security-Policy = "([^"]+)"/.exec(toml)[1];
  assert.match(csp, /script-src 'self' https:\/\/static\.cloudflareinsights\.com(;|$)/);
  assert.match(csp, /connect-src 'self' https:\/\/cloudflareinsights\.com(;|$)/);
  assert.match(csp, /default-src 'self'/);
  assert.doesNotMatch(csp, /unsafe-inline|unsafe-eval/);
  const hosts = [...csp.matchAll(/https?:\/\/[^\s;]+/g)].map((m) => m[0]).sort();
  assert.deepEqual(hosts, ["https://cloudflareinsights.com", "https://static.cloudflareinsights.com"]);
});

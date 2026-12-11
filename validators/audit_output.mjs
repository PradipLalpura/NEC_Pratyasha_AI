#!/usr/bin/env node
/**
 * Pratyasha AI Output Auditor (Anti-AI-Slop Scorer + Indian-Aware Fact Diff)
 *
 * Combines structural burstiness/lexical scoring, banned-phrase checks, and
 * numerical fact preservation extended for Indian lakh/crore/INR formatting.
 *
 * Usage:
 *   node validators/audit_output.mjs <file.md>
 *   echo '{"text":"...", "baseline":"..."}' | node validators/audit_output.mjs --json
 */

import { readFileSync } from "node:fs";

const TIER1_WORDS = [
  "delve", "delves", "delving", "tapestry", "testament", "underscore",
  "underscores", "underscoring", "leverage", "leverages", "leveraging",
  "multifaceted", "realm", "interplay", "seamless", "seamlessly", "groundbreaking",
];

const TIER2_WORDS = [
  "crucial", "pivotal", "vibrant", "robust", "foster", "fosters", "fostering",
  "enhance", "enhances", "enhancing", "showcase", "showcases", "notably",
  "moreover", "furthermore", "garner", "bolster", "utilize", "utilizes",
  "reshaping", "poised", "thrive", "thrives",
];

const PHRASE_TELLS = [
  "it's worth noting", "it is worth noting", "it is important to note",
  "in today's", "rapidly evolving", "the future looks bright",
  "in conclusion", "cutting-edge", "walks of life", "push the boundaries",
];

const REGEX_BANNED_WORDS = [
  "delve", "tapestry", "testament", "underscore", "underscores", "pivotal",
  "intricate", "intricacies", "meticulous", "meticulously", "garner", "garners",
  "vibrant", "bolster", "bolstered", "enduring", "interplay", "crucial",
  "valuable", "exemplify", "exemplifies", "renowned", "groundbreaking", "boast",
  "boasts", "nestled", "realm", "embark", "leverage", "leveraging", "elevate",
  "unlock", "unleash", "robust", "seamless", "seamlessly", "holistic",
  "myriad", "plethora", "cornerstone", "beacon", "paradigm", "synergy",
  "showcasing", "fostering", "additionally", "moreover", "furthermore", "notably",
];

const PHRASE_PATTERNS = [
  ["em dash", /—/g, "replace with comma, colon, or period"],
  ["fake significance", /\b(stands?|serves?) as (a )?(testament|reminder|symbol)\b/gi, "state concrete fact"],
  ["fake significance", /\bmarks? a (pivotal|defining|significant) (moment|point)\b/gi, "remove editorializing"],
  ["fake significance", /\b(plays?|played) an? (vital|crucial|pivotal|key|important) role\b/gi, "name exact contribution"],
  ["fake significance", /\b(indelible mark|setting the stage|turning point|evolving landscape|deeply rooted)\b/gi, "drop legacy framing"],
  ["negative parallelism", /\bnot just\b[^.?!]*\bbut\b/gi, "state positive claim directly"],
  ["negative parallelism", /\bnot only\b[^.?!]*\bbut\b/gi, "state positive claim directly"],
  ["negative parallelism", /\bit'?s not\b[^.?!]*,\s*it'?s\b/gi, "state claim directly"],
  ["negative parallelism", /\bmore than just\b/gi, "state exact scope"],
  ["promo tone", /\b(cutting-edge|world-class|state-of-the-art|best-in-class|next-generation|game-changer|revolutionary)\b/gi, "use measurable capability"],
  ["promo tone", /\bcommitment to\b|\bdedication to\b|\bpassionate about\b|\bwe'?re excited to\b/gi, "write plainly"],
  ["copula avoidance", /\b(serves|stands|functions) as\b/gi, "use is/are/has"],
  ["weasel attribution", /\b(experts?|studies|researchers?|observers?|critics?|sources?) (say|show|argue|note|suggest|have cited|have noted)\b/gi, "name exact source"],
  ["weasel attribution", /\bit is (widely )?(believed|considered|known|thought)\b/gi, "name exact source"],
  ["hollow conclusion", /^(\s*#*\s*)?(in conclusion|overall|ultimately|in summary)\b/gim, "end on last concrete fact"],
  ["formula section", /\bdespite (its|these|the)\b[^.?!]*\bchallenges?\b/gi, "state exact risk"],
  ["filler phrase", /\b(in today'?s (world|fast-paced world)|when it comes to|it'?s (important|worth) (to note|noting)|needless to say|in the heart of)\b/gi, "cut filler"],
  ["copy-paste artifact", /\b(oaicite|contentReference|oai_citation|turn0search0|grok_card|attached_file)\b/gi, "strip model markup"],
];

const ANCHORS = { covHuman: 0.66, ttrLow: 0.3, ttrHigh: 0.72, repMax: 0.18, vocabMax: 0.035 };
const WEIGHTS = { burstiness: 0.28, diversity: 0.18, repetition: 0.14, lexical: 0.4 };

function stripMarked(text, { ignoreCode = true, ignoreQuotes = true } = {}) {
  let out = String(text || "");
  if (ignoreCode) {
    out = out.replace(/```[\s\S]*?```/g, " ");
    out = out.replace(/`[^`\n]*`/g, " ");
    out = out.replace(/^( {4,}|\t).*$/gm, " ");
  }
  if (ignoreQuotes) out = out.replace(/^\s*>.*$/gm, " ");
  return out;
}

function wordTokens(text) {
  return text.toLowerCase().match(/[a-z0-9][a-z0-9']*/g) || [];
}

function splitSentences(text) {
  return text.replace(/\s+/g, " ").trim().split(/(?<=[.!?])\s+/).map((s) => s.trim()).filter((s) => wordTokens(s).length > 0);
}

function mean(xs) { return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0; }
function stdev(xs) {
  if (xs.length < 2) return 0;
  const m = mean(xs);
  return Math.sqrt(xs.reduce((a, b) => a + (b - m) * (b - m), 0) / xs.length);
}
function clamp(x, lo, hi) { return Math.max(lo, Math.min(hi, x)); }
function round(x, places) { const f = 10 ** places; return Math.round(x * f) / f; }

function mattr(tokens, window = 50) {
  if (!tokens.length) return 0;
  if (tokens.length <= window) return new Set(tokens).size / tokens.length;
  let sum = 0; let n = 0;
  for (let i = 0; i + window <= tokens.length; i++) {
    sum += new Set(tokens.slice(i, i + window)).size / window;
    n++;
  }
  return sum / n;
}

function trigramRepetition(tokens) {
  if (tokens.length < 3) return 0;
  const grams = [];
  for (let i = 0; i + 3 <= tokens.length; i++) grams.push(`${tokens[i]} ${tokens[i + 1]} ${tokens[i + 2]}`);
  return 1 - new Set(grams).size / grams.length;
}

function lexicalTells(text, tokens) {
  const lower = text.toLowerCase();
  const t1 = new Set(TIER1_WORDS);
  const t2 = new Set(TIER2_WORDS);
  let tier1 = 0; let tier2 = 0; let phrases = 0;
  for (const t of tokens) {
    if (t1.has(t)) tier1++;
    else if (t2.has(t)) tier2++;
  }
  for (const p of PHRASE_TELLS) {
    let idx = lower.indexOf(p);
    while (idx !== -1) {
      phrases++;
      idx = lower.indexOf(p, idx + p.length);
    }
  }
  const weighted = tier1 * 1.0 + tier2 * 0.6 + phrases * 1.0;
  return { tier1, tier2, phrases, density: tokens.length ? weighted / tokens.length : 0 };
}

function verdictLabel(score) {
  if (score <= 20) return "Pristine";
  if (score <= 40) return "Mostly human";
  if (score <= 60) return "Mixed";
  if (score <= 80) return "AI-leaning";
  return "Pure AI smell";
}

function scanRegexTells(prose) {
  const findings = [];
  const wordRegex = new RegExp(`\\b(${REGEX_BANNED_WORDS.join("|")})\\b`, "gi");
  const lines = prose.split(/\r?\n/);
  lines.forEach((line, i) => {
    for (const m of line.matchAll(wordRegex)) {
      findings.push({ line: i + 1, type: "banned word", match: m[0], suggestion: "replace with plain word" });
    }
    for (const [type, rx, suggestion] of PHRASE_PATTERNS) {
      const cleanRx = new RegExp(rx.source, rx.flags.replace("m", "") + (rx.flags.includes("g") ? "" : "g"));
      for (const m of line.matchAll(cleanRx)) {
        findings.push({ line: i + 1, type, match: m[0], suggestion });
      }
    }
  });
  return findings;
}

// --- Extended Fact Preservation (supports Western + Indian Lakh/Crore numbers) ---
const MONTHS = { january: "01", february: "02", march: "03", april: "04", may: "05", june: "06", july: "07", august: "08", september: "09", october: "10", november: "11", december: "12" };
const MONTH_NAMES = Object.keys(MONTHS).join("|");
const ACRONYM_STOPWORDS = new Set(["OK", "TODO", "FIXME", "NOTE", "TIP", "WARNING", "IMPORTANT", "CAUTION", "AND", "OR", "NOT", "THE", "FOR", "YES", "NO"]);
const KINDS = ["urls", "dates", "percentages", "currencies", "versions", "numbers", "acronyms"];

function harvest(state, re, normalize) {
  const found = [];
  state.text = state.text.replace(re, (...args) => {
    const match = args[0];
    const value = normalize(...args);
    if (value !== null) found.push(value);
    return " ".repeat(match.length);
  });
  return found;
}

export function extractFacts(rawText) {
  const state = { text: String(rawText || "") };
  const urls = harvest(state, /https?:\/\/[^\s<>[\]"'`]+/g, (m) => m.replace(/[.,;:!?]+$/, ""));
  const dates = harvest(
    state,
    new RegExp(`\\b\\d{4}-\\d{2}-\\d{2}\\b|\\b(?:${MONTH_NAMES})\\s+\\d{1,2},?\\s+\\d{4}\\b|\\b\\d{1,2}\\s+(?:${MONTH_NAMES})\\s+\\d{4}\\b`, "gi"),
    (m) => m.toLowerCase().replace(/,/g, " ").replace(/\s+/g, " ").trim()
  );
  const percentages = harvest(state, /\b\d+(?:\.\d+)?\s?%/g, (m) => m.replace(/\s+/g, ""));
  // Capture Indian INR (₹) / USD ($) amounts with Lakh / Cr / B / M / K suffixes intact
  const currencies = harvest(
    state,
    /(?:₹|\$|Rs\.?\s*)\d+(?:,\d+)*(?:\.\d+)?(?:\s*(?:Lakh|Lakhs|Cr|Crore|Crores|B|M|K|T))?/gi,
    (m) => m.replace(/,/g, "").replace(/\s+/g, "").toLowerCase()
  );
  const versions = harvest(state, /\bv\d+(?:\.\d+)+\b|\b\d+(?:\.\d+){2,}\b/gi, (m) => m.replace(/^v/i, ""));
  // Supports both Indian (1,32,133 / 1,45,880) and Western (1,000,000) comma groupings
  const numbers = harvest(
    state,
    /\b\d{1,2}(?:,\d{2})*,\d{3}(?:\.\d+)?\b|\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b|\b\d+(?:\.\d+)?\b/g,
    (m) => m.replace(/,/g, "")
  );
  const acronyms = harvest(state, /\b[A-Z][A-Z0-9]+\b/g, (m) => (ACRONYM_STOPWORDS.has(m) ? null : m));
  return {
    urls: [...new Set(urls)].sort(),
    dates: [...new Set(dates)].sort(),
    percentages: [...new Set(percentages)].sort(),
    currencies: [...new Set(currencies)].sort(),
    versions: [...new Set(versions)].sort(),
    numbers: [...new Set(numbers)].sort(),
    acronyms: [...new Set(acronyms)].sort(),
  };
}

export function diffFacts(beforeText, afterText) {
  const before = extractFacts(beforeText);
  const after = extractFacts(afterText);
  const lost = [];
  for (const kind of KINDS) {
    const present = new Set(after[kind]);
    if (kind === "versions") after.numbers.forEach((v) => present.add(v));
    if (kind === "numbers") after.versions.forEach((v) => present.add(v));
    for (const val of before[kind]) {
      if (!present.has(val)) lost.push({ kind, value: val });
    }
  }
  return { ok: lost.length === 0, lost };
}

export function auditProse(rawText, baselineText = null) {
  const prose = stripMarked(rawText, { ignoreCode: true, ignoreQuotes: true });
  const sentences = splitSentences(prose);
  const tokens = wordTokens(prose);
  const lengths = sentences.map((s) => wordTokens(s).length);
  const meanLen = mean(lengths);
  const cov = meanLen === 0 ? 0 : stdev(lengths) / meanLen;
  const mattrVal = mattr(tokens);
  const trigrams = trigramRepetition(tokens);
  const lex = lexicalTells(prose, tokens);

  const empty = !tokens.length;
  const sBurst = empty ? 0 : clamp((ANCHORS.covHuman - cov) / ANCHORS.covHuman, 0, 1);
  const sDiv = empty ? 0 : clamp((ANCHORS.ttrHigh - mattrVal) / (ANCHORS.ttrHigh - ANCHORS.ttrLow), 0, 1);
  const sRep = empty ? 0 : clamp(trigrams / ANCHORS.repMax, 0, 1);
  const sLex = empty ? 0 : clamp(lex.density / ANCHORS.vocabMax, 0, 1);

  const score = Math.round(100 * (sBurst * WEIGHTS.burstiness + sDiv * WEIGHTS.diversity + sRep * WEIGHTS.repetition + sLex * WEIGHTS.lexical));
  const tells = scanRegexTells(prose);
  const factCheck = baselineText !== null ? diffFacts(baselineText, rawText) : { ok: true, lost: [] };

  return {
    score,
    verdict: empty ? "No text" : verdictLabel(score),
    word_count: tokens.length,
    sentence_count: sentences.length,
    burstiness_cov: round(cov, 3),
    mattr: round(mattrVal, 3),
    tell_count: tells.length,
    tells: tells.slice(0, 25),
    facts_preserved: factCheck.ok,
    lost_facts: factCheck.lost,
  };
}

// CLI execution when invoked directly
const isMain = process.argv[1] && import.meta.url.endsWith(process.argv[1].replace(/\\/g, "/").split("/").pop());
if (isMain) {
  const args = process.argv.slice(2);
  if (args.includes("--json")) {
    const payload = JSON.parse(readFileSync(0, "utf8"));
    const result = auditProse(payload.text || "", payload.baseline ?? null);
    console.log(JSON.stringify(result));
    process.exit(0);
  }
  const files = args.filter((a) => !a.startsWith("--"));
  if (!files.length) {
    const stdinText = readFileSync(0, "utf8");
    console.log(JSON.stringify(auditProse(stdinText), null, 2));
    process.exit(0);
  }
  let anyFail = false;
  for (const f of files) {
    const res = auditProse(readFileSync(f, "utf8"));
    console.log(`${f}: score=${res.score}/100 (${res.verdict}), tells=${res.tell_count}, words=${res.word_count}`);
    if (res.tell_count > 0 || res.score > 40) anyFail = true;
  }
  process.exit(anyFail ? 1 : 0);
}

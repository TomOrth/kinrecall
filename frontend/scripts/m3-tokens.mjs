/**
 * Generate the Material 3 system tokens from seeds.
 *
 * Material 3 is a specification, not a library. The roles below are the
 * spec's own names, so every value in `src/m3-tokens.css` can be checked
 * against the M3 colour, type, shape and motion tables rather than guessed.
 *
 *   node scripts/m3-tokens.mjs
 *
 * Colour comes from Material Color Utilities, which is the same HCT engine
 * Material Theme Builder uses. Chromatic roles come from a tonal spot scheme
 * per seed. Neutral surfaces use the documented tone table, which is stable
 * across library versions and is what the surface-container roles mean.
 *
 * The four route hues and the evidence highlight are extended colour roles.
 * M3 allows a product to define its own roles alongside the core set, so each
 * one gets a tonal palette from its own seed and the same container and
 * on-container pair the core roles use.
 */

import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

import {
  TonalPalette,
  argbFromHex,
  hexFromArgb,
  themeFromSourceColor,
} from "@material/material-color-utilities";

const here = dirname(fileURLToPath(import.meta.url));
const target = join(here, "..", "src", "m3-tokens.css");

/** The clinic's green. Everything chromatic is tinted by it. */
const SEEDS = {
  primary: "#2c5a4d",
  reconcile: "#2a4c78",
  review: "#8d5210",
  missing: "#573c86",
  attention: "#f2c200",
};

const theme = themeFromSourceColor(argbFromHex(SEEDS.primary));
const neutral = theme.palettes.neutral;
const neutralVariant = theme.palettes.neutralVariant;

const tone = (palette, value) => hexFromArgb(palette.tone(value));
const palette = (seed) => TonalPalette.fromInt(argbFromHex(seed));

const chromatic = {
  primary: theme.palettes.primary,
  secondary: theme.palettes.secondary,
  tertiary: theme.palettes.tertiary,
  error: theme.palettes.error,
};

const extended = {
  reconcile: palette(SEEDS.reconcile),
  review: palette(SEEDS.review),
  missing: palette(SEEDS.missing),
  attention: palette(SEEDS.attention),
};

/** One core colour role, in the light scheme the app ships. */
function coreRole(name, tonal) {
  const container = name === "surface" ? "" : `${name}-container`;
  return [
    `  --md-sys-color-${name}: ${tone(tonal, 40)};`,
    `  --md-sys-color-on-${name}: ${tone(tonal, 100)};`,
    `  --md-sys-color-${container}: ${tone(tonal, 90)};`,
    `  --md-sys-color-on-${container}: ${tone(tonal, 10)};`,
  ].join("\n");
}

/**
 * An extended role. `-40` is the strong tone for text and borders, the
 * container pair is the quiet fill, and `-80` is the tone a dark scheme
 * would use, kept so the pair is complete.
 */
function extendedRole(name, tonal) {
  return [
    `  --md-sys-color-${name}: ${tone(tonal, 40)};`,
    `  --md-sys-color-${name}-container: ${tone(tonal, 90)};`,
    `  --md-sys-color-on-${name}-container: ${tone(tonal, 10)};`,
    `  --md-sys-color-${name}-fixed: ${tone(tonal, 80)};`,
  ].join("\n");
}

const surfaces = [
  ["surface", neutral, 98],
  ["surface-dim", neutral, 87],
  ["surface-bright", neutral, 98],
  ["surface-container-lowest", neutral, 100],
  ["surface-container-low", neutral, 96],
  ["surface-container", neutral, 94],
  ["surface-container-high", neutral, 92],
  ["surface-container-highest", neutral, 90],
  ["on-surface", neutral, 10],
  ["on-surface-variant", neutralVariant, 30],
  ["outline", neutralVariant, 50],
  ["outline-variant", neutralVariant, 80],
  ["inverse-surface", neutral, 20],
  ["inverse-on-surface", neutral, 95],
  ["inverse-primary", chromatic.primary, 80],
  ["scrim", neutral, 0],
];

/** The M3 type scale. Roles, sizes, line heights, tracking, weight. */
const TYPE_SCALE = [
  ["display", "large", 57, 64, -0.25, 400],
  ["display", "medium", 45, 52, 0, 400],
  ["display", "small", 36, 44, 0, 400],
  ["headline", "large", 32, 40, 0, 400],
  ["headline", "medium", 28, 36, 0, 400],
  ["headline", "small", 24, 32, 0, 400],
  ["title", "large", 22, 28, 0, 500],
  ["title", "medium", 16, 24, 0.15, 500],
  ["title", "small", 14, 20, 0.1, 500],
  ["body", "large", 16, 24, 0.5, 400],
  ["body", "medium", 14, 20, 0.25, 400],
  ["body", "small", 12, 16, 0.4, 400],
  ["label", "large", 14, 20, 0.1, 500],
  ["label", "medium", 12, 16, 0.5, 500],
];

const SHAPE_SCALE = [
  ["none", 0],
  ["extra-small", 4],
  ["small", 8],
  ["medium", 12],
  ["large", 16],
  ["extra-large", 28],
  ["full", 9999],
];

const STATE_LAYERS = [
  ["hover", 0.08],
  ["focus", 0.1],
  ["pressed", 0.1],
  ["dragged", 0.16],
];

const MOTION = [
  ["easing-emphasized", "cubic-bezier(0.2, 0, 0, 1)"],
  ["easing-emphasized-decelerate", "cubic-bezier(0.05, 0.7, 0.1, 1)"],
  ["easing-emphasized-accelerate", "cubic-bezier(0.3, 0, 0.8, 0.15)"],
  ["easing-standard", "cubic-bezier(0.2, 0, 0, 1)"],
  ["easing-standard-decelerate", "cubic-bezier(0, 0, 0, 1)"],
  ["easing-standard-accelerate", "cubic-bezier(0.3, 0, 1, 1)"],
  ["duration-short", "150ms"],
  ["duration-medium", "300ms"],
  ["duration-long", "500ms"],
];

const lines = [];
lines.push("/*");
lines.push(" * Material 3 system tokens. Generated by scripts/m3-tokens.mjs.");
lines.push(" * Do not edit by hand. Change a seed there and rerun it.");
lines.push(" *");
lines.push(` * Seeds: ${Object.entries(SEEDS).map(([k, v]) => `${k} ${v}`).join(", ")}`);
lines.push(" */");
lines.push("");
lines.push(":root {");
lines.push("  /* Colour roles, light scheme. */");
for (const [name, tonal] of Object.entries(chromatic)) {
  lines.push(coreRole(name, tonal));
}
for (const [name, tonal, value] of surfaces) {
  lines.push(`  --md-sys-color-${name}: ${tone(tonal, value)};`);
}
lines.push("");
lines.push("  /* Extended roles: the four routes and the evidence highlight. */");
for (const [name, tonal] of Object.entries(extended)) {
  lines.push(extendedRole(name, tonal));
}
lines.push("");
lines.push("  /* Type scale. */");
for (const [role, size, px, line, tracking, weight] of TYPE_SCALE) {
  lines.push(`  --md-sys-typescale-${role}-${size}-size: ${px}px;`);
  lines.push(`  --md-sys-typescale-${role}-${size}-line: ${line}px;`);
  lines.push(`  --md-sys-typescale-${role}-${size}-tracking: ${tracking}px;`);
  lines.push(`  --md-sys-typescale-${role}-${size}-weight: ${weight};`);
}
lines.push("");
lines.push("  /* Shape scale. */");
for (const [name, value] of SHAPE_SCALE) {
  lines.push(`  --md-sys-shape-corner-${name}: ${value}px;`);
}
lines.push("");
lines.push("  /* State layer opacities. */");
for (const [name, value] of STATE_LAYERS) {
  lines.push(`  --md-sys-state-${name}-opacity: ${value};`);
}
lines.push("");
lines.push("  /* Motion. */");
for (const [name, value] of MOTION) {
  lines.push(`  --md-sys-motion-${name}: ${value};`);
}
lines.push("}");

writeFileSync(target, `${lines.join("\n")}\n`, "utf8");
console.log(`Wrote ${target}`);

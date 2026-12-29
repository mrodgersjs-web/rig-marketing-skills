#!/usr/bin/env node
"use strict";

// stage-launch.js — LOCAL glue between the creative pipeline and the cloud app.
//
// The cloud service can't read files on your Mac, so this runs HERE: it takes
// a finished ad (an ad build / resize output folder, or explicit PNG paths),
// uploads the sizes to the project's OBJECT STORAGE (via a presigned PUT URL the
// app hands back — no third-party host, no credentials on this machine), maps in
// copy from /ad-copy, assembles a launch package carrying the durable storage
// KEYS, and POSTs it to the private cloud app (via the Graphed auth cookie) as a
// pending_approval launch. A person then reviews/edits/approves in the app — the
// launch record stays the source of truth. (Replaces the old catbox upload.)
//
// Usage:
//   node bin/stage-launch.js --dir <ad-output-folder> --name <ad-name> \
//        [--tsv <adcopy.tsv> | --copy <copy.json> | --headline .. --primary .. --description ..] \
//        [--link <url>] [--cta "Book a demo"] [--adset <id>] [--print]
//
//   node bin/stage-launch.js --square a.png --vertical b.png --horizontal c.png \
//        --name my-ad --primary "..." --headline "..." [--print]
//
// --print  : upload to object storage + print the resolved package, but DON'T
//            create the launch (still needs the app reachable to mint upload URLs).
//
// Copy precedence: explicit flags > --copy JSON > --tsv (matched by --name).
// Defaults: link = brand.site, cta = brand.default_cta (clients/sources.json),
//           description = the CTA (ruleset: description repeats the CTA).

const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

// Target geometry per size (exact px the pipeline renders).
const TARGET_DIMS = {
  square: { w: 1080, h: 1080 },
  vertical: { w: 1080, h: 1920 },
  horizontal: { w: 1200, h: 628 },
};

function parseArgs(argv) {
  const args = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith("--")) {
      const key = a.slice(2);
      const next = argv[i + 1];
      if (next === undefined || next.startsWith("--")) args[key] = true;
      else { args[key] = next; i++; }
    }
  }
  return args;
}

function die(msg) {
  console.error(`✗ ${msg}`);
  process.exit(1);
}

// --- image discovery ---------------------------------------------------------
// Parse pixel dimensions synchronously from raw image bytes (PNG, GIF, WebP,
// JPEG) with zero external dependencies.
function parseImageDims(buf) {
  if (!Buffer.isBuffer(buf) || buf.length < 10) return null;

  // PNG: 8-byte signature + IHDR chunk at bytes 12..15
  if (
    buf.length >= 24 &&
    buf[0] === 0x89 &&
    buf[1] === 0x50 &&
    buf[2] === 0x4e &&
    buf[3] === 0x47 &&
    buf[4] === 0x0d &&
    buf[5] === 0x0a &&
    buf[6] === 0x1a &&
    buf[7] === 0x0a &&
    buf.toString("ascii", 12, 16) === "IHDR"
  ) {
    const w = buf.readUInt32BE(16);
    const h = buf.readUInt32BE(20);
    return w > 0 && h > 0 ? { w, h } : null;
  }

  // GIF: GIF87a / GIF89a
  const sig6 = buf.toString("ascii", 0, 6);
  if (sig6 === "GIF87a" || sig6 === "GIF89a") {
    const w = buf.readUInt16LE(6);
    const h = buf.readUInt16LE(8);
    return w > 0 && h > 0 ? { w, h } : null;
  }

  // WebP: RIFF....WEBP + VP8 / VP8L / VP8X
  if (
    buf.length >= 30 &&
    buf.toString("ascii", 0, 4) === "RIFF" &&
    buf.toString("ascii", 8, 12) === "WEBP"
  ) {
    const chunk = buf.toString("ascii", 12, 16);
    if (chunk === "VP8 " && buf[23] === 0x9d && buf[24] === 0x01 && buf[25] === 0x2a) {
      const w = buf.readUInt16LE(26) & 0x3fff;
      const h = buf.readUInt16LE(28) & 0x3fff;
      return w > 0 && h > 0 ? { w, h } : null;
    }
    if (chunk === "VP8L" && buf[20] === 0x2f) {
      const bits = buf.readUInt32LE(21);
      const w = (bits & 0x3fff) + 1;
      const h = ((bits >>> 14) & 0x3fff) + 1;
      return w > 0 && h > 0 ? { w, h } : null;
    }
    if (chunk === "VP8X") {
      const w = (buf[24] | (buf[25] << 8) | (buf[26] << 16)) + 1;
      const h = (buf[27] | (buf[28] << 8) | (buf[29] << 16)) + 1;
      return w > 0 && h > 0 ? { w, h } : null;
    }
  }

  // JPEG: SOI (0xFF 0xD8) followed by marker segments until SOF
  if (buf.length >= 4 && buf[0] === 0xff && buf[1] === 0xd8) {
    let offset = 2;
    while (offset < buf.length) {
      if (buf[offset] !== 0xff) {
        offset++;
        continue;
      }
      while (offset < buf.length && buf[offset] === 0xff) offset++;
      if (offset >= buf.length) break;
      const marker = buf[offset++];
      if (marker === 0xd9 || marker === 0xda) break; // EOI or SOS
      if (marker === 0x01 || (marker >= 0xd0 && marker <= 0xd8)) continue; // standalone
      if (offset + 2 > buf.length) break;
      const segLen = buf.readUInt16BE(offset);
      if (segLen < 2 || offset + segLen > buf.length) break;
      const isSof =
        (marker >= 0xc0 && marker <= 0xc3) ||
        (marker >= 0xc5 && marker <= 0xc7) ||
        (marker >= 0xc9 && marker <= 0xcb) ||
        (marker >= 0xcd && marker <= 0xcf);
      if (isSof && segLen >= 7) {
        const h = buf.readUInt16BE(offset + 3);
        const w = buf.readUInt16BE(offset + 5);
        return w > 0 && h > 0 ? { w, h } : null;
      }
      offset += segLen;
    }
  }

  return null;
}

// Classify an image by aspect ratio (portrait=vertical, landscape=horizontal,
// square=square). Uses macOS `sips` on darwin, pure-Node header parsing across
// all platforms, and falls back to `ffprobe` / Python `PIL`. Robust to naming
// differences between common output layouts (all_sizes/<slug>_9x16_..png, 1080x1920/ad.png).
function dims(file) {
  const absFile = path.resolve(file);
  // 1. macOS sips when running on darwin
  if (process.platform === "darwin") {
    try {
      const out = execFileSync("sips", ["-g", "pixelWidth", "-g", "pixelHeight", absFile], {
        encoding: "utf8",
        stdio: ["ignore", "pipe", "ignore"],
      });
      const w = Number((out.match(/pixelWidth:\s*(\d+)/) || [])[1]);
      const h = Number((out.match(/pixelHeight:\s*(\d+)/) || [])[1]);
      if (w > 0 && h > 0) return { w, h };
    } catch {
      // fall through to cross-platform readers
    }
  }

  // 2. Pure-Node binary header parser (PNG, GIF, WebP, JPEG)
  let buf;
  try {
    buf = fs.readFileSync(absFile);
  } catch {
    return null;
  }
  const parsed = parseImageDims(buf);
  if (parsed) return parsed;

  // 3. ffprobe fallback
  try {
    const out = execFileSync(
      "ffprobe",
      ["-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", absFile],
      { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }
    ).trim();
    const m = out.match(/^(\d+)x(\d+)$/);
    if (m) {
      const w = Number(m[1]);
      const h = Number(m[2]);
      if (w > 0 && h > 0) return { w, h };
    }
  } catch {
    // fall through
  }

  // 4. Python Pillow fallback
  try {
    const out = execFileSync(
      "python3",
      ["-c", "import sys; from PIL import Image; im = Image.open(sys.argv[1]); print(f'{im.width}x{im.height}')", absFile],
      { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }
    ).trim();
    const m = out.match(/^(\d+)x(\d+)$/);
    if (m) {
      const w = Number(m[1]);
      const h = Number(m[2]);
      if (w > 0 && h > 0) return { w, h };
    }
  } catch {
    // fall through
  }

  return null;
}

function classify(d) {
  if (!d) return null;
  const r = d.w / d.h;
  if (Math.abs(r - 1) < 0.05) return "square";
  return r < 1 ? "vertical" : "horizontal";
}

// Score how close an image is to the ideal target dims for its bucket (prefer
// exact pipeline output over previews/thumbnails).
function targetScore(bucket, d) {
  const t = TARGET_DIMS[bucket];
  if (!t) return 0;
  const exact = d.w === t.w && d.h === t.h ? 1000 : 0;
  return exact + d.w * d.h / 1e6; // tie-break on resolution
}

function walkPngs(dir) {
  const found = [];
  const stack = [dir];
  while (stack.length) {
    const cur = stack.pop();
    let entries;
    try { entries = fs.readdirSync(cur, { withFileTypes: true }); } catch { continue; }
    for (const e of entries) {
      const p = path.join(cur, e.name);
      if (e.isDirectory()) stack.push(p);
      else if (/\.png$/i.test(e.name) && !/preview\.png$/i.test(e.name)) found.push(p);
    }
  }
  return found;
}

function discoverImages(dir) {
  const best = {}; // bucket -> { file, score }
  for (const file of walkPngs(dir)) {
    const d = dims(file);
    const bucket = classify(d);
    if (!bucket) continue;
    const score = targetScore(bucket, d);
    if (!best[bucket] || score > best[bucket].score) best[bucket] = { file, score };
  }
  const out = {};
  for (const k of Object.keys(best)) out[k] = best[k].file;
  return out;
}

// --- copy resolution ---------------------------------------------------------
// Parse an /ad-copy TSV export (its exact header) and return the row matching
// adName. Maps Meta_Primary/Meta_Headline/Meta_Description → package copy.
function copyFromTsv(tsvPath, adName) {
  const lines = fs.readFileSync(tsvPath, "utf8").split(/\r?\n/).filter(Boolean);
  if (!lines.length) return null;
  const header = lines[0].split("\t");
  const col = (name) => header.indexOf(name);
  const iName = col("ad_name");
  const iPrimary = col("Meta_Primary");
  const iHead = col("Meta_Headline");
  const iDesc = col("Meta_Description");
  const iCta = col("cta");
  const want = String(adName || "").toLowerCase();
  for (const line of lines.slice(1)) {
    const cells = line.split("\t");
    if (iName >= 0 && cells[iName] && cells[iName].toLowerCase() === want) {
      return {
        primaryText: iPrimary >= 0 ? cells[iPrimary] : undefined,
        headline: iHead >= 0 ? cells[iHead] : undefined,
        description: iDesc >= 0 ? cells[iDesc] : undefined,
        cta: iCta >= 0 ? cells[iCta] : undefined,
      };
    }
  }
  return null;
}

function resolveCopy(args, defaultCta = "Learn more") {
  let copy = {};
  if (args.tsv) {
    const row = copyFromTsv(args.tsv, args.name);
    if (!row) die(`no TSV row matched ad_name="${args.name}" in ${args.tsv}`);
    copy = row;
  } else if (args.copy) {
    copy = JSON.parse(fs.readFileSync(args.copy, "utf8"));
    // accept common aliases
    if (copy.primary && !copy.primaryText) copy.primaryText = copy.primary;
  }
  // explicit flags win
  if (typeof args.primary === "string") copy.primaryText = args.primary;
  if (typeof args.headline === "string") copy.headline = args.headline;
  if (typeof args.description === "string") copy.description = args.description;
  if (typeof args.cta === "string") copy.cta = args.cta;
  // defaults / ruleset
  copy.cta = copy.cta || defaultCta;
  copy.description = copy.description || defaultCta; // description repeats the CTA
  return copy;
}

// --- app session via Graphed auth cookie -------------------------------------
// The cloud app is private (all routes 302 → the Graphed auth gateway). We hit
// the service's short-lived launch_url once to set a session cookie, then reuse
// that cookie jar for every authed request (upload-url mint + launch create).
function graphedLaunchUrl() {
  const json = execFileSync("graphed", ["services", "list", "--format", "json"], { encoding: "utf8" });
  const svc = JSON.parse(json).services.find((s) => s.name === "web");
  if (!svc || !svc.launch_url) throw new Error("could not resolve web service launch_url from `graphed services list`");
  return svc.launch_url;
}

function newSession() {
  const jar = require("./_app").cookieJar("stagelaunch");
  execFileSync("curl", ["-sf", "-c", jar, "-L", graphedLaunchUrl(), "-o", "/dev/null"]);
  return jar;
}

function appPost(appUrl, jar, pathname, body) {
  const out = execFileSync(
    "curl",
    ["-sf", "-b", jar, "-X", "POST", "-H", "Content-Type: application/json",
     "-d", JSON.stringify(body), `${appUrl}${pathname}`],
    { encoding: "utf8" }
  );
  return JSON.parse(out);
}

// --- object storage upload ---------------------------------------------------
// Ask the app for one presigned PUT URL per size, then PUT the bytes straight to
// storage (the presigned URL is signed server-side; our machine never sees any
// storage credential). Returns { size -> objectKey }.
function uploadToStorage(appUrl, jar, name, images, sizeKeys) {
  const { uploads } = appPost(appUrl, jar, "/api/creative/upload-url", {
    name,
    sizes: sizeKeys,
    contentType: "image/png",
  });
  if (!Array.isArray(uploads) || uploads.length !== sizeKeys.length) {
    throw new Error(`upload-url returned ${uploads ? uploads.length : 0} urls for ${sizeKeys.length} sizes`);
  }
  const keys = {};
  uploads.forEach((u, i) => {
    const size = sizeKeys[i]; // server preserves order
    // Content-Type MUST match what the URL was signed with (image/png).
    execFileSync("curl", ["-sf", "-X", "PUT", "-H", "Content-Type: image/png",
      "--upload-file", images[size], u.uploadUrl, "-o", "/dev/null"]);
    keys[size] = u.key;
  });
  return keys;
}

// --- main --------------------------------------------------------------------
function main() {
  const APP_URL = require("./_app").appUrl();
  const DEFAULT_LINK = require("./_app").brandSite();
  const DEFAULT_CTA = require("../src/sources").brand.default_cta || "Learn more";

  const args = parseArgs(process.argv.slice(2));
  if (!args.name) die("--name <ad-name> is required");

  // resolve images
  let images = {};
  if (args.dir) {
    if (!fs.existsSync(args.dir)) die(`--dir not found: ${args.dir}`);
    images = discoverImages(args.dir);
  }
  for (const k of ["square", "vertical", "horizontal"]) {
    if (typeof args[k] === "string") images[k] = args[k]; // explicit override
  }
  const sizeKeys = ["square", "vertical", "horizontal"].filter((k) => images[k]);
  if (!sizeKeys.length) die("no images found (need --dir with PNGs, or --square/--vertical/--horizontal)");

  const copy = resolveCopy(args, DEFAULT_CTA);
  if (!copy.primaryText) die("no primary text (provide --primary, --copy JSON, or a matching --tsv row)");

  const link = typeof args.link === "string" ? args.link : DEFAULT_LINK;
  if (!link) die("no --link given and clients/sources.json brand.site is empty");

  console.log(`\n▸ ${args.name}`);
  console.log(`  sizes:     ${sizeKeys.map((k) => `${k} (${path.basename(images[k])})`).join(", ")}`);
  console.log(`  headline:  ${copy.headline || "(none)"}`);
  console.log(`  primary:   ${copy.primaryText}`);
  console.log(`  desc/cta:  ${copy.description} / ${copy.cta}`);
  console.log(`  link:      ${link}`);

  // open one authed session (cookie) for both the upload URLs and the launch POST
  let jar;
  try {
    jar = newSession();
  } catch (e) {
    die(`could not open an app session (gateway may be down): ${e.message}`);
  }

  // upload images to object storage → durable keys
  console.log(`\n↑ uploading ${sizeKeys.length} image(s) to object storage…`);
  let keys;
  try {
    keys = uploadToStorage(APP_URL, jar, args.name, images, sizeKeys);
  } catch (e) {
    try { fs.unlinkSync(jar); } catch {}
    die(`storage upload failed: ${e.message}`);
  }
  for (const k of sizeKeys) console.log(`  ${k}: ${keys[k]}`);

  // assemble package (matches POST /api/launch contract in src/server.js)
  const pkg = {
    name: args.name,
    primaryText: copy.primaryText,
    headline: copy.headline || null,
    description: copy.description,
    link,
    cta: copy.cta,
    // 3-size path when ≥2 sizes present; else single via imageKey. Keys are durable;
    // the app mints fresh presigned URLs from them at push time.
    imageKeys: sizeKeys.length >= 2 ? keys : null,
    imageKey: sizeKeys.length >= 2 ? null : keys[sizeKeys[0]],
  };
  if (typeof args.adset === "string") pkg.adSetId = args.adset;

  if (args.print) {
    try { fs.unlinkSync(jar); } catch {}
    console.log(`\n(--print) package (NOT posted):\n${JSON.stringify(pkg, null, 2)}`);
    return;
  }

  console.log(`\n→ posting launch to ${APP_URL}/api/launch …`);
  let res;
  try {
    res = appPost(APP_URL, jar, "/api/launch", pkg);
  } catch (e) {
    die(`POST failed (app gateway may be down): ${e.message}\n  Re-run with --print to stage without posting.`);
  } finally {
    try { fs.unlinkSync(jar); } catch {}
  }
  const id = res.launch && res.launch.id;
  console.log(`✓ launch #${id} created (status: ${res.launch && res.launch.status}, actuatorLive: ${res.actuatorLive})`);
  console.log(`  review/approve: ${APP_URL}/approvals.html  (open via the app; approve to push a PAUSED ad)`);
}

if (require.main === module) {
  main();
}

module.exports = {
  dims,
  parseImageDims,
  classify,
  targetScore,
  walkPngs,
  discoverImages,
  TARGET_DIMS,
};

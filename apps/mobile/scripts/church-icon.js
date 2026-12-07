// Uses a church's logo as the icon of its own edition of Ecclesia Connect.
//
//   node scripts/church-icon.js https://members.yourchurch.org
//
// Downloads the church's icons from its Ecclesia server (a PNG uploaded under Church settings → App icon,
// see core/appicons.py) and writes the Android and iOS icon files. If the church hasn't uploaded an
// icon, or the server can't be reached, the Ecclesia icon stays and the build carries on.
const fs = require("fs");
const path = require("path");
const { execFileSync } = require("child_process");

const base = (process.argv[2] || process.env.ECCLESIA_CONNECT_URL || "").replace(/\/+$/, "");

async function churchIcon(variant) {
  const response = await fetch(`${base}/app-icon/${variant}-1024.png?build=${Date.now()}`, { redirect: "follow" });
  if (!response.ok || response.headers.get("x-ecclesia-icon") !== "church") return null;
  return fit(Buffer.from(await response.arrayBuffer()), variant);
}

// Removes empty margins around the logo (transparent or white) and sizes it like core/appicons.py:
// the full icon fits the logo's longer side into 86% of the square; Android's adaptive layer fits
// its diagonal into the circle Android may cut the icon to. Servers that already do this give the same result.
async function fit(buffer, variant) {
  const sharp = require("sharp");
  const size = 1024;
  const round = variant === "foreground";
  const trimmed = async (input, background, threshold) =>
    sharp(input).trim({ background, threshold }).png().toBuffer().catch(() => input);
  let logo = await sharp(buffer).ensureAlpha().png().toBuffer();
  logo = await trimmed(logo, { r: 0, g: 0, b: 0, alpha: 0 }, 10);
  logo = await trimmed(logo, "#ffffff", 16);
  const { width, height } = await sharp(logo).metadata();
  const room = size * (round ? 0.64 : 0.86);
  const scale = room / (round ? Math.hypot(width, height) : Math.max(width, height));
  const w = Math.max(1, Math.round(width * scale));
  const h = Math.max(1, Math.round(height * scale));
  const resized = await sharp(logo).resize(w, h).png().toBuffer();
  const background = round ? { r: 0, g: 0, b: 0, alpha: 0 } : { r: 255, g: 255, b: 255, alpha: 1 };
  let icon = sharp({ create: { width: size, height: size, channels: 4, background } })
    .composite([{ input: resized, left: Math.round((size - w) / 2), top: Math.round((size - h) / 2) }]);
  if (!round) icon = icon.flatten({ background: "#ffffff" });
  return icon.png().toBuffer();
}

(async () => {
  if (!base) {
    console.log("No church address given: keeping the Ecclesia icon.");
    return;
  }
  let icon, foreground;
  try {
    icon = await churchIcon("any");
    foreground = icon && (await churchIcon("foreground"));
  } catch (error) {
    console.log(`Couldn't reach ${base} (${error.message}): keeping the Ecclesia icon.`);
    return;
  }
  if (!icon || !foreground) {
    console.log(`${base} has no church icon yet (Church settings → App icon): keeping the Ecclesia icon.`);
    return;
  }
  // capacitor-assets only reads a folder inside the project.
  const root = path.join(__dirname, "..");
  const folder = `.church-icon-${process.pid}`;
  const dir = path.join(root, folder);
  fs.mkdirSync(dir);
  try {
    fs.writeFileSync(path.join(dir, "icon-only.png"), icon);
    fs.writeFileSync(path.join(dir, "icon-foreground.png"), foreground);
    execFileSync(
      "npx",
      ["capacitor-assets", "generate", "--android", "--ios", "--assetPath", folder,
       "--iconBackgroundColor", "#ffffff", "--iconBackgroundColorDark", "#ffffff"],
      { stdio: "inherit", cwd: root },
    );
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
  console.log(`Using ${base}'s church icon.`);
})();

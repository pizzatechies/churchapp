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
  return Buffer.from(await response.arrayBuffer());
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

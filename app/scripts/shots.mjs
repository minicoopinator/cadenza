// Drives the real UI in Chrome against the real Python core and saves screenshots.
import { chromium } from "playwright-core";
import fs from "node:fs";

const out = process.env.SHOTS ?? "/tmp/appshots";
const card = process.env.CARD ?? "/tmp/uicard";
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const page = await browser.newPage({ viewport: { width: 1180, height: 760 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
await page.addInitScript((c) => localStorage.setItem("card", c), card);
await page.goto("http://127.0.0.1:1420");
await page.waitForSelector("text=Core connected", { timeout: 15000 });
await page.waitForSelector("text=File system");
await page.waitForTimeout(600);
await page.screenshot({ path: `${out}/1-build-idle.png` });

await page.click("text=Advanced");
await page.click("text=Plain folder");
await page.click("button:has-text('Build library')");
await page.waitForSelector("text=Card is ready", { timeout: 60000 }).catch(() => {});
await page.waitForTimeout(1200);
await page.screenshot({ path: `${out}/2-build-result.png` });
await page.click("button:has-text('Activity')");
await page.waitForTimeout(300);
await page.screenshot({ path: `${out}/3-build-log.png` });

await page.keyboard.press("Control+2");
await page.waitForSelector("text=Library");
await page.waitForSelector("[role=row]", { timeout: 20000 });
await page.waitForTimeout(500);
const rows = page.locator("[role=row]");
await rows.nth(2).click();
await rows.nth(5).click({ modifiers: ["Shift"] });
await page.click("button:has-text('Add selected')");
await rows.nth(9).dblclick();
await rows.nth(12).dblclick();
await page.fill("input[placeholder*='Playlist name']", "Road trip mixtape");
await page.waitForTimeout(500);
await page.screenshot({ path: `${out}/4-playlists.png` });
await page.click("button:has-text('Save .m3u8')");
await page.waitForSelector("text=Saved Road trip mixtape.m3u8", { timeout: 10000 });
await page.waitForTimeout(400);
await page.screenshot({ path: `${out}/5-playlist-saved.png` });

await page.keyboard.press("Control+3");
await page.waitForSelector("[role=row]", { timeout: 30000 });
await page.waitForTimeout(500);
await page.locator("[role=row]").nth(1).click();
await page.locator("[role=row]").nth(3).click({ modifiers: ["Shift"] });
await page.waitForTimeout(600);
await page.screenshot({ path: `${out}/6-tags.png` });
fs.writeFileSync("/tmp/uicover.png", Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==", "base64"));
const chooser = page.waitForEvent("filechooser");
await page.click("text=Drop or choose");
await (await chooser).setFiles("/tmp/uicover_big.png");
await page.waitForTimeout(800);
await page.screenshot({ path: `${out}/7-tags-cover.png` });
console.log(errors.length ? "PAGE ERRORS:\n" + errors.join("\n") : "no page errors");
await browser.close();

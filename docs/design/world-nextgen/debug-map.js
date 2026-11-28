const { app, BrowserWindow } = require('electron');
const fs = require('fs');
const path = require('path');
app.disableHardwareAcceleration();
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
app.whenReady().then(async () => {
  const win = new BrowserWindow({ width: 1600, height: 1000, show: false, webPreferences: { offscreen: true, backgroundThrottling: false } });
  try {
    await win.loadURL('http://127.0.0.1:5175/#/world/e12830c2-edad-48a5-b1df-ec7d85e0d2ba');
    await sleep(6000);
    await win.webContents.executeJavaScript(`document.documentElement.classList.add('dark'); true`);
    await sleep(500);
    const result = await win.webContents.executeJavaScript(`(() => {
      const scene = document.querySelector('.world-depth-scene');
      const layers = [...document.querySelectorAll('.world-depth-layer')].map((el) => {
        const cs = getComputedStyle(el); const r = el.getBoundingClientRect();
        return { opacity: cs.opacity, filter: cs.filter, transform: cs.transform, width: r.width, height: r.height };
      });
      const path = document.querySelector('.world-depth-layer path');
      const pcs = path ? getComputedStyle(path) : null;
      return { scene: !!scene, layers, pathCount: document.querySelectorAll('.world-depth-layer path').length,
        path: pcs ? { stroke: pcs.stroke, strokeWidth: pcs.strokeWidth, fill: pcs.fill, opacity: pcs.opacity } : null,
        plane: document.querySelector('.world-depth-plane') ? getComputedStyle(document.querySelector('.world-depth-plane')).transform : null };
    })()`);
    fs.writeFileSync(path.join(__dirname, 'implementation', 'map-debug.json'), JSON.stringify(result, null, 2));
    fs.writeFileSync(path.join(__dirname, 'implementation', 'dark-fresh.png'), (await win.webContents.capturePage()).toPNG());
    console.log(JSON.stringify(result));
  } finally { win.destroy(); app.quit(); }
});

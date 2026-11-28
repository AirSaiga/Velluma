const { app, BrowserWindow } = require('electron');
const fs = require('fs');
const path = require('path');

app.disableHardwareAcceleration();
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const outputDir = path.join(__dirname, 'implementation');

app.whenReady().then(async () => {
  fs.mkdirSync(outputDir, { recursive: true });
  const win = new BrowserWindow({
    width: 1600,
    height: 1000,
    useContentSize: true,
    show: false,
    backgroundColor: '#eef2f7',
    webPreferences: { offscreen: true, backgroundThrottling: false },
  });
  const errors = [];
  win.webContents.on('console-message', (_event, level, message) => {
    if (level >= 2) errors.push(message);
  });
  try {
    await win.loadURL('http://127.0.0.1:5175/#/world/e12830c2-edad-48a5-b1df-ec7d85e0d2ba');
    await sleep(6500);
    await win.webContents.executeJavaScript(`document.documentElement.classList.remove('dark'); true`);
    await sleep(400);
    fs.writeFileSync(path.join(outputDir, 'light-default.png'), (await win.webContents.capturePage()).toPNG());

    await win.webContents.executeJavaScript(`document.querySelector('.atlas-index-trigger')?.click(); true`);
    await sleep(350);
    fs.writeFileSync(path.join(outputDir, 'light-index.png'), (await win.webContents.capturePage()).toPNG());
    await win.webContents.executeJavaScript(`document.querySelector('.atlas-index-trigger')?.click(); document.querySelector('.wm-tool--text')?.click(); true`);
    await sleep(350);
    fs.writeFileSync(path.join(outputDir, 'light-layers.png'), (await win.webContents.capturePage()).toPNG());
    await win.webContents.executeJavaScript(`document.querySelector('.wm-tool--text')?.click(); true`);

    await win.webContents.executeJavaScript(`document.querySelector('.sb-btn--primary')?.click(); true`);
    await sleep(1400);
    fs.writeFileSync(path.join(outputDir, 'light-ai.png'), (await win.webContents.capturePage()).toPNG());

    await win.webContents.executeJavaScript(`document.querySelector('.sb-btn--primary')?.click(); document.querySelector('.wt-expand')?.click(); true`);
    await sleep(700);
    fs.writeFileSync(path.join(outputDir, 'light-timeline.png'), (await win.webContents.capturePage()).toPNG());

    await win.webContents.executeJavaScript(`document.querySelector('.wt-expand')?.click(); document.documentElement.classList.add('dark'); true`);
    await sleep(700);
    fs.writeFileSync(path.join(outputDir, 'dark-default.png'), (await win.webContents.capturePage()).toPNG());
    fs.writeFileSync(path.join(outputDir, 'console-errors.txt'), errors.join('\n'));
    console.log(`Captured implementation states; console errors: ${errors.length}`);
  } catch (error) {
    console.error(error);
    process.exitCode = 1;
  } finally {
    win.destroy();
    app.quit();
  }
});

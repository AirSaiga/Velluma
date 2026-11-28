const { app, BrowserWindow } = require('electron');
const fs = require('fs');
const path = require('path');

app.disableHardwareAcceleration();
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

app.whenReady().then(async () => {
  const win = new BrowserWindow({
    width: 1600,
    height: 1000,
    useContentSize: true,
    show: false,
    backgroundColor: '#e6edef',
    webPreferences: { offscreen: true, backgroundThrottling: false },
  });

  try {
    await win.loadFile(path.join(__dirname, 'mockup.html'));
    await win.webContents.executeJavaScript('document.fonts.ready');
    for (const theme of ['light', 'dark']) {
      for (const state of ['default', 'timeline', 'ai']) {
        await win.webContents.executeJavaScript(`document.body.dataset.theme = '${theme}'; document.body.dataset.state = '${state}'`);
        await sleep(650);
        const image = await win.webContents.capturePage();
        const output = path.join(__dirname, `${theme}-${state}.png`);
        fs.writeFileSync(output, image.toPNG());
        console.log(`${theme}-${state}: ${output}`);
      }
    }
  } catch (error) {
    console.error(error);
    process.exitCode = 1;
  } finally {
    win.destroy();
    app.quit();
  }
});

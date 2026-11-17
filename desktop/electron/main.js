const { app, BrowserWindow, ipcMain } = require('electron');
const path = require('node:path');

const BACKEND_URL = process.env.ERP_BACKEND_URL || 'http://127.0.0.1:8080';
// 窗口只允许等比缩放：拖动任意边/角都按初始窗口比例同步改变宽高
const ASPECT_RATIO = 1360 / 860;

function windowFromEvent(event) {
  return BrowserWindow.fromWebContents(event.sender);
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1360,
    height: 860,
    minWidth: 1080,
    minHeight: 683,
    title: 'ERP Agent',
    frame: false,
    maximizable: false,
    backgroundColor: '#f5f7fb',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  // 锁定宽高比例：全屏最大化会破坏比例，因此同时禁用最大化
  win.setAspectRatio(ASPECT_RATIO);

  // 等首屏渲染完成再显示，避免无边框窗口先闪一块白底
  win.once('ready-to-show', () => win.show());

  const devUrl = process.env.ELECTRON_RENDERER_URL;
  if (devUrl) {
    win.loadURL(devUrl);
  } else {
    win.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  }
}

app.whenReady().then(() => {
  ipcMain.handle('erp:backend-url', () => BACKEND_URL);

  ipcMain.on('erp:window-minimize', (event) => {
    windowFromEvent(event)?.minimize();
  });

  ipcMain.on('erp:window-close', (event) => {
    windowFromEvent(event)?.close();
  });

  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

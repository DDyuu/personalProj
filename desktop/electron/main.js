const { app, BrowserWindow, ipcMain } = require('electron');
const path = require('node:path');

const BACKEND_URL = process.env.ERP_BACKEND_URL || 'http://127.0.0.1:8080';

function windowFromEvent(event) {
  return BrowserWindow.fromWebContents(event.sender);
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1360,
    height: 860,
    title: 'ERP Agent',
    frame: false,
    // 启动即最大化；还原后固定为 1360×860，不允许拖拽缩放
    resizable: false,
    maximizable: true,
    backgroundColor: '#f5f7fb',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  win.on('maximize', () => {
    win.webContents.send('erp:maximize-changed', true);
  });
  win.on('unmaximize', () => {
    win.webContents.send('erp:maximize-changed', false);
  });

  // 创建时就最大化（此时窗口还没显示），避免出现先小窗再放大的白屏过渡
  win.maximize();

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
  ipcMain.handle('erp:window-is-maximized', (event) => {
    const win = windowFromEvent(event);
    return Boolean(win && win.isMaximized());
  });

  ipcMain.on('erp:window-minimize', (event) => {
    windowFromEvent(event)?.minimize();
  });

  ipcMain.on('erp:window-toggle-maximize', (event) => {
    const win = windowFromEvent(event);
    if (!win) return;
    if (win.isMaximized()) win.unmaximize();
    else win.maximize();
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

const { app, BrowserWindow, ipcMain } = require('electron');
const path = require('node:path');

const BACKEND_URL = process.env.ERP_BACKEND_URL || 'http://127.0.0.1:8080';

function createWindow() {
  const win = new BrowserWindow({
    width: 1280,
    height: 820,
    title: 'ERP Agent',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  const devUrl = process.env.ELECTRON_RENDERER_URL;
  if (devUrl) {
    win.loadURL(devUrl);
  } else {
    win.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  }
}

app.whenReady().then(() => {
  ipcMain.handle('erp:backend-url', () => BACKEND_URL);
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

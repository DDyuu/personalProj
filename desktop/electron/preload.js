const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('erpBridge', {
  isElectron: true,
  getBackendUrl: () => ipcRenderer.invoke('erp:backend-url')
});

// 自绘标题栏的窗口控制。窗口锁定宽高比例，因此不提供最大化。
contextBridge.exposeInMainWorld('erpWindow', {
  minimize: () => ipcRenderer.send('erp:window-minimize'),
  close: () => ipcRenderer.send('erp:window-close')
});

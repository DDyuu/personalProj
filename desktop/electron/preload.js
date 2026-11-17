const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('erpBridge', {
  isElectron: true,
  getBackendUrl: () => ipcRenderer.invoke('erp:backend-url')
});

// 自绘标题栏的窗口控制。窗口启动最大化，还原后固定为默认尺寸、不可拖拽缩放。
contextBridge.exposeInMainWorld('erpWindow', {
  minimize: () => ipcRenderer.send('erp:window-minimize'),
  toggleMaximize: () => ipcRenderer.send('erp:window-toggle-maximize'),
  close: () => ipcRenderer.send('erp:window-close'),
  isMaximized: () => ipcRenderer.invoke('erp:window-is-maximized'),
  onMaximizeChange: (callback) => {
    const handler = (_event, value) => callback(Boolean(value));
    ipcRenderer.on('erp:maximize-changed', handler);
    return () => ipcRenderer.removeListener('erp:maximize-changed', handler);
  }
});

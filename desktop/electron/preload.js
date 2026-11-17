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
  // 渲染层挂载完成后通知主进程显示窗口，再由主进程回执，确保动效从可见的第一帧开始
  rendererReady: () => ipcRenderer.send('erp:renderer-ready'),
  onWindowShown: (callback) => {
    const handler = () => callback();
    ipcRenderer.on('erp:window-shown', handler);
    return () => ipcRenderer.removeListener('erp:window-shown', handler);
  },
  onMaximizeChange: (callback) => {
    const handler = (_event, value) => callback(Boolean(value));
    ipcRenderer.on('erp:maximize-changed', handler);
    return () => ipcRenderer.removeListener('erp:maximize-changed', handler);
  }
});

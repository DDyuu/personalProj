const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('erpBridge', {
  getBackendUrl: () => ipcRenderer.invoke('erp:backend-url')
});

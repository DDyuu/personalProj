// dev:electron 辅助脚本：轮询等待 Vite dev server 就绪后，再拉起 Electron 主进程
// （Electron 先于 Vite 启动会加载失败页面； ELECTRON_RENDERER_URL 由 main.js 读取）
const http = require('node:http');
const { spawn } = require('node:child_process');

const DEV_SERVER = 'http://127.0.0.1:5174';

function probe() {
  return new Promise((resolve) => {
    const req = http.get(DEV_SERVER, (res) => {
      res.resume();
      resolve(true);
    });
    req.on('error', () => resolve(false));
    req.setTimeout(1000, () => {
      req.destroy();
      resolve(false);
    });
  });
}

(async () => {
  for (let i = 0; i < 120; i++) {
    if (await probe()) {
      console.log('[dev:electron] Vite dev server ready, launching Electron...');
      const electronCli = require.resolve('electron/cli.js');
      const child = spawn(process.execPath, [electronCli, '.'], {
        stdio: 'inherit',
        env: { ...process.env, ELECTRON_RENDERER_URL: DEV_SERVER }
      });
      child.on('exit', (code) => process.exit(code ?? 0));
      return;
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  console.error('[dev:electron] 等待 Vite dev server 超时（127.0.0.1:5174）');
  process.exit(1);
})();

const { app, BrowserWindow, shell } = require('electron');
const http = require('node:http');
const https = require('node:https');
const fs = require('node:fs');
const path = require('node:path');

// Respect an explicit profile directory for independent desktop instances/tests.
const profilePath = app.commandLine.getSwitchValue('user-data-dir');
if (profilePath) {
  fs.mkdirSync(path.resolve(profilePath), {recursive:true});
  app.setPath('userData', path.resolve(profilePath));
}

const DEV_URL = process.env.EPISTEME_DEV_URL || 'http://127.0.0.1:5173';
function apiBase() {
  let configured = process.env.EPISTEME_API_URL;
  try { configured = configured || JSON.parse(fs.readFileSync(path.join(app.getPath('userData'),'backend.json'),'utf8')).apiUrl; } catch {}
  const value = (configured || 'http://127.0.0.1:8001').replace(/\/$/, '');
  const parsed = new URL(value);
  if (!['http:','https:'].includes(parsed.protocol) || parsed.username || parsed.password) throw new Error('EPISTEME_API_URL must be an HTTP(S) origin without embedded credentials.');
  if (parsed.pathname !== '/' || parsed.search || parsed.hash) throw new Error('EPISTEME_API_URL must be an API origin without a path, query, or fragment.');
  return value;
}
let windowRef;
let server;
let packagedOrigin = '';

function mime(file) {
  return ({ '.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.svg':'image/svg+xml','.png':'image/png','.ico':'image/x-icon','.woff':'font/woff','.woff2':'font/woff2' })[path.extname(file).toLowerCase()] || 'application/octet-stream';
}
function startAppServer() {
  const root = path.join(__dirname, '..', 'dist');
  server = http.createServer((req, res) => {
    const incoming = new URL(req.url, 'http://localhost');
    if (incoming.pathname === '/api' || incoming.pathname.startsWith('/api/')) {
      let target;
      try { target = new URL(apiBase() + incoming.pathname + incoming.search); }
      catch (error) { res.writeHead(502, {'content-type':'application/json'}); res.end(JSON.stringify({detail:`Desktop backend URL configuration is invalid: ${error.message}`})); return; }
      const headers = { ...req.headers, host:target.host };
      delete headers.origin; delete headers.referer;
      const proxy = (target.protocol === 'https:' ? https : http).request(target, { method:req.method, headers }, upstream => {
        res.writeHead(upstream.statusCode || 502, upstream.headers);
        upstream.pipe(res);
      });
      proxy.on('error', () => { if (!res.headersSent) { res.writeHead(502, {'content-type':'application/json'}); res.end(JSON.stringify({detail:`EPISTEME API is unavailable at ${target.origin}. Start the backend and retry.`})); } });
      req.pipe(proxy);
      return;
    }
    let requested = decodeURIComponent(incoming.pathname);
    if (requested === '/') requested = '/index.html';
    let file = path.resolve(root, '.' + requested);
    if (!file.startsWith(path.resolve(root) + path.sep) && file !== path.resolve(root, 'index.html')) { res.writeHead(403); res.end(); return; }
    if (!fs.existsSync(file) || !fs.statSync(file).isFile()) file = path.join(root, 'index.html');
    res.writeHead(200, {'content-type':mime(file),'x-content-type-options':'nosniff'});
    fs.createReadStream(file).pipe(res);
  });
  return new Promise(resolve => server.listen(0, '127.0.0.1', () => resolve(`http://127.0.0.1:${server.address().port}`)));
}
function allowedExternal(raw) {
  try { const u = new URL(raw); return u.protocol === 'https:' || u.protocol === 'http:'; } catch { return false; }
}
async function createWindow() {
  const boundsPath = path.join(app.getPath('userData'), 'window-bounds.json');
  const { screen } = require('electron');
  const work = screen.getPrimaryDisplay().workArea;
  let bounds = { x:work.x + Math.round((work.width-1280)/2), y:work.y + Math.round((work.height-850)/2), width:1280, height:850 };
  try { bounds = { ...bounds, ...JSON.parse(fs.readFileSync(boundsPath,'utf8')) }; } catch {}
  const display = screen.getDisplayMatching(bounds);
  if (!display || bounds.x < display.workArea.x - bounds.width + 100 || bounds.x > display.workArea.x + display.workArea.width - 100 || bounds.y < display.workArea.y - bounds.height + 100 || bounds.y > display.workArea.y + display.workArea.height - 100) { delete bounds.x; delete bounds.y; }
  windowRef = new BrowserWindow({ ...bounds, minWidth:800, minHeight:600, title:'EPISTEME AI', icon:path.join(__dirname,'assets','episteme.ico'), backgroundColor:'#f7f8fc', webPreferences:{ preload:path.join(__dirname,'preload.cjs'), contextIsolation:true, sandbox:true, nodeIntegration:false } });
  const persist = () => { try { fs.writeFileSync(boundsPath, JSON.stringify(windowRef.getNormalBounds())); } catch {} };
  windowRef.on('resize', persist); windowRef.on('move', persist);
  windowRef.webContents.setWindowOpenHandler(({url}) => { if (allowedExternal(url)) shell.openExternal(url); return {action:'deny'}; });
  windowRef.webContents.on('will-navigate', (event, url) => {
    const permitted = app.isPackaged ? url === packagedOrigin || url.startsWith(packagedOrigin + '/') : url === DEV_URL || url.startsWith(DEV_URL + '/');
    if (!permitted && allowedExternal(url)) { event.preventDefault(); shell.openExternal(url); }
    else if (!permitted) event.preventDefault();
  });
  windowRef.webContents.session.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
  if (app.isPackaged) { packagedOrigin = await startAppServer(); await windowRef.loadURL(packagedOrigin); }
  else await windowRef.loadURL(DEV_URL);
}
function reportStartupError(error) {
  try { fs.appendFileSync(path.join(app.getPath('userData'),'startup-error.log'), `${new Date().toISOString()} ${error?.stack || error}\n`); } catch {}
}
process.on('unhandledRejection', reportStartupError);
app.whenReady().then(createWindow).catch(error => { reportStartupError(error); app.quit(); });
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
app.on('before-quit', () => { if (server) server.close(); });
app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });

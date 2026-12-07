import http from 'node:http';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { Transform } from 'node:stream';

const root = '/app/dist';
const maximumBodyBytes = 11 * 1024 * 1024;
const hopHeaders = new Set(['connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailer', 'transfer-encoding', 'upgrade']);
function forwardedHeaders(headers) {
  const excluded = new Set([...hopHeaders, ...String(headers.connection || '').toLowerCase().split(',').map(name => name.trim())]);
  return Object.fromEntries(Object.entries(headers).filter(([name]) => !excluded.has(name.toLowerCase())));
}
const mime = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.ico': 'image/x-icon' };
const security = {
  'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
  'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
};
const server = http.createServer(async (request, response) => {
  for (const [name, value] of Object.entries(security)) response.setHeader(name, value);
  let url;
  try {
    if (!request.url?.startsWith('/') || request.url.startsWith('//')) throw new Error('Invalid request target');
    url = new URL(request.url, 'http://localhost');
  } catch { response.writeHead(400); response.end('Invalid request target'); return; }
  if (url.pathname.startsWith('/api/v1/') || ['/health/live', '/health/ready'].includes(url.pathname)) {
    // Fixed upstream only. Browser tokens never enter logs or URL parameters.
    if (Number(request.headers['content-length']) > maximumBodyBytes) {
      response.writeHead(413, { Connection: 'close' }); response.end('Request too large'); return;
    }
    let exceeded = false;
    const upstream = http.request({ hostname: 'api', port: 8000, path: url.pathname + url.search, method: request.method,
      headers: { ...forwardedHeaders(request.headers), host: 'api:8000' }, timeout: 30000 }, incoming => {
      if (exceeded) { incoming.destroy(); return; }
      response.writeHead(incoming.statusCode || 502, { ...forwardedHeaders(incoming.headers), ...security, 'Cache-Control': 'no-store' });
      incoming.pipe(response);
    });
    upstream.on('timeout', () => upstream.destroy());
    upstream.on('error', () => { if (!exceeded) { if (!response.headersSent) response.writeHead(502); response.end('Local API unavailable'); } });
    request.on('aborted', () => upstream.destroy());
    let received = 0;
    const bounded = new Transform({ transform(chunk, _encoding, callback) {
      received += chunk.length;
      if (received > maximumBodyBytes) {
        exceeded = true;
        if (!response.headersSent) response.writeHead(413, { Connection: 'close' });
        response.end('Request too large');
        upstream.destroy(); request.unpipe(bounded); request.resume();
        callback();
      } else callback(null, chunk);
    } });
    bounded.on('error', () => upstream.destroy());
    request.pipe(bounded).pipe(upstream);
    return;
  }
  if (!['GET', 'HEAD'].includes(request.method || '')) { response.writeHead(405); response.end(); return; }
  try {
    const decoded = decodeURIComponent(url.pathname);
    if (decoded.includes('\0') || decoded.includes('\\') || decoded.split('/').includes('..')) throw new Error('Invalid path');
    const relative = decoded === '/' ? '/index.html' : decoded;
    const filename = path.resolve(root, '.' + relative);
    if (!filename.startsWith(root + '/')) throw new Error('Invalid path');
    const content = await readFile(filename);
    response.writeHead(200, { 'Content-Type': mime[path.extname(filename)] || 'application/octet-stream', 'Cache-Control': filename.endsWith('.html') ? 'no-store' : 'public, max-age=3600' });
    response.end(request.method === 'HEAD' ? undefined : content);
  } catch { response.writeHead(404); response.end('Not found'); }
});
server.headersTimeout = 15000;
server.requestTimeout = 60000;
server.maxHeadersCount = 100;
server.listen(8080, '0.0.0.0');

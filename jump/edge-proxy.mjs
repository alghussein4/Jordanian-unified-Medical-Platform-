import http from "node:http";
import net from "node:net";
import { URL } from "node:url";

// Edge proxy: forwards every request from port 8081 to the Vite dev server on
// localhost:5000. Vite, in turn, proxies /api/v1/* to Django on :8000. Useful
// when the host platform exposes traffic on port 80/8081 but the frontend dev
// server is bound to a different internal port. WebSocket upgrades (Vite HMR)
// are tunnelled transparently below.

const TARGET_HOST = "127.0.0.1";
const TARGET_PORT = 5000;
const LISTEN_PORT = 8081;

const server = http.createServer((req, res) => {
  const opts = {
    hostname: TARGET_HOST,
    port: TARGET_PORT,
    method: req.method,
    path: req.url,
    headers: { ...req.headers, host: `${TARGET_HOST}:${TARGET_PORT}` },
  };
  const upstream = http.request(opts, (up) => {
    res.writeHead(up.statusCode || 502, up.headers);
    up.pipe(res);
  });
  upstream.on("error", (err) => {
    res.writeHead(502, { "content-type": "text/plain" });
    res.end(`Upstream error: ${err.message}`);
  });
  req.pipe(upstream);
});

// Vite needs WebSockets for HMR
server.on("upgrade", (req, socket, head) => {
  const up = net.connect(TARGET_PORT, TARGET_HOST, () => {
    const headers = [
      `${req.method} ${req.url} HTTP/${req.httpVersion}`,
      ...Object.entries(req.headers).map(([k, v]) => `${k}: ${v}`),
      "", "",
    ].join("\r\n");
    up.write(headers);
    if (head && head.length) up.write(head);
    socket.pipe(up);
    up.pipe(socket);
  });
  up.on("error", () => socket.destroy());
  socket.on("error", () => up.destroy());
});

server.listen(LISTEN_PORT, "0.0.0.0", () => {
  console.log(`[edge-proxy] :${LISTEN_PORT} -> http://${TARGET_HOST}:${TARGET_PORT}`);
});

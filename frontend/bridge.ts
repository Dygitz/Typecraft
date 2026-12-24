import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { delimiter, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import type { Plugin } from 'vite'
import { WebSocket, WebSocketServer } from 'ws'

const localHosts = new Set(['localhost', '127.0.0.1', '::1'])
const maxFrame = 8 * 1024 * 1024

// Each tab has an independent project. Closing the socket ends the worker's
// input stream so an in-flight compiler can shut down and clean up its files.
function startSession(socket: WebSocket, root: string) {
  // npm --prefix frontend changes cwd. Resolve developer paths from the calling shell.
  const cwd = process.env.INIT_CWD || process.cwd()
  const interpreter = process.env.TYPECRAFT_PYTHON || 'python'
  const python = /[\\/]/.test(interpreter) ? resolve(cwd, interpreter) : interpreter
  const paths = (process.env.PYTHONPATH || '').split(delimiter).filter(Boolean)
  const child = spawn(python, ['-u', '-m', 'typecraft.worker'], {
    cwd: resolve(root, '..'),
    env: {
      ...process.env,
      PYTHONPATH: [resolve(root, '../engine'), ...paths.map(p => resolve(cwd, p))].join(delimiter),
      PYTHONIOENCODING: 'utf-8',
      PUNCHCUTTER_TELEMETRY: '0',
    },
    stdio: ['pipe', 'pipe', 'inherit'],
  })
  const disconnect = () => socket.close(1011, 'Python engine stopped. Check the dev server log.')
  child.on('error', error => {
    console.error('Unable to start Typecraft', error.message)
    disconnect()
  })
  child.stdin.on('error', disconnect)
  child.once('close', disconnect)
  socket.on('error', () => socket.terminate())
  socket.once('close', () => {
    child.stdin.end()
    const timer = setTimeout(() => child.kill(), 12_000)
    timer.unref()
    child.once('close', () => clearTimeout(timer))
  })

  socket.on('message', (data, binary) => {
    const line = data.toString()
    if (binary || /[\r\n]/.test(line)) {
      socket.close(1003, 'Expected one JSON request per frame')
      return
    }
    if (!child.stdin.write(line + '\n')) socket.pause()
  })
  child.stdin.on('drain', () => socket.resume())
  createInterface({ input: child.stdout }).on('line', line => {
    if (socket.readyState === WebSocket.OPEN) socket.send(line)
  })
}

export function localWorker(): Plugin {
  // The token travels in the handshake subprotocol, never in a URL.
  const token = randomBytes(32).toString('hex')
  const sockets = new WebSocketServer({ noServer: true, maxPayload: maxFrame })
  return {
    name: 'typecraft-local-worker',
    apply: 'serve',
    transformIndexHtml() {
      return [{ tag: 'meta', attrs: { name: 'typecraft-session', content: token } }]
    },
    configureServer(server) {
      if (!localHosts.has(String(server.config.server.host))) {
        throw new Error('Typecraft requires a loopback dev server.')
      }
      server.httpServer?.on('upgrade', (request, connection, head) => {
        if (request.url !== '/__typecraft') return
        const { host, origin } = request.headers
        const port = request.socket.localPort
        if (
          ![...localHosts].some(h => host === `${h === '::1' ? '[::1]' : h}:${port}`) ||
          origin !== `http://${host}` ||
          request.headers['sec-websocket-protocol'] !== token
        ) {
          connection.destroy()
          return
        }
        sockets.handleUpgrade(request, connection, head, socket => {
          startSession(socket, server.config.root)
        })
      })
    },
    closeBundle() {
      for (const socket of sockets.clients) socket.terminate()
      sockets.close()
    },
  }
}

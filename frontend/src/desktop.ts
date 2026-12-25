// Tauri injects this API only in the packaged window. All file selection
// happens in Rust. No webview command accepts a filesystem path.
interface DesktopCore {
  invoke<T>(command: string, args?: Record<string, unknown>): Promise<T>
  Channel: new () => { onmessage: (frame: string) => void }
}
declare global {
  interface Window { __TAURI__?: { core: DesktopCore } }
}
export const desktop = window.__TAURI__?.core

export function encode(bytes: Uint8Array) {
  let binary = ''
  for (let i = 0; i < bytes.length; i += 8192) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 8192))
  }
  return btoa(binary)
}

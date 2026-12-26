import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { createReadStream, readdirSync, statSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import path from 'node:path'
import { defineConfig, type Plugin } from 'vite'

// pdf.js loads fonts, character maps and decoders by URL. Serve its own copies from this
// app (dev server and production build) so a preview never contacts another server.
const PDFJS = path.resolve(import.meta.dirname, 'node_modules/pdfjs-dist')
const PDFJS_ASSETS = ['standard_fonts', 'cmaps', 'wasm']
// pdf.js also ships a JavaScript engine for scripts embedded in PDFs. Document content is never run here,
// so that engine is not served at all (decoders for images and colour profiles are).
const allowed = (name: string) => !name.startsWith('quickjs')

function localPdfjsAssets(): Plugin {
  return {
    name: 'local-pdfjs-assets',
    configureServer(server) {
      server.middlewares.use('/pdfjs', (req, res, next) => {
        const rel = decodeURIComponent((req.url ?? '').split('?')[0]).replace(/^\/+/, '')
        const [dir] = rel.split('/')
        const file = path.resolve(PDFJS, rel)
        if (!PDFJS_ASSETS.includes(dir) || !allowed(path.basename(file)) || !file.startsWith(PDFJS + path.sep)) return next()
        try {
          if (!statSync(file).isFile()) return next()
        } catch {
          return next()
        }
        createReadStream(file).pipe(res)
      })
    },
    async generateBundle() {
      for (const dir of PDFJS_ASSETS) {
        for (const name of readdirSync(path.join(PDFJS, dir)).filter(allowed)) {
          this.emitFile({ type: 'asset', fileName: `pdfjs/${dir}/${name}`, source: await readFile(path.join(PDFJS, dir, name)) })
        }
      }
    },
  }
}

// The browser only ever talks to this origin; /api is forwarded to the local FastAPI service.
export default defineConfig({
  plugins: [react(), tailwindcss(), localPdfjsAssets()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  preview: { host: '127.0.0.1', port: 4173, strictPort: true, proxy: { '/api': 'http://127.0.0.1:8000' } },
})

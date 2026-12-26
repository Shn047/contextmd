// pdf.js is loaded only when a PDF is shown, so the first screen stays small.
// Every asset it needs comes from this app (see vite.config.ts); it never fetches from elsewhere.
import type { PDFDocumentLoadingTask } from 'pdfjs-dist'

/** Returns the loading task: await `.promise` for the document, call `.destroy()` to release the worker. */
export async function openPdf(file: File): Promise<PDFDocumentLoadingTask> {
  const [pdfjs, worker] = await Promise.all([import('pdfjs-dist'), import('pdfjs-dist/build/pdf.worker.min.mjs?url')])
  pdfjs.GlobalWorkerOptions.workerSrc = worker.default
  return pdfjs.getDocument({
    data: new Uint8Array(await file.arrayBuffer()),
    standardFontDataUrl: '/pdfjs/standard_fonts/',
    cMapUrl: '/pdfjs/cmaps/',
    wasmUrl: '/pdfjs/wasm/',
    enableXfa: false, // no form scripts
  })
}

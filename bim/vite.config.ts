import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";

/** Visualizzatore BIM di AURA: servito dal servizio `bim` sotto /bim3d/ (vedi progettazione/aura_bim.md). */
const qui = (p: string) => fileURLToPath(new URL(p, import.meta.url));

export default defineConfig({
  root: qui("./src/web"),
  base: "/bim3d/",
  publicDir: false,
  resolve: {
    dedupe: ["three", "@thatopen/fragments", "@thatopen/components", "camera-controls", "three-mesh-bvh"],
  },
  build: {
    outDir: qui("./dist/web"),
    emptyOutDir: true,
    target: "es2022",
    // niente file incorporati come data: (la CSP non li ammette per script e worker)
    assetsInlineLimit: 0,
    sourcemap: false,
    chunkSizeWarningLimit: 4000,
    rollupOptions: {
      output: {
        // il worker dei fragments è un modulo .mjs: molti server lo danno con un tipo MIME
        // sbagliato e il browser lo rifiuta. Con estensione .js va bene ovunque.
        assetFileNames: (f) => {
          const nome = f.names?.[0] ?? "file";
          return nome.endsWith(".mjs")
            ? `assets/${nome.replace(/\.mjs$/, "")}-[hash].js`
            : "assets/[name]-[hash][extname]";
        },
      },
    },
  },
});

import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "path";
import { readFileSync } from "node:fs";
import { devProjectFiles } from "./devProjectFiles";

// @ts-expect-error process is a nodejs global
const host = process.env.TAURI_DEV_HOST;

const pkg = JSON.parse(
  readFileSync(new URL("./package.json", import.meta.url), "utf-8")
) as { version?: string };
const mxuVersion = pkg.version ?? "0.0.0";

// https://vite.dev/config/
export default defineConfig(async () => ({
  plugins: [devProjectFiles(path.resolve(__dirname, "..")), react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
      "@resource-data": path.resolve(__dirname, "../resource/data"),
    },
  },
  define: {
    __MXU_VERSION__: JSON.stringify(mxuVersion),
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          const normalizedId = id.replace(/\\/g, "/");
          if (normalizedId.includes("node_modules")) {
            // React 核心 - 必须精确匹配 react-dom
            if (normalizedId.includes("/react-dom/")) {
              return "vendor-react-dom";
            }
            if (normalizedId.includes("/react/")) {
              return "vendor-react";
            }
            // Markdown 渲染
            if (normalizedId.includes("/marked/") || normalizedId.includes("/dompurify/")) {
              return "vendor-markdown";
            }
            // 拼音索引与速查
            if (normalizedId.includes("/pinyin-pro/")) {
              return "vendor-pinyin";
            }
            // 工具库
            if (
              normalizedId.includes("/semver/") ||
              normalizedId.includes("/jsonc-parser/") ||
              normalizedId.includes("/clsx/") ||
              normalizedId.includes("/loglevel/")
            ) {
              return "vendor-utils";
            }
            // 国际化（并入 React vendor，避免 chunk 环依赖）
            if (normalizedId.includes("/i18next/") || normalizedId.includes("/react-i18next/")) {
              return "vendor-react";
            }
            // UI 组件
            if (
              normalizedId.includes("/lucide-react/") ||
              normalizedId.includes("/react-colorful/") ||
              normalizedId.includes("/@radix-ui/")
            ) {
              return "vendor-ui";
            }
            // 拖拽
            if (normalizedId.includes("/@dnd-kit/")) {
              return "vendor-dnd";
            }
            // Tauri 相关
            if (normalizedId.includes("/@tauri-apps/")) {
              return "vendor-tauri";
            }
          }
        },
      },
    },
  },

  // Vite options tailored for Tauri development and only applied in `tauri dev` or `tauri build`
  //
  // 1. prevent Vite from obscuring rust errors
  clearScreen: false,
  // Static build previews must not inherit the development backend proxies.
  preview: {
    proxy: {},
  },
  // 2. tauri expects a fixed port, fail if that port is not available
  server: {
    port: 1420,
    strictPort: true,
    // LAN browsers reach the Rust listener, which proxies Vite on loopback.
    host: host || false,
    hmr: host
      ? {
          protocol: "ws",
          host,
          port: 1421,
        }
      : undefined,
    watch: {
      // 3. tell Vite to ignore watching `src-tauri`
      ignored: ["**/src-tauri/**"],
    },
    fs: {
      allow: [path.resolve(__dirname), path.resolve(__dirname, "../resource/data")],
    },
    // 开发时将 /api 代理到 axum 后端（port 12701）
    // 用于浏览器直接打开 localhost:1420 时访问后端 API
    proxy: {
      "/xbgd-dev-api": {
        target: "https://xbgd.sanha2333.cn",
        changeOrigin: true,
        followRedirects: false,
        rewrite: (requestPath) => requestPath.replace(/^\/xbgd-dev-api/, "/api"),
      },
      "/api/ws": {
        target: "ws://localhost:12701",
        ws: true,
        changeOrigin: true,
      },
      "/api": {
        target: "http://localhost:12701",
        changeOrigin: true,
      },
    },
  },
}));

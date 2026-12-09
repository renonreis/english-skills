import { invoke } from "@tauri-apps/api/core";
import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles/tokens.css";
import "./styles/base.css";
import "./ui/components.css";

// Mirror the console into ~/Library/Logs/english-skills/ui.log: the WKWebView
// console is not visible outside the inspector.
for (const level of ["log", "info", "warn", "error", "debug"] as const) {
  const original = console[level].bind(console);
  console[level] = (...args: unknown[]) => {
    original(...args);
    const text = args
      .map((a) => (typeof a === "string" ? a : a instanceof Error ? (a.stack ?? a.message) : JSON.stringify(a)))
      .join(" ");
    invoke("ui_log", { line: `${new Date().toISOString()} ${level.toUpperCase()} ${text}` }).catch(() => {});
  };
}
window.addEventListener("unhandledrejection", (e) => console.error("Unhandled rejection", String(e.reason)));

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);

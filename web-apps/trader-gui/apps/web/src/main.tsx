import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "sonner";
import App from "./App.js";
import { startDisplay, useDisplayStore } from "./shell/display.js";
import "./shell/shell.css";
import "./index.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 30_000,
    },
  },
});

function ThemedToaster() {
  const theme = useDisplayStore((s) => s.theme);
  return <Toaster position="bottom-right" theme={theme} richColors closeButton duration={5000} />;
}

const root = document.getElementById("root");
if (!root) throw new Error("No #root element found");

// Theme and size, before the first paint.
startDisplay();

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
        <ThemedToaster />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);

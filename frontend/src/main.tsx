import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "react-router";
import { AuthProvider, ME_KEY } from "./app/auth";
import { OfflineGate } from "./app/OfflineScreen";
import { PwaDock } from "./app/PwaDock";
import { registerServiceWorker } from "./app/pwa";
import { router } from "./app/router";
import { ToastProvider } from "./components/ui/Toast";
import { ApiError } from "./services/api";
import "./styles/index.css";

const queryClient: QueryClient = new QueryClient({
  // A 401 on any query means the session expired or was revoked: drop the cached
  // identity so RequireAuth sends the user back to sign-in.
  queryCache: new QueryCache({
    onError: (err, query) => {
      if (err instanceof ApiError && err.status === 401 && query.queryKey[0] !== ME_KEY[0]) {
        queryClient.setQueryData(ME_KEY, null);
      }
    },
  }),
  defaultOptions: {
    queries: {
      // Never retry auth/permission failures; retry transient failures twice, but not when the
      // browser already knows it is offline (the page says so instead of waiting).
      retry: (count, err) =>
        navigator.onLine && !(err instanceof ApiError && [401, 403, 404, 422].includes(err.status)) && count < 2,
      refetchOnWindowFocus: false,
      // Offline, a request is still tried and fails at once with "can't reach the server" instead of
      // waiting paused for a connection: no screen hangs on a spinner, and the answer is never a stored copy.
      networkMode: "always",
    },
    // A write made offline fails at once and is never queued or replayed later (no offline writes).
    mutations: { networkMode: "always" },
  },
});

registerServiceWorker(); // production build only; see app/pwa.ts and public/sw.js

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ToastProvider>
          <OfflineGate>
            <RouterProvider router={router} />
          </OfflineGate>
          <PwaDock />
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
);

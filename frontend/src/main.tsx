import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { isNotRunning } from "@/lib/api";
import "./index.css";

const queryClient: QueryClient = new QueryClient({
  // a request with no answer: ask /health now, so the "has stopped" notice shows at once
  queryCache: new QueryCache({
    onError: (error, query) => {
      if (isNotRunning(error) && query.queryKey[0] !== "health") void queryClient.refetchQueries({ queryKey: ["health"] });
    },
  }),
  defaultOptions: {
    // no retry when the program has stopped: the page says so at once instead of loading on
    queries: { staleTime: 15_000, refetchOnWindowFocus: true, retry: (count, error) => !isNotRunning(error) && count < 1 },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "./index.css";
import { auth, ApiError } from "./api/client";
import { AppProvider } from "./components/AppContext";
import { Layout } from "./components/Layout";
import { Login } from "./pages/Login";
import { Dashboard } from "./pages/Dashboard";
import { PipelineStory } from "./pages/PipelineStory";
import { BusinessMap } from "./pages/BusinessMap";
import { Presence } from "./pages/Presence";
import { Heatmap } from "./pages/Heatmap";
import { Whitespace } from "./pages/Whitespace";
import { Opportunity } from "./pages/Opportunity";
import { Tracker } from "./pages/Tracker";
import { Knowledge } from "./pages/Knowledge";
import { DataStudio } from "./pages/DataStudio";
import { Agents } from "./pages/Agents";
import { Admin } from "./pages/Admin";

const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 15_000, refetchOnWindowFocus: false,
  retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 2 } } });

function Protected() {
  if (!auth.get()) return <Navigate to="/login" replace />;
  return <AppProvider><Layout /></AppProvider>;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<Protected />}>
            <Route index element={<Dashboard />} />
            <Route path="whitespace-pipeline" element={<PipelineStory />} />
            <Route path="business-map" element={<BusinessMap />} />
            <Route path="presence" element={<Presence />} />
            <Route path="heatmap" element={<Heatmap />} />
            <Route path="whitespace" element={<Whitespace />} />
            <Route path="opportunities/:id" element={<Opportunity />} />
            <Route path="tracker" element={<Tracker />} />
            <Route path="knowledge" element={<Knowledge />} />
            <Route path="data-studio" element={<DataStudio />} />
            <Route path="agents" element={<Agents />} />
            <Route path="admin" element={<Admin />} />
            <Route path="*" element={<div className="text-sm text-muted">Page not found.</div>} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);

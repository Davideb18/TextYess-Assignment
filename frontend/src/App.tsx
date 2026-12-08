import { useEffect, useState } from "react";
import { AlertTriangle, Layers, Mail, Sparkles } from "lucide-react";
import {
  deleteBrand,
  deleteBrandPreference,
  getHealth,
  listBrands,
  updateBrand,
} from "./api/client";
import { SetupScreen } from "./components/setup/SetupScreen";
import { StudioScreen } from "./components/studio/StudioScreen";
import type { DesignSystem, HealthStatus, SessionSummary } from "./types/models";

export function App() {
  const [screen, setScreen] = useState<"setup" | "studio">("setup");
  const [brands, setBrands] = useState<DesignSystem[]>([]);
  const [selectedBrandId, setSelectedBrandId] = useState<string | null>(null);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    (async () => {
      try {
        const [h, bList] = await Promise.all([getHealth(), listBrands()]);
        setHealth(h);
        setBrands(bList);
        if (bList.length > 0) {
          setSelectedBrandId(bList[0].brand_id);
        }
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const selectedBrand = brands.find((b) => b.brand_id === selectedBrandId) || null;

  const handleBrandExtracted = (brand: DesignSystem, defaultSession: SessionSummary) => {
    setBrands((prev) => [brand, ...prev.filter((b) => b.brand_id !== brand.brand_id)]);
    setSelectedBrandId(brand.brand_id);
    setActiveSessionId(defaultSession.session_id);
  };

  const handleBrandUpdated = (updated: DesignSystem) => {
    setBrands((prev) =>
      prev.map((b) => (b.brand_id === updated.brand_id ? updated : b))
    );
  };

  const handleSaveBrand = async (brandId: string, patch: Partial<DesignSystem>) => {
    const saved = await updateBrand(brandId, patch);
    handleBrandUpdated(saved);
  };

  const handleDeleteBrand = async (brandId: string) => {
    await deleteBrand(brandId);
    setBrands((prev) => {
      const next = prev.filter((b) => b.brand_id !== brandId);
      if (selectedBrandId === brandId) {
        setSelectedBrandId(next[0]?.brand_id || null);
        setScreen("setup");
      }
      return next;
    });
  };

  const handleDeletePreference = async (brandId: string, prefId: string) => {
    const updated = await deleteBrandPreference(brandId, prefId);
    handleBrandUpdated(updated);
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      {/* Top Navigation */}
      <header className="sticky top-0 z-20 flex h-[53px] items-center justify-between border-b border-slate-200 bg-white px-4 sm:px-6">
        <div className="flex items-center gap-2.5">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-slate-900 text-white">
            <Mail className="h-4 w-4" />
          </div>
          <span className="text-sm font-semibold tracking-tight text-slate-900">
            Brand Email Agent
          </span>
        </div>

        <nav className="inline-flex rounded-lg border border-slate-200 bg-slate-100/80 p-0.5 text-xs font-medium">
          <button
            type="button"
            onClick={() => setScreen("setup")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1 transition ${
              screen === "setup"
                ? "bg-white text-slate-900 shadow-2xs"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            <Layers className="h-3.5 w-3.5" />
            1. Setup & Design System
          </button>
          <button
            type="button"
            disabled={!selectedBrand}
            onClick={() => setScreen("studio")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1 transition disabled:opacity-40 ${
              screen === "studio"
                ? "bg-white text-slate-900 shadow-2xs"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            2. Email Studio
          </button>
        </nav>

        <div className="hidden items-center gap-2 text-xs text-slate-500 sm:flex">
          {health && !health.openrouter_key_configured ? (
            <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 font-medium text-amber-800">
              <AlertTriangle className="h-3.5 w-3.5" />
              OPENROUTER_API_KEY missing
            </span>
          ) : (
            <span
              className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-mono text-[11px] text-slate-600"
              title="OpenRouter task-specialized router (Create / Patch)"
            >
              OpenRouter · {health?.studio_model || "claude-sonnet-5.5 / haiku-5.5"}
            </span>
          )}
        </div>
      </header>

      {loading ? (
        <div className="flex h-[60vh] items-center justify-center text-sm text-slate-500">
          Loading workspace...
        </div>
      ) : screen === "setup" || !selectedBrand ? (
        <SetupScreen
          brands={brands}
          selectedBrand={selectedBrand}
          onSelectBrand={(b) => {
            if (b.brand_id !== selectedBrandId) setActiveSessionId(null);
            setSelectedBrandId(b.brand_id);
          }}
          onBrandExtracted={handleBrandExtracted}
          onSaveBrand={handleSaveBrand}
          onDeleteBrand={handleDeleteBrand}
          onDeletePreference={handleDeletePreference}
          onOpenStudio={(b) => {
            if (b.brand_id !== selectedBrandId) setActiveSessionId(null);
            setSelectedBrandId(b.brand_id);
            setScreen("studio");
          }}
        />
      ) : (
        <StudioScreen
          brand={selectedBrand}
          initialSessionId={activeSessionId}
          onBrandUpdated={handleBrandUpdated}
          onBackToSetup={() => setScreen("setup")}
        />
      )}
    </div>
  );
}

export default App;

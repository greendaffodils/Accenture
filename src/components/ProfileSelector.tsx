import { useEffect, useState } from "react";
import { Building2 } from "lucide-react";
import type { ProfileConfig } from "../types";
import { getProfiles } from "../api";

interface Props {
  selectedProfileId: string | null;
  onSelect: (profile: ProfileConfig | null) => void;
}

export function ProfileSelector({ selectedProfileId, onSelect }: Props) {
  const [profiles, setProfiles] = useState<ProfileConfig[]>([]);

  useEffect(() => {
    getProfiles()
      .then(setProfiles)
      .catch((e) => console.error("Failed to load application profiles", e));
  }, []);

  return (
    <div className="flex items-center gap-1.5">
      <Building2 className="h-3.5 w-3.5 text-slate-400" />
      <select
        value={selectedProfileId ?? ""}
        onChange={(e) => {
          const id = e.target.value || null;
          onSelect(profiles.find((p) => p.id === id) ?? null);
        }}
        className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs text-slate-700 outline-none focus:border-indigo-400"
        title="Application profile: shapes how strict ControlPlane's policy engine is for this request"
      >
        <option value="">No profile (baseline policy)</option>
        {profiles.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </select>
    </div>
  );
}
